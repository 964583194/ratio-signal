"""Read-only signal calculations. No orders or portfolio changes."""
import json
import math
import radar_support as RS
import os
from pathlib import Path
from statistics import mean

DATA = Path(__file__).resolve().parents[1] / "data"


def residual_rank(p, bench, rates, i):
    """OLS with intercept over the previous 120 windows. Drop collinear columns."""
    ref = range(i - 120, i + 1)
    if i < 125 or any(not bench[j] for j in range(i-125, i+1)):
        return None
    def dot(a,b):
        return sum(x*y for x,y in zip(a[:-1], b[:-1]))
    basis = []
    y = rates[i-120:i+1]
    for column in [[1.0]*121] + [[a[j]/a[j-w]-1 for j in ref]
                                 for a,w in [(p,5),(bench,5),(p,1)]]:
        for q in basis:
            c = dot(q,column)
            column = [a-c*b for a,b in zip(column,q)]
        norm = math.sqrt(dot(column,column))
        if norm > 1e-10:
            q = [a/norm for a in column]
            basis.append(q)
            c = dot(y,q)
            y = [a-c*b for a,b in zip(y,q)]
    return round(100*sum(a<y[-1] for a in y[:-1])/120,1)


def sector(g, bench):
    p,f,s = (g[k][:len(bench)] for k in ('px','flow','size'))
    clean = g.get('radar_flow',g['flow'])[:len(bench)]
    end = len(p)-1
    if end<124 or not all(p[-125:]) or not all(s[-125:]):
        return None
    rates = [sum(clean[i-4:i+1])/s[i] if i>=4 and min(s[i-4:i+1])>0 and None not in clean[i-4:i+1] else None
             for i in range(end+1)]
    events = []
    last = prev = -100
    for i in range(124,end+1):
        hist = rates[i-120:i]
        if None in hist or rates[i] is None or not all(p[i-5:i+1]):
            continue
        rank = sum(a<rates[i] for a in hist)
        if not (rates[i]>0 and rank>=108 and p[i]<=p[i-5] and sum(a>0 for a in f[i-4:i+1])>=4):
            continue
        skip = i==prev+1 or i<=last+5
        prev=i
        if skip:
            continue
        last=i
        high=max(p[i-4:i+1])
        j=next((a for a in range(i+1,min(end+1,i+6)) if p[a] and p[a]>high),None)
        if j is None:
            if end-i>=5:
                continue
        elif not (bench[j] and bench[j-1] and p[j]/p[j-1]>bench[j]/bench[j-1]):
            continue
        events.append([i,j,round(100*rates[i],2)])
    if None in rates[-121:]:
        return None
    return dict(p=p, f=[round(x,6) if x is not None else None for x in f], events=events,
                rank=round(100*sum(x<rates[-1] for x in rates[-121:-1])/120,1),
                ratio=round(100*rates[-1],3), abnormal=residual_rank(p,bench,rates,end) if all(p[-126:]) else None,
                out=rates[-1]<min(0,sorted(rates[-121:-1])[12]) and sum(x<0 for x in f[-5:])>=4)


def _history_amounts(history, required, days, http):
    """补历史成交额（搜狐日线，万元）。只补缺口，不用成交量乘收盘价推算。"""
    if not days:
        return
    gaps = [c for c in required if any(not RS.positive(history.get(d, {}).get(c)) for d in days)]
    # 每轮至多三批，轮换起点，停牌或新上市标的不会卡住后续补数。
    if not gaps:
        return
    import time
    start = (int(time.time() // 3600) * 23) % len(gaps)
    gaps = (gaps[start:] + gaps[:start])[:24]
    for i in range(0, len(gaps), 8):
        batch = gaps[i:i+8]
        url = ('https://q.stock.sohu.com/hisHq?code=' + ','.join('cn_' + c for c in batch)
               + '&start=' + days[0].replace('-', '') + '&end=' + days[-1].replace('-', '')
               + '&stat=1&order=D&period=d&rt=json')
        try:
            rows = json.loads(http(url, 'https://q.stock.sohu.com/', tries=1, timeout=6))
            for row in rows:
                key = row.get('code', '')
                if row.get('status') != 0 or key not in {'cn_' + c for c in batch}:
                    continue
                c = key[3:]
                values = {}
                for a in row['hq']:
                    if not a or a[0] not in days:
                        continue
                    try:
                        low, high, lots, amount = map(float, a[5:9])
                        if (all(RS.positive(v) for v in (low, high, lots, amount))
                                and low * .98 <= amount * 100 / lots <= high * 1.02):
                            values[a[0]] = round(amount / 10000, 6)
                    except (TypeError, ValueError):
                        continue
                # 与已有腾讯快照核对口径，腾讯按万元取整。
                if any(abs(v - history[d][c]) > max(.00011, .001*v)
                       for d, v in values.items() if RS.positive(history.get(d, {}).get(c))):
                    continue
                for d, v in values.items():
                    if v > 0 and not RS.positive(history.get(d, {}).get(c)):
                        history.setdefault(d, {})[c] = v
        except Exception as exc:
            print('量能历史待补', batch[0], exc)


def volume(groups, codes, dates, cache, http, sessions=None):
    """成交额按真实收盘日入库。统计窗口始终截止于资金榜单日。"""
    import freshness as F
    now = F.beijing_now()
    today = now.date().isoformat()
    allowed = sorted(set(dates[-25:]) | set((sessions or dates)[-30:]))
    history = {d: dict(cache.get(d, {})) for d in allowed}
    required = sorted({c for cs in codes.values() for c in cs})
    if http:
        latest = allowed[-1]
        todo = [c for c in required if not RS.positive(history[latest].get(c))]
        for start in range(0, len(todo), 50):
            batch = todo[start:start+50]
            symbols = ','.join(('sh' if c.startswith('5') else 'sz') + c for c in batch)
            try:
                text = http('https://qt.gtimg.cn/q=' + symbols, 'https://gu.qq.com/', tries=1, timeout=4)
            except Exception as exc:
                print('量能收盘待补', batch[0], exc)
                continue
            for line in text.split(';'):
                try:
                    a = line.split('"')[1].split('~')
                    stamp = a[30]
                    day = stamp[:4] + '-' + stamp[4:6] + '-' + stamp[6:8]
                    if (a[2] not in batch or day not in history or day > today
                            or len(stamp) < 12 or not stamp[:12].isdigit() or stamp[8:12] < '1500'):
                        continue
                    amount = round(float(a[37]) / 10000, 6)
                    if RS.positive(amount) and not RS.positive(history[day].get(a[2])):
                        history[day][a[2]] = amount
                except (IndexError, ValueError):
                    continue
        _history_amounts(history, required, [d for d in allowed if d < today][-25:], http)
    for k, group in groups.items():
        cs = sorted(set(codes.get(k, [])))
        amounts = [sum(history[d][c] for c in cs) for d in dates[-25:]
                   if cs and all(RS.positive(history[d].get(c)) for c in cs)]
        group['volumeDays'] = len(amounts)
        group.pop('volume', None)
        if len(amounts) == 25:
            group['volume'] = round(mean(amounts[-5:]) / mean(amounts[:20]), 2)
    return history


def write_file(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
    os.replace(tmp,path)


def theme_row(raw, dates, bench, name, cs, split):
    g = RS.theme_data(raw, dates, cs, split, RS.BASE_DATE.get(name, ''))
    count = 0
    for ok in reversed(g['complete']):
        if not ok:
            break
        count += 1
    row = sector(g, bench)
    if not row:
        if count < 5 or name not in RS.BASE_DATE:
            return None
        row = dict(p=g['px'], f=g['flow'], events=[], rank=None, abnormal=None,
                   ratio=round(100*sum(g['flow'][-5:])/g['size'][-1],3), out=False, observing=True)
    row.update(complete=g['complete'], codes=cs, validDays=count)
    if name in EXTRA_NAMES:
        row['contributions'] = {}
        for c in cs + RS.EXTRA.get(name, []):
            part = RS.theme_data(raw, dates[-6:], [c], split)['flow'][1:]
            row['contributions'][c] = None if None in part else round(sum(part),6)
    return row


EXTRA_NAMES = {'信息安全','工业软件','电网设备','大数据产业','储能电池'}
WATCH = {'液冷': [('英维克','sz002837'),('申菱环境','sz301018')],
         '机器视觉': [('奥普特','sh688686'),('凌云光','sh688400')],
         '核电': [('中证核能精选','932688'),('中国核电','sh601985'),('中国广核','sz003816')]}


def watch_prices(dates, http):
    import sources as S
    from concurrent.futures import ThreadPoolExecutor
    if not http:
        return {}
    def fetch(code):
        try:
            if code == '932688':
                url = ('https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=932688'
                       '&startDate='+dates[-6].replace('-','')+'&endDate='+dates[-1].replace('-',''))
                data = json.loads(http(url,'https://www.csindex.com.cn/',tries=1,timeout=7))
                series = {S.iso(x['tradeDate']):float(x['close']) for x in data['data'] if x.get('close')}
            else:
                url = 'https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param='+code+',day,,,65'
                data = json.loads(http(url,'https://gu.qq.com/',tries=1,timeout=7))
                series = {x[0]:float(x[2]) for x in data['data'][code]['day']}
            prices = [series[d] for d in dates[-6:]]
            if all(RS.positive(x) for x in prices):
                return [round(100*(prices[-1]/prices[i]-1),2) for i in (-2,0)]
        except Exception as exc:
            print('观察池待补',code,str(exc)[:80])
        return None
    codes = [c for rows in WATCH.values() for _,c in rows]
    with ThreadPoolExecutor(4) as ex:
        return dict(zip(codes,ex.map(fetch,codes)))


def build(data,G,top,http=None,raw=None):
    dates=data['series']['dates']
    prices=RS.benchmark(DATA)
    if [d for d in sorted(prices) if dates[0]<=d<=dates[-1]]!=dates or not all(prices[d] for d in dates):
        raise ValueError('沪深300日期未对齐，保留上次完整雷达')
    bench=[prices[d] for d in dates]
    groups={}
    industry=[k for k,v in data['series']['g'].items() if v['kind']=='行业']
    for k in industry:
        row=sector(G[k],bench)
        if row:
            groups[k]=row
    excluded = {k:sum(not ok for ok in data['series']['g'][k]['complete'][-125:])
                for k in industry if k not in groups}
    themes, missing = {}, []
    if raw:
        import sources
        for name, cs in RS.THEMES.items():
            try:
                row = theme_row(raw, dates, bench, name, cs, sources.split_ratio)
                if row:
                    themes[name] = row
                else:
                    missing.append(name)
            except Exception as exc:
                missing.append(name)
                print('::warning::细分跳过',name,exc)
    if not groups:
        raise ValueError('行业历史不足')
    volume_missing = volume_repair = None
    import freshness as F
    import radar_log
    codes={k: data['series']['g'][k]['codes'] for k in industry}
    codes.update(RS.THEMES)
    try:
        path=DATA/'raw'/'radar_amount.json'
        cache=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        sessions = sorted(set(prices) | set(F.market_dates(DATA)))
        history=volume({**groups, **themes}, codes, dates, cache, http, sessions)
        # 新上市前不可能有成交额，区分样本积累和可修复的历史缺口。
        volume_repair = sum(not RS.positive(history.get(d, {}).get(c))
                            for c in {c for cs in codes.values() for c in cs}
                            for d in dates[-25:] if raw and d in raw["shares"].get(c, {}))
        volume_missing = sum(not RS.positive(history[sessions[-1]].get(c))
                             for c in {c for cs in codes.values() for c in cs})
        if http and history != cache:
            write_file(path,history)
    except Exception as exc:
        print('::warning::量能未更新，仍计算资金和价格',exc)
    path = DATA/'flow_radar.json'
    prev = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    if prev and prev["dates"][-1] > dates[-1]:
        raise ValueError("雷达日期倒退，保留已有档案")
    prior = prev.get('watchPrices', {}) if prev and prev['dates'][-1]==dates[-1] else {}
    journal = radar_log.advance(prev.get("journal"), {**groups, **themes}, codes, dates,
                                bench, raw, F.beijing_now())
    market_date = max(prices)
    prices = watch_prices(dates,http)
    prior.update({k:v for k,v in prices.items() if v})
    write_file(path,dict(dates=dates,bench=bench,groups=groups,watch=WATCH,watchPrices=prior,total=len(industry),
               journal=journal,marketDate=market_date,
               excluded=excluded,themes=themes,themeMissing=missing,volumeMissing=volume_missing,volumeRepair=volume_repair))
