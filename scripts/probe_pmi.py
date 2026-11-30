import json, sys, time, urllib.parse
sys.path.insert(0, "scripts")
import sources as S
out = {}
# 1 国家统计局 easyquery：制造业 PMI 分项
try:
    S.http("https://data.stats.gov.cn/easyquery.htm?cn=A01", "https://data.stats.gov.cn/")
    q = {"m": "QueryData", "dbcode": "hgyd", "rowcode": "zb", "colcode": "sj", "wds": "[]",
         "dfwds": json.dumps([{"wdcode": "zb", "valuecode": "A0B01"}, {"wdcode": "sj", "valuecode": "LAST300"}]), "k1": str(int(time.time()*1000))}
    t = S.http("https://data.stats.gov.cn/easyquery.htm?" + urllib.parse.urlencode(q), "https://data.stats.gov.cn/easyquery.htm?cn=A01")
    d = json.loads(t)
    nodes = d["returndata"]["wdnodes"][0]["nodes"]
    print("stats zb", [(n["code"], n["cname"]) for n in nodes])
    rows = {}
    for x in d["returndata"]["datanodes"]:
        zb = [w["valuecode"] for w in x["wds"] if w["wdcode"] == "zb"][0]
        sj = [w["valuecode"] for w in x["wds"] if w["wdcode"] == "sj"][0]
        if x["data"]["hasdata"]:
            rows.setdefault(zb, {})[sj] = x["data"]["data"]
    for k, v in rows.items():
        ks = sorted(v); print("stats", k, len(ks), ks[0], ks[-1], v[ks[-1]])
    out["stats"] = rows
except Exception as e:
    print("stats err", repr(e)[:300])
# 2 东方财富 datacenter
try:
    u = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_ECONOMY_PMI&columns=ALL&pageSize=500&sortColumns=REPORT_DATE&sortTypes=-1")
    d = json.loads(S.http(u, "https://data.eastmoney.com/"))
    r = d["result"]["data"]; print("em", len(r), r[0])
    out["em"] = r
except Exception as e:
    print("em err", repr(e)[:300])
# 3 akshare
try:
    import akshare as ak
    for fn in ["macro_china_pmi", "index_pmi_man_cx", "macro_china_pmi_yearly"]:
        try:
            df = getattr(ak, fn)(); print("ak", fn, df.shape, list(df.columns)[:8]); print(df.tail(2).to_string()[:400])
        except Exception as e: print("ak", fn, "err", repr(e)[:200])
except Exception as e:
    print("ak err", e)
import os; os.makedirs("probe", exist_ok=True)
json.dump(out, open("probe/pmi.json", "w"), ensure_ascii=False)
