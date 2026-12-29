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


def pending(z, codes, days):
    out = {}
    for c in sorted(set(codes)):
        nav = z['nav'].get(c, {})
        for d in days[-126:]:
            if positive(nav.get(d)) and d not in z['shares'].get(c, {}):
                out.setdefault(d, set()).add(c)
    return out


def repair(z, codes, days, sse, szse, limit=8):
    gaps = pending(z, codes, days)
    count = 0
    def add(c, d, value):
        nonlocal count
        if c in gaps.get(d, ()) and positive(value) and d not in z['shares'].get(c, {}):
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
