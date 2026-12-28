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


def volume(groups, top, dates, cache, http):
    """Batch close quotes only. No substitutions for missing dates or constituents."""
    codes={k:sorted(set(c for name in (k.replace('（含','|').rstrip('）').split('|'))
                          for c in top.get(name,[]))) for k in groups}
    required=sorted(set(c for cs in codes.values() for c in cs))
    day=dates[-1]
    history={d:cache[d] for d in dates[-25:] if d in cache}
    today=history.setdefault(day,{})
    todo=[c for c in required if c not in today]
    for start in range(0,len(todo),50):
        batch=todo[start:start+50]
        symbols=','.join(('sh' if c.startswith('5') else 'sz')+c for c in batch)
        text=http('https://qt.gtimg.cn/q='+symbols,'https://gu.qq.com/',tries=1,timeout=4)
        for line in text.split(';'):
            try:
                a=line.split('"')[1].split('~')
                if a[2] not in batch or a[30][:8]!=day.replace('-','') or len(a[30])<12 or a[30][8:12]<'1500':
                    continue
                amount=float(a[37])/10000
                if math.isfinite(amount) and amount>0:
                    today[a[2]]=round(amount,6)
            except (IndexError,ValueError):
                continue
    for k,cs in codes.items():
        amounts=[sum(history[d][c] for c in cs) for d in dates[-25:]
                 if cs and d in history and all(c in history[d] for c in cs)]
        groups[k]['volumeDays']=len(amounts)
        if len(amounts)==25 and sum(amounts[:20])>0:
            groups[k]['volume']=round(mean(amounts[-5:])/mean(amounts[:20]),2)
    return history


def write_file(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
    os.replace(tmp,path)


def build(data,G,top,http=None,raw=None):
    dates=data['series']['dates']
    prices=dict((a[0],a[-1]) for a in json.loads((DATA/'etf300.json').read_text(encoding='utf8'))['series'])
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
                g = RS.theme_data(raw,dates,cs,sources.split_ratio)
                row = sector(g,bench)
                if row:
                    themes[name] = dict(row, complete=g['complete'], codes=cs)
                else:
                    missing.append(name)
            except Exception as exc:
                missing.append(name)
                print('::warning::细分跳过',name,exc)
    if not groups:
        raise ValueError('行业历史不足')
    if http:
        try:
            path=DATA/'raw'/'radar_amount.json'
            cache=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
            write_file(path,volume(groups,top,dates,cache,http))
        except Exception as exc:
            print('量能未更新，仍计算资金和价格',exc)
    write_file(DATA/'flow_radar.json',dict(dates=dates,bench=bench,groups=groups,total=len(industry),excluded=excluded,themes=themes,themeMissing=missing))
