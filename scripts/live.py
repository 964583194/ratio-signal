"""资金页"今天盘中"的服务器快照（实验，2026-11-30）：手机浏览器直接取东方财富取不到时，页面改读这份。

data/live.json：4 只沪深300 ETF 今天已成交（亿元）、近 20 天日均、沪深300 涨跌；行业主力资金（东方财富大单估算，亿元）。
只作参考，不改任何买卖。由 .github/workflows/live.yml 在尾盘跑（cron-job.org 触发，GitHub 自带定时兜底）。
"""
import datetime as dt
import json
import os
import urllib.parse

import sources as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "live.json")
ETF = [("1.510300", "华泰柏瑞"), ("1.510310", "易方达"), ("1.510330", "华夏"), ("0.159919", "嘉实")]
REF = "https://quote.eastmoney.com/"


def _get(path, q, hosts):
    last = None
    for h in hosts:
        try:
            return S.jget(f"https://{h}.eastmoney.com{path}?" + urllib.parse.urlencode(q), REF)
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


def main():
    now = dt.datetime.utcnow() + dt.timedelta(hours=8)
    today = now.date().isoformat()
    q = _get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f2,f3,f6",
             "secids": ",".join(e[0] for e in ETF) + ",1.000300", "ut": "fa5fd1943c7b386f172d6893dbfba10b"},
             ("push2", "82.push2", "push2delay"))
    by = {r["f12"]: r for r in (q.get("data") or {}).get("diff") or []}
    etfs = []
    for sid, nm in ETF:
        a = S.em_amount(sid, (now - dt.timedelta(days=45)).strftime("%Y%m%d"))
        hist = [v for d, v in sorted(a.items()) if d < today][-20:]
        r = by.get(sid[2:], {})
        etfs.append({"code": sid[2:], "name": nm, "am": round((r.get("f6") or 0) / 1e8, 2),
                     "av": round(sum(hist) / len(hist), 2) if hist else None})
    hs = by.get("000300", {})
    c = _get("/api/qt/clist/get", {"pn": 1, "pz": 200, "po": 1, "np": 1, "fltt": 2, "invt": 2, "fid": "f62",
             "fs": "m:90 t:2", "fields": "f12,f14,f3,f62", "ut": "b2884a393a59ad64002292a3e90d46a5"},
             ("push2", "82.push2", "push2delay"))
    sec = [{"n": r["f14"], "c": r["f3"], "v": round(r["f62"] / 1e8, 2)}
           for r in (c.get("data") or {}).get("diff") or [] if isinstance(r.get("f62"), (int, float))]
    out = {"time": now.strftime("%Y-%m-%d %H:%M"), "hs300": {"p": hs.get("f2"), "c": hs.get("f3")}, "etfs": etfs, "sec": sec}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print("今天盘中快照：", out["time"], "ETF", [(e["code"], e["am"], e["av"]) for e in etfs], "行业", len(sec))


if __name__ == "__main__":
    main()
