"""临时：抓红利低波50（H30269，全收益 H20269）收盘、市盈率、全收益，存到 data/raw/hl50*.csv，给本地回测用"""
import csv, os, time, sources as S
R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")
def save(nm, d):
    with open(os.path.join(R, nm), "w", newline="") as fh:
        w = csv.writer(fh)
        for k, v in sorted(d.items()):
            w.writerow([k, v])
    print(nm, len(d), min(d) if d else None, max(d) if d else None)
def get(code, col):
    for rnd in range(3):
        for nm, f in (("中证官网", lambda: S.cs_perf(code, col, "20100101")),
                      ("东方财富", lambda: S.em_kline("2." + code, "19900101") if col == "close" else {})):
            try:
                d = f()
                if d and len(d) > 500:
                    print(code, col, nm); return d
            except Exception as e:  # noqa: BLE001
                print(code, col, nm, "失败", str(e)[:80])
        time.sleep(10)
    return {}
save("hl50.csv", get("H30269", "close"))
save("hl50_tr.csv", get("H20269", "close"))
save("hl50_pe.csv", get("H30269", "peg"))
