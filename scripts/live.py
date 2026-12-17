"""资金页"今天盘中"的服务器快照（实验，2026-11-30）：手机浏览器直接取东方财富取不到时，页面改读这份。

data/live.json：4 只沪深300 ETF 今天已成交（亿元）、近 20 天日均、沪深300 涨跌；行业主力资金（东方财富大单估算，亿元）。
只作参考，不改任何买卖。由 .github/workflows/live.yml 在尾盘跑（cron-job.org 触发，GitHub 自带定时兜底）。
"""
import datetime as dt
import time
import json
import os
import urllib.parse

import sources as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "live.json")
ETF = [("1.510300", "华泰柏瑞"), ("1.510310", "易方达"), ("1.510330", "华夏"), ("0.159919", "嘉实")]
REF = "https://quote.eastmoney.com/"
# 宽基（2026-12-01 加）：指数本身就能取到成分股主力净额
BIDX = [("1.000300", "沪深300"), ("1.000510", "A500"), ("1.000016", "上证50"), ("1.000905", "中证500"),
        ("1.000852", "中证1000"), ("0.399006", "创业板指"), ("1.000688", "科创50")]


def _m(r):
    nb = lambda x: round(x / 1e8, 2) if isinstance(x, (int, float)) else None
    nm = lambda x: x if isinstance(x, (int, float)) else None
    return {"c": nm(r.get("f3")), "v": nb(r.get("f62")), "v5": nb(r.get("f164")), "v10": nb(r.get("f174")), "c5": nm(r.get("f109")), "c10": nm(r.get("f160"))}


SWC = {"公用事业": "BK0427", "农林牧渔": "BK0433", "纺织服饰": "BK0436", "煤炭": "BK0437", "食品饮料": "BK0438", "家用电器": "BK0456", "石油石化": "BK0464", "有色金属": "BK0478", "钢铁": "BK0479", "传媒": "BK0486", "环保": "BK0728", "美容护理": "BK1035", "电力设备": "BK1200", "电子": "BK1201", "房地产": "BK1202", "非银金融": "BK1203", "国防军工": "BK1204", "机械设备": "BK1205", "基础化工": "BK1206", "计算机": "BK1207", "建筑材料": "BK1208", "建筑装饰": "BK1209", "交通运输": "BK1210", "汽车": "BK1211", "轻工制造": "BK1212", "商贸零售": "BK1213", "社会服务": "BK1214", "通信": "BK1215", "医药生物": "BK1216", "综合": "BK1217", "银行": "BK1283"}   # 申万一级在东方财富的板块编号，见下面
XB = {"BK0473": "券商", "BK0474": "保险", "BK1036": "半导体", "BK1037": "消费电子", "BK1106": "创新药", "BK0963": "商业航天", "BK0732": "黄金股", "BK0737": "软件服务", "BK1090": "机器人", "BK1128": "CPO", "BK0877": "PCB", "BK0890": "MLCC",
      "BK1793": "物理AI", "BK0800": "人工智能", "BK1792": "算力租赁", "BK0706": "脑机接口", "BK0899": "CRO"}   # 2026-12-02 盘中也拆细（编号已在东方财富核对）；已包含在对应一级行业里，不能相加。机器人=BK1090机器人概念（2026-12-17加，接口返回名已核实），跨机械/电子/汽车等行业，与一级行业重叠同样不能相加
PAR = {"通信": "通信（含CPO）", "电子": "电子（含半导体）", "非银金融": "非银金融（含券商、保险）", "医药生物": "医药生物（含创新药）", "国防军工": "国防军工（含商业航天）", "有色金属": "有色金属（含黄金股）", "计算机": "计算机（含软件服务）", "机械设备": "机械设备（含机器人）"}
SW1 = set(["农林牧渔","基础化工","钢铁","有色金属","电子","汽车","家用电器","食品饮料","纺织服饰","轻工制造","医药生物","公用事业","交通运输","房地产","商贸零售","社会服务","银行","非银金融","综合","建筑材料","建筑装饰","电力设备","机械设备","国防军工","计算机","传媒","通信","煤炭","石油石化","环保","美容护理"])   # 申万一级行业


def _get(path, q, hosts):
    last = None
    for h in hosts:
        try:
            return S.jget(f"https://{h}.eastmoney.com{path}?" + urllib.parse.urlencode(q), REF)
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


TQ = {"1.510300": "sh510300", "1.510310": "sh510310", "1.510330": "sh510330", "0.159919": "sz159919"}


def tencent_quote():
    """备用：腾讯行情。字段 [3] 现价、[32] 涨跌 %、[37] 成交额（万元）"""
    txt = S.http("https://qt.gtimg.cn/q=" + ",".join(list(TQ.values()) + ["sh000300"]), "https://gu.qq.com/", raw=True).decode("gbk", "replace")
    out = {}
    for ln in txt.split(";"):
        if '="' not in ln:
            continue
        k, v = ln.strip().split('="', 1)
        f = v.rstrip('"').split("~")
        if len(f) > 37:
            out[k[-6:]] = {"f2": float(f[3]), "f3": float(f[32]), "f6": float(f[37]) * 1e4}
    if not out:
        raise RuntimeError("腾讯行情没有数据")
    return out


def tencent_avg(sid, today):
    """备用：腾讯日K 成交量（手）× 收盘价 ≈ 成交额（亿元），近 20 个交易日平均"""
    sym = TQ[sid]
    j = S.jget(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,25,", "https://gu.qq.com/")
    d = (j.get("data") or {}).get(sym) or {}
    k = d.get("day") or d.get("qfqday") or []
    hist = [float(z[2]) * float(z[5]) * 100 / 1e8 for z in k if z[0] < today][-20:]
    return sum(hist) / len(hist) if hist else None


def sina_sec():
    """备用：新浪行业资金流（新浪自己的行业分类，和东方财富的不完全一样）"""
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_bk"
           "?page=1&num=100&sort=netamount&asc=0&fenlei=0")
    rows = json.loads(S.http(url, "https://finance.sina.com.cn/") or "[]") or []
    out = []
    for r in rows:
        try:
            c = float(r.get("avg_changeratio") or 0)
            out.append({"n": r["name"], "c": round(c * 100 if abs(c) < 1 else c, 2), "v": round(float(r["netamount"]) / 1e8, 2)})
        except Exception:  # noqa: BLE001
            continue
    if not out:
        raise RuntimeError("新浪行业资金流没有数据")
    return out


def _daykline(bk, close=False):
    """东方财富逐日历史：{日期: 主力净流入亿元}（收盘值）。自愈补缺用。
    close=True 时返回 {日期: (主力净流入亿元, 板块收盘价)}，补涨跌用（f62 为收盘价，
    滞后 1/5/10 个交易日的涨幅与东财 f3/f109/f160 逐项一致，2026-12-17 核实）。"""
    q = urllib.parse.urlencode({"secid": "90." + bk, "klt": "101", "fields1": "f1,f2,f3,f7",
                                "fields2": "f51,f52,f62" if close else "f51,f52",
                                "ut": "b2884a393a59ad64002292a3e90d46a5"})
    last = None
    for h in ("push2his", "82.push2his", "91.push2his", "63.push2his", "33.push2his", "push2delay"):
        try:
            j = json.loads(S.http(f"https://{h}.eastmoney.com/api/qt/stock/fflow/daykline/get?" + q,
                                  "https://data.eastmoney.com/", tries=1, timeout=15))
            kl = (j.get("data") or {}).get("klines") or []
            if kl:
                if close:
                    return {p[0]: (round(float(p[1]) / 1e8, 2), float(p[2]))
                            for p in (x.split(",") for x in kl) if len(p) > 2}
                return {x.split(",")[0]: round(float(x.split(",")[1]) / 1e8, 2) for x in kl}
            last = RuntimeError("逐日历史没有数据")
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(1)
    raise last


def _chg_from_close(series, date):
    """series={日期:(净额,收盘价)}，算 date 当日/5日/10日涨跌%（滞后1/5/10个交易日）。"""
    dates = sorted(series)
    if date not in series:
        return None
    i = dates.index(date)
    out = {}
    for k, lag in (("c", 1), ("c5", 5), ("c10", 10)):
        if i - lag >= 0 and series[dates[i - lag]][1]:
            out[k] = round((series[date][1] / series[dates[i - lag]][1] - 1) * 100, 2)
    return out or None


def _fill_chg(sec, sec_date=""):
    """给缺涨跌的行（概念细分回填时只填了净额，c/c5/c10 为 null）补涨跌。
    按净额与逐日历史对齐日期：sec_date 已知就用它，未知则找净额逐项相等的日期；
    对不齐就不填，宁缺毋错。返回 (补好的行数, 对齐到的日期集合)。"""
    codes = {PAR.get(n, n): bk for n, bk in SWC.items()}
    codes.update({n: bk for bk, n in XB.items()})
    filled, aligned = 0, set()
    for r in sec or []:
        if all(isinstance(r.get(k), (int, float)) for k in ("c", "c5", "c10")):
            continue
        bk = codes.get(r.get("n"))
        if not bk:
            continue
        try:
            series = _daykline(bk, close=True)
        except Exception as e:  # noqa: BLE001
            print("  补涨跌取不到：", r.get("n"), bk, e)
            continue
        date = sec_date if sec_date in series else None
        if date and isinstance(r.get("v"), (int, float)) and abs(series[date][0] - r["v"]) > 0.05:
            date = None          # 日期对不上净额（盘中值/旧快照），再按净额找
        if not date and isinstance(r.get("v"), (int, float)):
            cand = [d for d, (v, _c) in series.items() if abs(v - r["v"]) <= 0.01]
            date = cand[-1] if cand else None
        chg = _chg_from_close(series, date) if date else None
        if chg:
            for k, v in chg.items():
                if not isinstance(r.get(k), (int, float)):
                    r[k] = v
            filled += 1
            aligned.add(date)
        time.sleep(0.3)
    return filled, aligned


def _patch_live_chg():
    """晚间自愈：live.json 里缺涨跌的行用逐日历史补齐（尾盘快照没跑/回填缺数时兜底）。
    只补缺、不改已有金额；补到就写回并记 sec_date。"""
    try:
        d = json.load(open(OUT, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return
    sec = d.get("sec") or []
    if not any(not isinstance(r.get("c"), (int, float)) for r in sec):
        return
    filled, aligned = _fill_chg(sec, d.get("sec_date") or "")
    if filled:
        if len(aligned) == 1 and not d.get("sec_date"):
            d["sec_date"] = aligned.pop()
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        print("  live.json 补涨跌：", filled, "行，数据日期", d.get("sec_date"))


def _heal_hist(hist, today, include_today):
    """用逐日历史接口补齐/校正最近30个交易日的收盘值（漏一天、或存的是盘中值，都在这里修好）。
    只合并取到的行业，取不到的不动已有数据；返回补好的行业数。"""
    codes = {PAR.get(n, n): bk for n, bk in SWC.items()}
    codes.update({n: bk for bk, n in XB.items()})
    by_date = {d["date"]: d for d in hist}
    ok = 0
    for name, bk in codes.items():
        try:
            series = _daykline(bk)
        except Exception as e:  # noqa: BLE001
            print("  自愈补缺取不到：", name, bk, e)
            continue
        ok += 1
        for date, v in sorted(series.items())[-30:]:
            if date > today or (date == today and not include_today):
                continue
            d = by_date.setdefault(date, {"date": date, "time": "收盘", "sec": {}})
            d["sec"][name] = v
            if date < today or include_today:
                d["time"] = "收盘"
        time.sleep(0.3)
    return sorted(by_date.values(), key=lambda d: d["date"])[-30:], ok


def run_hist(sec=None, src="", sec_time=""):
    """自动更新 livehist：尾盘快照写入 + 缺失自愈补齐（见下）。update.py 晚间也调这个。"""
    # 行业资金逐日留档（2026-12-15 加，12-17 修自动更新）：尾盘/收盘后把当天存进 livehist.json，
    # 资金页做近5天条形对比，只留最近 30 天。触发：live.yml 尾盘多次触发；
    # update.yml 晚间更新（17:41/19:17/21:23，git add data/）也会调 run_hist() 落档——
    # live.yml 只 git add live.json、且本集成无 workflow 写权限改不了它，靠晚间这条保证自动更新。
    # 自愈：发现缺了上一个工作日、存的是旧盘中值、或收盘后今天还没落档，就用逐日历史接口补齐收盘值，
    # 不依赖人工回填（2026-12-15/16 没落档的根因是 live.yml 只 git add 了 live.json）。
    now = dt.datetime.utcnow() + dt.timedelta(hours=8)
    today = now.date().isoformat()
    hp = os.path.join(ROOT, "data", "livehist.json")
    try:
        hist = json.load(open(hp, encoding="utf-8")).get("days") or []
    except Exception:  # noqa: BLE001
        hist = []
    mins = now.hour * 60 + now.minute
    fresh_today = sec and "行业 东方财富" in src and sec_time[:10] == today
    if fresh_today and mins >= 14 * 60 + 30:
        hist = [d for d in hist if d.get("date") != today]
        hist.append({"date": today, "time": "收盘" if mins >= 15 * 60 else sec_time[11:],
                     "sec": {x["n"]: x["v"] for x in sec if isinstance(x.get("v"), (int, float))}})
        hist = sorted(hist, key=lambda d: d["date"])[-30:]
    prev_wd = now.date() - dt.timedelta(days=1)
    while prev_wd.weekday() >= 5:
        prev_wd -= dt.timedelta(days=1)
    dates = {d.get("date") for d in hist}
    need_heal = (not hist or prev_wd.isoformat() not in dates
                 or any(d.get("date", "") < today and d.get("time") != "收盘" for d in hist)
                 or (mins >= 15 * 60 and today not in dates)
                 or (hist and any(k not in (hist[-1].get("sec") or {}) for k in ("机器人", "CPO", "PCB", "MLCC", "物理AI", "人工智能", "算力租赁", "脑机接口", "CRO", "通信（含CPO）"))))   # 2026-12-17 概念细拆新增行，最新一天缺也要自愈补（物理AI/算力租赁历史不足30天，最早几天缺属正常）
    if need_heal:
        hist, ok = _heal_hist(hist, today, include_today=mins >= 15 * 60)
        print("  livehist 自愈补缺：取到", ok, "/", len(SWC) + len(XB), "个行业，现有", len(hist), "天，最新",
              hist[-1]["date"] if hist else None)
    if hist:
        with open(hp, "w", encoding="utf-8") as fh:
            json.dump({"days": hist}, fh, ensure_ascii=False)
    try:
        _patch_live_chg()   # livehist 只存净额不存涨跌（条形图不用）；涨跌缺口在 live.json 补
    except Exception as e:  # noqa: BLE001
        print("  live.json 补涨跌失败（不影响留档）：", e)
    return hist


def main():
    now = dt.datetime.utcnow() + dt.timedelta(hours=8)
    today = now.date().isoformat()
    bk = os.environ.get("BACKUP") == "1"     # 测试备用接口：跳过东方财富
    src = []
    try:
        if bk:
            raise RuntimeError("测试备用")
        q = _get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f2,f3,f6",
                 "secids": ",".join(e[0] for e in ETF) + ",1.000300", "ut": "fa5fd1943c7b386f172d6893dbfba10b"},
                 ("push2", "82.push2", "push2delay"))
        by = {r["f12"]: r for r in (q.get("data") or {}).get("diff") or []}
        if not by:
            raise RuntimeError("东方财富行情没有数据")
        src.append("行情 东方财富")
    except Exception as e:  # noqa: BLE001
        print("  东方财富行情取不到，改用腾讯：", e)
        by = tencent_quote()
        src.append("行情 腾讯")
    etfs = []
    for sid, nm in ETF:
        av = None
        try:
            if bk:
                raise RuntimeError("测试备用")
            a = S.em_amount(sid, (now - dt.timedelta(days=45)).strftime("%Y%m%d"))
            hist = [v for d, v in sorted(a.items()) if d < today][-20:]
            av = sum(hist) / len(hist) if hist else None
        except Exception as e:  # noqa: BLE001
            print("  东方财富日K 取不到，改用腾讯：", sid, e)
            try:
                av = tencent_avg(sid, today)
            except Exception as e2:  # noqa: BLE001
                print("  腾讯日K 也取不到：", sid, e2)
        r = by.get(sid[2:], {})
        etfs.append({"code": sid[2:], "name": nm, "am": round((r.get("f6") or 0) / 1e8, 2),
                     "av": round(av, 2) if av else None})
    hs = by.get("000300", {})
    sec, sec_time, broad, sec_date = [], None, [], ""
    try:
        if bk:
            raise RuntimeError("测试备用")
        # 从流入最多、流出最多两头轮流翻页（2026-11-30：只从一头翻，中间某页拿不到时流出那头整个缺）
        rows, seen, done, ok = [], set(), {1: False, 0: False}, 0
        # 先按 31 个申万一级的板块编号一次取完（2026-12-01：翻页常被限流，一页取不到就凑不齐一级行业）
        try:
            c = _get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f3,f62,f164,f174,f109,f160,f124", "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                     "secids": ",".join(["90." + v for v in list(SWC.values()) + list(XB)] + [x[0] for x in BIDX])}, ("push2", "82.push2", "push2delay"))
            dd = (c.get("data") or {}).get("diff") or []
            ts = [r["f124"] for r in dd if isinstance(r.get("f124"), (int, float))]
            if ts:   # f124=数据时间戳（UTC秒）：开盘前/休市取到的是上个交易日收盘，记真实数据日期，页面据此标注不冒充今日
                sec_date = (dt.datetime.utcfromtimestamp(max(ts)) + dt.timedelta(hours=8)).date().isoformat()
            rows = [r for r in dd if r.get("f14") in SW1 or r.get("f12") in XB]
            for sid, nm in BIDX:
                r = next((z for z in dd if z.get("f12") == sid[2:]), None)
                if r and isinstance(r.get("f62"), (int, float)):
                    broad.append({"n": nm, **_m(r)})
            seen = {r.get("f12") for r in rows}
            ok = 1 if rows else 0
        except Exception as e:  # noqa: BLE001
            print("  行业按编号取失败：", e)
        if len(rows) >= 25:
            done = {1: True, 0: True}
        for pn in range(1, 6 if not all(done.values()) else 1):
            for po in (1, 0):
                if done[po]:
                    continue
                x = None
                for t in range(3):
                    try:
                        c = _get("/api/qt/clist/get", {"pn": pn, "pz": 100, "po": po, "np": 1, "fltt": 2, "invt": 2, "fid": "f62",
                                 "fs": "m:90 t:2", "fields": "f12,f14,f3,f62", "ut": "b2884a393a59ad64002292a3e90d46a5"},
                                 ("push2", "82.push2", "push2delay"))
                        x = (c.get("data") or {}).get("diff") or []
                        break
                    except Exception as e:  # noqa: BLE001
                        print("  行业", "流入" if po else "流出", "第", pn, "页失败：", e)
                        time.sleep(3 + 4 * t)     # 东方财富对服务器限流，等久一点再试
                time.sleep(0.5)
                if x is None:
                    done[po] = True
                    continue
                ok += 1
                for r in x:
                    k = r.get("f12") or r.get("f14")
                    if k not in seen:
                        seen.add(k); rows.append(r)
                if len(x) < 100:
                    done[po] = True
            if all(done.values()) or len({r.get("f14") for r in rows} & set(SW1)) >= len(SW1):
                break
        if not ok:
            raise RuntimeError("东方财富行业资金取不到")
        one = [r for r in rows if r.get("f14") in SW1 or r.get("f12") in XB]      # 只留申万一级 31 个行业（一二三级混在一起会重叠）
        nb = lambda x: round(x / 1e8, 2) if isinstance(x, (int, float)) else None
        nm = lambda x: x if isinstance(x, (int, float)) else None
        sec = [{"n": XB.get(r.get("f12")) or PAR.get(r["f14"]) or r["f14"], "c": nm(r.get("f3")), "v": round(r["f62"] / 1e8, 2), "v5": nb(r.get("f164")), "v10": nb(r.get("f174")),
                "c5": nm(r.get("f109")), "c10": nm(r.get("f160"))}
               for r in (one if len(one) >= 20 else rows) if isinstance(r.get("f62"), (int, float))]
        if not sec:
            raise RuntimeError("东方财富行业资金没有数据")
        src.append("行业 东方财富")
        filled, _al = _fill_chg(sec, sec_date)   # 概念行涨跌偶尔取不到（null），用逐日收盘价同源补齐
        if filled:
            print("  行业涨跌补齐：", filled, "行")
    except Exception as e:  # noqa: BLE001
        print("  东方财富行业资金取不到：", e)
        # 先用今天上一次取到的申万一级（新浪的行业分法不一样，看着对不上，只在今天一次都没取到时才用）
        try:
            old = json.load(open(OUT, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            old = {}
        if old.get("sec") and "行业 东方财富" in (old.get("src") or "") and (old.get("time") or "")[:10] == today:
            sec = old["sec"]
            src.append("行业 东方财富（" + (old.get("sec_time") or old["time"])[11:] + " 的）")
            sec_time = old.get("sec_time") or old["time"]
            sec_date = old.get("sec_date") or ""
            _fill_chg(sec, sec_date)
        else:
            try:
                sec = sina_sec()
                sec_date = today
                src.append("行业 新浪")
            except Exception as e2:  # noqa: BLE001
                print("  新浪行业资金也取不到：", e2)
    # time/sec_time 均为北京时间（utcnow+8）；sec_date 是行业数据本身的日期（休市时为上个交易日）
    out = {"time": now.strftime("%Y-%m-%d %H:%M"), "sec_time": sec_time or now.strftime("%Y-%m-%d %H:%M"), "sec_date": sec_date or today, "src": "、".join(src), "hs300": {"p": hs.get("f2"), "c": hs.get("f3")}, "etfs": etfs, "sec": sec, "broad": broad}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    run_hist(sec, out["src"], out["sec_time"])
    print("今天盘中快照：", out["time"], out["src"], "ETF", [(e["code"], e["am"], e["av"]) for e in etfs], "行业", len(sec))


if __name__ == "__main__":
    main()
