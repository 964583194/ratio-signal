"""临时：用银行指数基金的复权净值（日增长率连乘、分红加回）当中证银行全收益的替身；存 CSV 给本地回测"""
import csv, json, os, re, sources as S
R = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")
for code in ("512800", "001594", "240019", "160631"):
    try:
        t = S.http(f"https://fund.eastmoney.com/pingzhongdata/{code}.js", "https://fund.eastmoney.com/")
        L = json.loads(re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", t).group(1))
        nm = re.search(r'fS_name\s*=\s*"([^"]*)"', t)
        v, out = 1.0, {}
        for p in L:
            er = p.get("equityReturn")
            v *= 1 + (float(er) / 100 if er not in (None, "") else 0)
            out[S._ms(p["x"])] = round(v, 6)
        with open(os.path.join(R, f"bkfund_{code}.csv"), "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["date", "value"]); [w.writerow([k, x]) for k, x in sorted(out.items())]
        print(code, nm.group(1) if nm else "", len(out), min(out), max(out))
    except Exception as e:  # noqa: BLE001
        print(code, "失败", e)
