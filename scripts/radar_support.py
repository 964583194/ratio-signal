"""Radar-only checks and bounded retries. Never infer shares from a later day."""
import math
import json
from pathlib import Path

THEMES = {"工业母机（机床ETF）": ["159663"], "稀土（2只ETF）": ["516150", "516780"],
          "电池（非固态专属）": ["561160", "561910", "159755", "159796"]}


THEMES.update({
    '信息安全': ['159613', '562920'],
    '工业软件': ['159108', '159145', '159180'],
    '电网设备': ['159326', '561380', '159320', '560390'],
    '大数据产业': ['515400', '516000', '516700'],
    '储能电池': ['159566', '159305', '159193', '159052', '159071', '158008'],
})
# 短历史样本仅展示贡献，不能随新基金上市改变固定序列。
EXTRA = {'电网设备': ['515940', '562720', '562220'], '大数据产业': ['158066']}
BASE_DATE = {'储能电池': '2026-09-21'}
# 按基金公司份额拆分结果公告的权益登记日与拆后份数处理
SPLITS = {('159305','2026-05-20'):2, ('561380','2026-06-24'):2.5, ('159320','2026-07-14'):3}


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def benchmark(folder):
    """实际沪深300收盘系列。份额披露滞后或中途缺一天不能压缩交易日历。"""
    import csv
    import freshness as F
    folder = Path(folder)
    closes = {}
    try:
        legacy = json.loads((folder / "etf300.json").read_text(encoding="utf8"))
        rows = legacy["series"]
        days = [r[0] for r in rows]
        if days != sorted(set(days)) or any(len(r)<5 or not positive(r[-1]) for r in rows):
            raise ValueError("沪深300历史日期或收盘异常")
        closes.update((r[0],r[-1]) for r in rows)
    except FileNotFoundError:
        pass
    raw = folder / "raw" / "hs300.csv"
    if raw.exists():
        with raw.open(encoding="utf8") as f:
            last = ""
            for r in csv.reader(f):
                if not r or not r[0][:1].isdigit():
                    continue
                if r[0] <= last or not positive(float(r[1])):
                    raise ValueError("沪深300原始日期或收盘异常")
                last = r[0]
                closes[last] = float(r[1])
    now = F.beijing_now()
    day = now.date().isoformat()
    prices = {d:closes[d] for d in sorted(closes) if F.valid_day("hs300",d)
              and (d < day or (d == day and now.hour >= 15))}
    if not prices:
        raise ValueError("沪深300收盘数据缺失")
    return prices


def pending(z, codes, days):
    out = {}
    for c in sorted(set(codes)):
        nav = z['nav'].get(c, {})
        shares = z['shares'].get(c, {})
        first, last = min(shares, default=""), max(shares, default="")
        for d in days[-126:]:
            # 两项都缺时只修复已有历史内部的洞，不向上市前追数据。
            if (positive(nav.get(d)) or first < d < last) and not positive(shares.get(d)):
                out.setdefault(d, set()).add(c)
    return out


def repair(z, codes, days, sse, szse, limit=8):
    gaps = pending(z, codes, days)
    count = 0
    def add(c, d, value):
        nonlocal count
        if c in gaps.get(d, ()) and positive(value) and not positive(z['shares'].get(c, {}).get(d)):
            z['shares'].setdefault(c, {})[d] = value
            count += 1
    for prefix, size in [('5', limit), ('1', 1)]:
        queue = sorted({(d if prefix=='5' else d[:7]) for d, cs in gaps.items()
                        if any(c.startswith(prefix) for c in cs)}, reverse=True)
        if not queue:
            continue
        key = 'radar_cursor_' + prefix
        pos = queue.index(z[key]) if z.get(key) in queue else 0
        for item in (queue[pos:]+queue[:pos])[:size]:
            z[key] = queue[(queue.index(item)+1) % len(queue)]
            try:
                if prefix == '5':
                    d, rows = sse(item)
                    if d != item or not rows:
                        break
                    for row in rows:
                        c = str(row['SEC_CODE'])
                        if c.startswith('5') and c in gaps[d] and row.get('STAT_DATE', d) == d:
                            add(c, d, float(row['TOT_VOL'])*1e4)
                else:
                    ds = [d for d in gaps if d.startswith(item)]
                    for c, d, v in szse(min(ds), max(ds)):
                        if c.startswith('1') and d in ds:
                            add(c, d, float(v))
            except Exception as exc:
                print('::warning::雷达份额补抓失败', item, exc)
                break
    return count


def needs_retry(path, day):
    try:
        r = json.loads(Path(path).read_text(encoding='utf8'))
        return (not r.get('groups') or r['dates'][-1] != day or bool(r.get('excluded'))
                or bool(r.get('themeMissing')) or 'themes' not in r
                or any(c not in r.get('watchPrices', {}) for rows in r.get('watch', {}).values() for _,c in rows)
                or bool(r.get('volumeRepair')) or (len(r['dates']) >= 125 and 'journal' not in r)
                or (len(r['dates']) >= 25 and (r.get('volumeMissing') != 0 or any('volumeDays' not in g
                    for g in [*r['groups'].values(), *r['themes'].values()]))))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return True


def theme_data(z, days, cs, split, start=""):
    sh, nv = z['shares'], z['nav']
    size, flow, price, mask = [], [], [100.], []
    for i, d in enumerate(days):
        p = days[max(0, i-1)]
        ok = p >= start and all(positive(src.get(c, {}).get(t)) for c in cs for t in (p,d) for src in (sh,nv))
        size.append(sum(sh[c][d]*nv[c][d] for c in cs)/1e8 if ok else 0)
        if not i or not ok:
            flow.append(None)
            mask.append(False)
            if i:
                price.append(price[-1])
            continue
        total = change = weight = 0.
        for c in cs:
            a,b,x,y = sh[c][p],sh[c][d],nv[c][p],nv[c][d]
            k = 1/SPLITS[c,d] if (c,d) in SPLITS else split(a,b,x,y)
            total += (b-a/k)*y/1e8
            change += a*(y/k-x)
            weight += a*x
        price.append(price[-1]*(1+change/weight))
        mask.append(True)
        flow.append(total)
    return dict(px=price, size=size, flow=flow, radar_flow=flow, complete=mask)
