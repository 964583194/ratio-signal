"""每月一次：全部沪深 A 股月线（前复权收盘 + 成交额），分片并行抓取。用法：python breadth_fetch.py 分片号 分片数 输出文件"""
import json
import os
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import sources as S

UT = "fa5fd1943c7b386f172d6893dbfba10b"


def codes():
    out, miss = [], 0
    for pn in range(1, 80):
        q = urllib.parse.urlencode({"pn": pn, "pz": 200, "po": 1, "np": 1, "fltt": 2, "invt": 2, "fid": "f12",
                                    "fs": "m:0 t:6,m:0 t:80,m:1 t:2,m:1 t:23", "fields": "f12,f13", "ut": UT})
        d = None
        for k in range(4):      # 2026-12-01：连着翻页常被拒，换着主机、等久一点；某页取不到就跳过
            try:
                h = ("push2", "push2delay", "82.push2", "push2")[k]
                d = S.jget(f"https://{h}.eastmoney.com/api/qt/clist/get?" + q, "https://quote.eastmoney.com/")
                break
            except Exception:  # noqa: BLE001
                time.sleep(3 * (k + 1))
        if d is None:
            miss += 1
            if miss > 6:
                break
            continue
        rows = ((d or {}).get("data") or {}).get("diff") or []
        if not rows:
            break
        out += [f"{r['f13']}.{r['f12']}" for r in rows]
        time.sleep(.6)
    # 名单取不全时，用上个月存下的股票名单补上（新上市的少几只没关系）
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw", "stock_prev12.json"), encoding="utf-8") as fh:
            old = list((json.load(fh).get("closes") or {}).keys())
        if len(set(out)) < 4500:
            print("股票名单只取到", len(set(out)), "只，用上个月的名单补", len(old), "只")
            out += old
    except (OSError, ValueError):
        pass
    return sorted(set(out))


T0 = time.time()


def tencent(sec):
    """备用（2026-12-01）：腾讯月K（前复权）。只用收盘算宽度；成交额不准，不用（集中度沿用之前东方财富算的）"""
    sym = ("sh" if sec.startswith("1.") else "sz") + sec[2:]
    j = S.jget(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},month,,,240,qfq", "https://gu.qq.com/")
    d = (j.get("data") or {}).get(sym) or {}
    k = d.get("qfqmonth") or d.get("month") or []
    out = [[z[0][:7], float(z[2]), -1] for z in k if len(z) > 2 and z[0] >= "2009-01"]   # 腾讯成交量口径不一（11-12 算出集中度 87%），成交额不用，记 -1
    if not out:
        raise ValueError("腾讯没有月线")
    return out


def one(sec):
    if time.time() - T0 > 48 * 60:      # 快到时间了，剩下的不抓，先把已抓到的存下来
        return sec, None
    q = urllib.parse.urlencode({"secid": sec, "fields1": "f1", "fields2": "f51,f53,f57", "klt": "103", "fqt": "1",
                                "beg": "20090101", "end": "20500101", "ut": UT})
    for k in range(3):
        # 2026-12-01：东方财富对 GitHub 的机器几乎全拒，先用腾讯，取不到再试东方财富
        try:
            return sec, tencent(sec)
        except Exception:  # noqa: BLE001
            pass
        for host in ("push2his", "33.push2his"):
            try:
                j = S.jget(f"https://{host}.eastmoney.com/api/qt/stock/kline/get?" + q, "https://quote.eastmoney.com/")
                return sec, [[a.split(",")[0][:7], float(a.split(",")[1]), float(a.split(",")[2])]
                             for a in (j.get("data") or {}).get("klines") or []]
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        time.sleep(2 * (k + 1))
    return sec, None


if __name__ == "__main__":
    i, n, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    cs = codes()
    print("股票总数", len(cs))
    cs = cs[i::n]
    res, fail = {}, 0
    with ThreadPoolExecutor(4) as ex:
        for sec, r in ex.map(one, cs):
            if r:
                res[sec] = r
            else:
                fail += 1
    print(f"分片 {i}/{n}：{len(cs)} 只，成功 {len(res)}，失败 {fail}")
    if len(res) < len(cs) * 0.5:
        raise SystemExit("失败太多")     # 一半以上没抓到就不交；合并时总数不到 4000 只也不更新
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, separators=(",", ":"))
