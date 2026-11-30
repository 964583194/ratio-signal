import re, urllib.request
H={"User-Agent":"Mozilla/5.0"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20).read().decode("utf-8","ignore")
t=get("http://www.shcpe.com.cn/content/shcpe/index.html")
for m in re.finditer(r'收益率|曲线|转贴现',t):
    print("CTX",re.sub(r"\s+"," ",t[max(0,m.start()-200):m.end()+200]));
print("SCRIPTS",re.findall(r'<script[^>]+src="([^"]+)"',t))
print("URLS",sorted(set(re.findall(r'url\s*[:=]\s*["\']([^"\']+)["\']',t)))[:60])
