import json, sys
sys.path.insert(0, "scripts")
import sources as S
for f in range(0, 4):
    u = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_bk"
         f"?page=1&num=100&sort=netamount&asc=0&fenlei={f}")
    try:
        r = json.loads(S.http(u, "https://finance.sina.com.cn/") or "[]") or []
        print("fenlei", f, len(r), [x.get("name") for x in r[:40]])
    except Exception as e:
        print("fenlei", f, "err", e)
