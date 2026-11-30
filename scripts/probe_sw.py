import re, urllib.request
H={"User-Agent":"Mozilla/5.0"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20).read().decode("utf-8","ignore")
seen=set()
for u in ["http://www.shcpe.com.cn/content/shcpe/index.html"]:
    try:
        t=get(u);print("OK",u,len(t))
        links=set(re.findall(r'href="([^"#]+)"[^>]*>\s*([^<]{0,40})<',t))
        for h,n in sorted(links):
            n=n.strip()
            if re.search("曲线|利率|数据|统计|行情|指数|发布",n): print("  ",h,n)
        for m in sorted(set(re.findall(r'["\']([^"\'\s]*(?:curve|Curve|yield|Yield|rate|Rate|api|json)[^"\'\s]*)["\']',t)))[:40]: print("  api",m)
    except Exception as e: print("ERR",u,e)
