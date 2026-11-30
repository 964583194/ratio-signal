import re, urllib.request, ssl
H={"User-Agent":"Mozilla/5.0"}
for u in ["https://www.shcpe.com.cn/content/shcpe/index.html","https://www.shcpe.com.cn/content/shcpe/data.html",
          "https://www.chinamoney.com.cn/chinese/bkcurvrty/"]:
    try:
        t=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20).read().decode("utf-8","ignore")
        print("OK",u,len(t))
        for m in set(re.findall(r'href="([^"]+)"[^>]*>([^<]*(?:曲线|利率|数据|行情|统计)[^<]*)<',t)): print("  ",m)
        for m in set(re.findall(r'["\'](/[^"\']*(?:curve|Curve|yield|rate|api)[^"\']*)["\']',t))[:30]: print("  api",m)
    except Exception as e: print("ERR",u,e)
