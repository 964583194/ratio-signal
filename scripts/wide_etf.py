"""Read-only public market quote normalization for seven broad-index sample baskets."""
from datetime import datetime,timedelta,timezone
import math,re
GROUPS={"沪深300":("510300","510310","510330","159919"),"科创50":("588000","588080","588050"),"上证50":("510050","530000","510100"),"中证500":("510500","159922","512500"),"中证1000":("512100","159845","159633"),"A500":("563360","159352","159338"),"创业板":("159915","159949","159952")}
CODES=tuple(c for cs in GROUPS.values() for c in cs)
def num(x):
 try:
  v=float(x)
  return v if math.isfinite(v) else None
 except (ValueError,TypeError):return None
def valid(c,amount,volume,buy,sell,ratio,time,source):
 amount,volume,buy,sell,ratio=map(num,(amount,volume,buy,sell,ratio))
 if c not in CODES or not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d",time or "") or amount is None or amount<0 or volume is None or volume<0:return None
 total=buy+sell if buy is not None and sell is not None else 0
 ok=buy is not None and sell is not None and buy>=0 and sell>=0 and total>0 and volume>0 and abs(total-volume)/volume<=.10
 return {"code":c,"amount":amount,"ratio":ratio if ratio is not None and ratio>0 else None,"buy":buy/total if ok else None,"time":time,"source":source}
def em(by):
 rows=[]
 for c in CODES:
  x=by.get(c,{})
  ts=num(x.get("f124"));t=(datetime.fromtimestamp(ts,timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M") if ts and 0<ts<4102444800 else "")
  r=valid(c,x.get("f6"),x.get("f5"),x.get("f34"),x.get("f35"),x.get("f10"),t,"东方财富")
  if r:rows.append(r)
 return rows
def tq(f):
 if len(f)<50 or not re.fullmatch(r"\d{14}",f[30]):return None
 t=f[30];amount=num(f[37])
 return valid(f[2],amount*1e4 if amount is not None else None,f[6],f[7],f[8],f[49],f"{t[:4]}-{t[4:6]}-{t[6:8]} {t[8:10]}:{t[10:12]}","腾讯")
def merge(*sources):
 out={}
 for rows in sources:
  for r in rows:
   if not r or r.get("code") not in CODES:continue
   c=r["code"];old=out.get(c)
   if old is None or r["time"]>old["time"] or (r["time"]==old["time"] and old.get("buy") is None and r.get("buy") is not None):out[c]=r
 return list(out.values())
