import sys, time, json, os
sys.path.insert(0, "scripts")
import live as LV
rows = {}
for po in (1, 0):
    for pn in range(1, 8):
        for t in range(4):
            try:
                c = LV._get("/api/qt/clist/get", {"pn": pn, "pz": 100, "po": po, "np": 1, "fltt": 2, "invt": 2, "fid": "f62",
                            "fs": "m:90 t:2", "fields": "f12,f14,f3,f62,f13", "ut": "b2884a393a59ad64002292a3e90d46a5"},
                            ("push2", "82.push2", "push2delay"))
                x = (c.get("data") or {}).get("diff") or []
                tot = (c.get("data") or {}).get("total")
                break
            except Exception as e:
                print("fail", po, pn, e); time.sleep(5 + 5 * t); x = None
        if x is None: continue
        for r in x: rows[r["f12"]] = r
        print(po, pn, len(x), "total", tot, "have", len(rows))
        time.sleep(1.5)
        if len(x) < 100: break
sw = {r["f14"]: r["f12"] for r in rows.values() if r["f14"] in LV.SW1}
print("SW1", len(sw), json.dumps(sw, ensure_ascii=False))
print("missing", [n for n in LV.SW1 if n not in sw])
# 试一次 ulist
if sw:
    c = LV._get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f3,f62", "secids": ",".join("90." + v for v in sw.values()),
                "ut": "fa5fd1943c7b386f172d6893dbfba10b"}, ("push2", "82.push2", "push2delay"))
    d = (c.get("data") or {}).get("diff") or []
    print("ulist", len(d), d[:3])
os.makedirs("probe", exist_ok=True); json.dump(sw, open("probe/sw1.json", "w"), ensure_ascii=False)
