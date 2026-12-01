import sys, json, time, re
sys.path.insert(0, "scripts")
import live as LV
cand = [f"BK{n:04d}" for n in range(400, 1300)]
hit = {}
for k in range(0, len(cand), 300):
    part = cand[k:k + 300]
    for t in range(3):
        try:
            c = LV._get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f3,f62,f164,f174", "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                        "secids": ",".join("90." + v for v in part)}, ("push2delay", "push2", "82.push2"))
            for r in (c.get("data") or {}).get("diff") or []:
                if re.search(r"300|50|500|1000|创业|科创|A500|中证|上证|深证|HS|MSCI|成份|180|380|100", str(r.get("f14"))):
                    hit[r["f12"]] = r
            break
        except Exception as e:
            print("fail", e); time.sleep(20)
    time.sleep(15)
for k, r in sorted(hit.items()): print(k, r.get("f14"), r.get("f62"), r.get("f164"))
# 指数本身能不能取到主力
c = LV._get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f3,f62,f164,f174", "ut": "fa5fd1943c7b386f172d6893dbfba10b",
            "secids": "1.000300,1.000016,1.000905,1.000852,0.399006,1.000688,1.000510"}, ("push2delay", "push2", "82.push2"))
print("idx", (c.get("data") or {}).get("diff"))
