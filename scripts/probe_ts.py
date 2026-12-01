import sys, time
sys.path.insert(0, "scripts")
import topsig as T
t = time.time(); s = T.tencent_snapshot(); print("腾讯快照", len(s), round(time.time() - t), "秒", list(s.items())[:3], flush=True)
xs = sorted((a for p, a in s.values()), reverse=True); print("两市成交额(亿)", round(sum(xs) / 1e8), "前5%占", round(sum(xs[:len(xs)//20]) / sum(xs), 4))
