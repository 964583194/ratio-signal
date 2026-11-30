"""临时：找中证银行的全收益 / 股息率数据"""
import json, sources as S
p = S.cs_perf("399986", "close", "20240101")
print("价格", len(p))
url = "https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=399986&startDate=20261101&endDate=20261130"
rows = S.jget(url, "https://www.csindex.com.cn/").get("data") or []
print("perf 字段", list(rows[0].keys()) if rows else None, rows[-1] if rows else None)
for code in ("H00986", "H20986", "H09986", "H30986", "000986", "H00999", "930986"):
    for nm, f in (("官网", lambda c: S.cs_perf(c, "close", "20150101")), ("东方财富", lambda c: S.em_kline("2." + c, "20150101"))):
        try:
            t = f(code)
            ds = sorted(set(t) & set(S.cs_perf("399986", "close", "20150101")))
            px = S.cs_perf("399986", "close", "20150101")
            r = [t[d] / px[d] for d in ds]
            jumps = sum(abs(b / a - 1) > 0.01 for a, b in zip(r, r[1:]))
            print(code, nm, len(t), "重叠", len(ds), "比值首尾", round(r[0], 4) if r else None, round(r[-1], 4) if r else None, "跳 >1% 天数", jumps)
        except Exception as e:  # noqa: BLE001
            print(code, nm, "失败", str(e)[:60])
try:
    import akshare as ak
    fn = getattr(ak, "stock_zh_index_value_csindex", None) or getattr(ak, "index_value_csindex", None)
    df = fn(symbol="399986"); print("日度指标列", list(df.columns)); print(df.tail(3).to_string())
except Exception as e:  # noqa: BLE001
    print("日度指标失败", e)
try:
    import akshare as ak
    for f in ("stock_zh_index_hist_csindex",):
        df = getattr(ak, f)(symbol="H20986", start_date="20240101", end_date="20261130"); print(f, df.columns.tolist(), len(df), df.tail(2).to_string())
except Exception as e:  # noqa: BLE001
    print("ak 全收益失败", e)
print("cache bank_tr 来源？", open("../data/health.json").read()[:0])
