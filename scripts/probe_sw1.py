import sys, json
sys.path.insert(0, "scripts")
import live as LV
c = LV._get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f3,f62,f164,f174,f109,f160,f184,f165,f175", "ut": "fa5fd1943c7b386f172d6893dbfba10b",
            "secids": ",".join("90." + v for v in LV.SWC.values())}, ("push2delay", "push2", "82.push2"))
d = (c.get("data") or {}).get("diff") or []
print("n", len(d)); [print(r) for r in d[:4]]
