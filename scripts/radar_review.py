"""Offline event study, no production imports. python scripts/radar_review.py data"""
import json, sys, statistics as st
from pathlib import Path

def study(folder):
    q,s=[json.loads((Path(folder)/(k+'.json')).read_text()) for k in ('flow_radar','secflow')]
    d,b=q['dates'],q['bench']
    assert d==s['series']['dates'] and d==sorted(set(d)) and d[-1]==s['date']
    print('区间',d[0],d[-1],len(d),'扫描',len(q['groups']),q['total'])
    events=[]
    for k,g in q['groups'].items():
        mask=s['series']['g'][k]['complete']
        for i,j,_ in g['events']:
            if j is not None and j+1<len(d) and i>=9 and all(mask[i-9:j+42]):
                events.append((k,j+1,g['p'],mask))
    def show(label,a):
        if not a: return
        ret,rel,hold=zip(*a)
        print(label,len(a),sum(x>0 for x in ret),*[round(x,3) for x in
              (st.mean(ret), st.median(ret), min(ret), st.mean(rel), st.mean(hold))])
    def test(pool,span,rule):
        a=[]
        for k,t,p,m in pool:
            if t+span>=len(d) or not all(m[t:t+span+1]): continue
            left=1.
            r=days=bench=0.
            for i in range(t,t+span):
                def below(w,n):
                    return all(p[j]<st.mean(p[j-w+1:j+1]) for j in range(i-n+1,i+1))
                sale=0
                if rule=='分批':
                    if i>t and below(20,2): sale=left
                    elif left==1 and i>t and below(10,2): sale=.5
                elif rule:
                    w,n=rule
                    if i>=t+n-1 and below(w,n): sale=left
                if i+1==t+span: sale=left
                if sale:
                    r+=sale*(p[i+1]/p[t]-1)*100
                    bench+=sale*(b[i+1]/b[t]-1)*100
                    days+=sale*(i+1-t)
                    left-=sale
                if not left: break
            a.append((r,r-bench,days))
        show(str(rule or '持有')+' '+str(span),a)
    print('方式 上限 样本 盈利笔 平均% 中位% 最差% 超额百分点 加权天数')
    for h in (5,10,20,40,60): test(events,h,None)
    for rule in [(5,1),(10,2),(20,2),'分批']:test(events,40,rule)
    print('10日线按突破日期切分，非独立样本外')
    for late in [False,True]:test([x for x in events if (d[x[1]-1]>='2026-07-01')==late],40,(10,2))
    print('独立价格候选：20日新高，20日线抬升，20日跑赢基准，40日冷却')
    pool=[]
    for k,g in q['groups'].items():
        p=g['p']; m=s['series']['g'][k]['complete']; last=-100
        for j in range(125,len(d)-1):
            if j-last<=40 or not all(m[j-124:j+1]): continue
            if p[j]>max(p[j-20:j]) and p[j]>p[j-20] and p[j]/p[j-20]>b[j]/b[j-20]:
                pool.append((k,j+1,p,m));last=j
    for rule in [None,(10,2),'分批']:test(pool,40,rule)
    print('突破明细')
    for k,t,p,m in sorted(events,key=lambda x:x[1]): print(d[t-1], k, '起算',d[t])
if __name__=='__main__':study(sys.argv[1] if len(sys.argv)>1 else 'data')
