import sys, json, time
sys.path.insert(0, "scripts")
import live as LV
cand = [f"BK{n:04d}" for n in list(range(400, 1000)) + list(range(1000, 1300))]
found = {}
for k in range(0, len(cand), 300):
    part = cand[k:k + 300]
    for t in range(3):
        try:
            c = LV._get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f3,f62", "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                        "secids": ",".join("90." + v for v in part)}, ("push2delay", "push2", "82.push2"))
            d = (c.get("data") or {}).get("diff") or []
            print(k, "got", len(d))
            for r in d:
                if r.get("f14") in LV.SW1: found.setdefault(r["f14"], []).append(r["f12"])
            break
        except Exception as e:
            print(k, "fail", e); time.sleep(20)
    time.sleep(15)
print("SW1", len(found), json.dumps(found, ensure_ascii=False))
print("missing", [n for n in LV.SW1 if n not in found])
