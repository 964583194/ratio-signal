"""资金页"今天盘中"的服务器快照（实验，2026-11-30）：手机浏览器直接取东方财富取不到时，页面改读这份。

data/live.json：4 只沪深300 ETF 今天已成交（亿元）、近 20 天日均、沪深300 涨跌；行业主力资金（东方财富大单估算，亿元）。
只作参考，不改任何买卖。由 .github/workflows/live.yml 在尾盘跑（cron-job.org 触发，GitHub 自带定时兜底）。
"""
import datetime as dt
import math
import time
import json
import os
import urllib.parse

import freshness as F
import sources as S
import wide_etf as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "live.json")
ETF = [("1.510300", "华泰柏瑞"), ("1.510310", "易方达"), ("1.510330", "华夏"), ("0.159919", "嘉实")]
REF = "https://quote.eastmoney.com/"
MIRROR = "https://market.ft.tech/gateway/api/v1/market/data/eastmoney-sector-flow"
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
            return json.loads(S.http(f"https://{h}.eastmoney.com{path}?" + urllib.parse.urlencode(q),
                                     REF, tries=1, timeout=6))
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


TQ = {("0." if c.startswith("1") else "1.")+c: ("sz" if c.startswith("1") else "sh")+c for c in W.CODES}


def tencent_quote():
    """备用：腾讯行情。字段 [3] 现价、[32] 涨跌 %、[37] 成交额（万元）"""
    txt = S.http("https://qt.gtimg.cn/q=" + ",".join(list(TQ.values()) + ["sh000300"]), "https://gu.qq.com/", raw=True, tries=1, timeout=9).decode("gbk", "replace")
    out = {}
    for ln in txt.split(";"):
        if '="' not in ln:
            continue
        k, v = ln.strip().split('="', 1)
        f = v.rstrip('"').split("~")
        if len(f) > 37 and f[2] == k[-6:]:
            try:
                stamp = dt.datetime.strptime(f[30], "%Y%m%d%H%M%S")
                out[k[-6:]] = {"f2": float(f[3]), "f3": float(f[32]), "f6": float(f[37]) * 1e4,
                               "time": stamp.strftime("%Y-%m-%d %H:%M"), "wide": W.tq(f)}
            except (TypeError, ValueError):
                continue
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


def _daykline(bk, close=False, needed=(), deadline=None):
    """东方财富逐日历史：{日期: 主力净流入亿元}（收盘值）。自愈补缺用。
    close=True 时返回 {日期: (主力净流入亿元, 板块收盘价)}，补涨跌用（f62 为收盘价，
    滞后 1/5/10 个交易日的涨幅与东财 f3/f109/f160 逐项一致，2026-12-17 核实）。"""
    q = urllib.parse.urlencode({"secid": "90." + bk, "klt": "101", "lmt": "120", "fields1": "f1,f2,f3,f7",
                                "fields2": "f51,f52,f62" if close else "f51,f52",
                                "ut": "b2884a393a59ad64002292a3e90d46a5"})
    last, best = None, {}
    for h in ("push2his", "82.push2his", "91.push2his", "63.push2his", "33.push2his", "push2delay"):
        timeout = min(8, deadline - time.monotonic()) if deadline else 15
        if timeout < 1:
            break
        try:
            j = json.loads(S.http(f"https://{h}.eastmoney.com/api/qt/stock/fflow/daykline/get?" + q,
                                  "https://data.eastmoney.com/", tries=1, timeout=timeout))
            kl = (j.get("data") or {}).get("klines") or []
            if kl and (j.get("data") or {}).get("code") == bk:
                if close:
                    return {p[0]: (round(float(p[1]) / 1e8, 2), float(p[2]))
                            for p in (x.split(",") for x in kl) if len(p) > 2}
                for raw in kl:
                    day, amount, *_ = raw.split(",")
                    value = round(float(amount) / 1e8, 2)
                    if valid_value(value):
                        best.setdefault(day, value)
                if best and (not needed or all(d in best for d in needed)):
                    return best
            last = RuntimeError("逐日历史没有数据")
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(0.3)
    if best:
        return best
    raise last or RuntimeError("东财收盘历史未取到")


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
    deadline = time.monotonic() + 24
    for r in sec or []:
        if time.monotonic() > deadline:
            break
        if all(isinstance(r.get(k), (int, float)) for k in ("c", "c5", "c10")):
            continue
        bk = codes.get(r.get("n"))
        if not bk:
            continue
        try:
            series = _daykline(bk, close=True, deadline=min(deadline, time.monotonic() + 6))
        except Exception as e:  # noqa: BLE001
            print("  补涨跌取不到：", r.get("n"), bk, e)
            continue
        date = sec_date if sec_date in series else None
        if date and isinstance(r.get("v"), (int, float)) and abs(series[date][0] - r["v"]) > 0.05:
            continue  # 已知日期绝不依据相似净额改用另一天的涨跌
        if not sec_date and isinstance(r.get("v"), (int, float)):
            cand = [d for d, (v, _c) in series.items() if abs(v - r["v"]) <= 0.01]
            date = cand[0] if len(cand) == 1 else None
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
    if not sec or all(valid_value(r.get("c")) for r in sec) or "新浪" in d.get("src",""):
        return
    offset = (F.beijing_now().minute * 7) % len(sec)
    filled, aligned = _fill_chg(sec[offset:]+sec[:offset], d.get("sec_date") or "")
    if filled:
        if len(aligned) == 1 and not d.get("sec_date"):
            d["sec_date"] = aligned.pop()
        _write_snapshot(d)
        print("  live.json 补涨跌：", filled, "行，数据日期", d.get("sec_date"))


def _history_codes():
    return {**{PAR.get(n, n): bk for n, bk in SWC.items()},
            **{n: bk for bk, n in XB.items()}}


def valid_value(v):
    return type(v) in (int, float) and math.isfinite(v)


def closing_dates(hist, today, include_today=True, confirmed=()):
    """用实际指数交易日补出整天缺档，不能因断档往前多取一天；休市不计缺失。"""
    dates = set(confirmed) | {row["date"] for row in hist}
    return sorted(d for d in dates if d < today or d == today and include_today)


def _hs_dates():
    # etf300 只含已经披露份额的日期，不能用它判断行业收盘是否缺档。
    # 只并入实际发布的收盘日。原始行情优先，计算产物延迟或某一路损坏时可互补。
    dates = set(F.market_dates(os.path.join(ROOT, "data")))
    for name in ("hs300.json", "etf300.json"):
        data = _read_data(name, {})
        dates.update(row[0] for row in data.get("series", [])[-31:] if row and row[0])
        latest = (data.get("latest") or {}).get("date")
        if latest:
            dates.add(latest)
    return sorted(d for d in dates if F.valid_day("hs300",d))[-31:]


def _coverage(row):
    sec = (row.get("sec") or {}) if row and row.get("time") == "收盘" else {}
    return sum(valid_value(sec.get(n)) for n in _history_codes())


def _read_data(name, fallback):
    try:
        with open(os.path.join(ROOT, "data", name), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return fallback


def _valid_quote(row, now):
    if not isinstance(row, dict) or row.get("code") not in W.CODES:
        return False
    try:
        t = dt.datetime.strptime(row["time"], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError, KeyError):
        return False
    return (t <= now.replace(tzinfo=None) and valid_value(row.get("amount"))
            and row["amount"] >= 0)


def _closed(row, day):
    return row["time"][:10] == day and row["time"][11:] >= "15:00"


def health_checks(now):
    """单独检查日级覆盖；不等传统 12 天过期线才报。"""
    hist = _read_data("livehist.json", {}).get("days") or []
    trade = _hs_dates()
    window = closing_dates(hist, now.date().isoformat(), now.hour >= 15, trade)[-5:]
    by_date = {r["date"]: r for r in hist}
    total = len(_history_codes())
    gaps = [(d, _coverage(by_date.get(d))) for d in window]
    gaps = [(d, count) for d, count in gaps if count != total]
    warn = ("盘中行业主力历史缺数：" + "、".join(f"{d[5:]} {n}/{total}" for d, n in gaps)
            if gaps else "盘中行业主力历史不足 5 个交易日" if len(window) < 5 else "")
    sec = _read_data("secflow.json", {})
    etf_day = sec.get("date")
    # 最新交易日可由真实指数收盘/红利快照确认；日频ETF份额常于下一交易日披露。
    now_day = now.date().isoformat()
    quick_day = (_read_data("dividend_live.json", {}).get("latest") or {}).get("date")
    hs_day = (_read_data("hs300.json", {}).get("latest") or {}).get("date")
    confirmed = sorted(set(window) | {d for d in (quick_day, hs_day) if d and (d < now_day or d == now_day and now.hour >= 15)})
    target = confirmed[-1] if confirmed else None
    previous = confirmed[-2] if len(confirmed) >= 2 else None
    def funding_status(day, label):
        if not day:
            return f"{label}无数据", ""
        if target and day < target:
            msg = f"{label}截至 {day}，待披露／补齐 {target}"
            # 正常次日发布与超一交易日的真正延迟分开。不会伪造当日数据。
            return ("", msg) if previous and day >= previous else (msg, "")
        return "", ""
    etf_warn, etf_pending = funding_status(etf_day, "ETF资金")
    # 2026-12-23：不能只查更新日期。最新日不完整分组过多（深市份额整批未到）必须告警，
    # 否则 date 已推进、health 却报 ok，榜单把缺失按 0 算。旧数据无 integrity 时从 complete 现算。
    integ = sec.get("integrity") or {}
    if not integ:
        groups = [g for g in (sec.get("series") or {}).get("g", {}).values() if g.get("complete")]
        dates = (sec.get("series") or {}).get("dates") or []
        if groups and dates:
            inc = sum(1 for g in groups if not g["complete"][-1])
            integ = {"raw_date": dates[-1], "total": len(groups), "incomplete": inc, "szse_last": ""}
    inc, tot = integ.get("incomplete") or 0, integ.get("total") or 0
    if tot and inc > max(10, tot * 0.15):
        etf_warn = (f"{integ.get('raw_date')} ETF资金不完整：{inc}/{tot}分组缺份额"
                    f"（深市最新 {integ.get('szse_last') or '未知'}），榜单截至 {etf_day}，缺数未按0计入")
    obs = _read_data("flow_observe.json", {})
    obs_day = obs.get("date")
    obs_warn, obs_pending = funding_status(obs_day, "板块资金观察")
    if tot and inc and not etf_warn:
        etf_pending = "；".join(filter(None,(etf_pending, f"已披露日 {inc}/{tot} 分组缺数（不参与合计）")))
    oc, ot = obs.get("coverage",0), obs.get("total",0)
    if ot and oc < ot:
        detail = f"观察日 {oc}/{ot} 板块完整"
        if oc / ot < .85:
            obs_warn = "；".join(filter(None,(obs_warn, detail)))
        else:
            obs_pending = "；".join(filter(None,(obs_pending, detail)))
    live = _read_data("live.json", {})
    quotes = [r for r in live.get("wide_etfs", []) if _valid_quote(r, now)]
    quote_days = [r["time"][:10] for r in quotes]
    quote_day = max(quote_days, default="")
    # 仅有一只更新不算全组正常。按真实行情时间，不按运行时间。
    quote_target = target
    # 红利快速图当日行情已确认、且已过尾盘兜底时间时，盘中快照不能留在昨天。
    if now.hour >= 15 and F.is_session(now.date()) and quick_day == now.date().isoformat():
        quote_target = quick_day
    fresh_codes = {r["code"] for r in quotes if _closed(r, quote_target)}
    if quote_target and quote_day < quote_target:
        live_warn = f"宽基ETF服务器行情截至 {quote_day or '无数据'}，未更新到 {quote_target}"
    elif quote_target and len(fresh_codes & set(W.CODES)) < len(W.CODES):
        live_warn = f"宽基ETF服务器快照 {quote_target} 只有 {len(fresh_codes & set(W.CODES))}/{len(W.CODES)} 只确认收盘"
    else:
        live_warn = ""
    live_pending = ""
    # 尾盘异步快照还在补时显示待更新；22:30后仍不齐才告警，历史缺失立即告警。
    if live_warn and quote_day and previous and quote_day >= previous and (now.hour, now.minute) < (22, 30) and target == now_day:
        live_pending, live_warn = live_warn, ""
    hist_pending = ""
    if warn and gaps and all(d == now_day for d, _ in gaps) and (now.hour, now.minute) < (22,30):
        hist_pending, warn = warn, ""
    radar = _read_data("flow_radar.json", {})
    radar_days = radar.get("dates") or []
    radar_day = radar_days[-1] if radar_days else None
    groups, themes = radar.get("groups") or {}, radar.get("themes") or {}
    risk, waiting = funding_status(radar_day, "板块机会雷达")
    volume_gaps = [k for k, g in {**groups, **themes}.items() if g.get("volumeDays", 0) < 25]
    if not groups or radar_days != (sec.get("series") or {}).get("dates") or radar_day != etf_day:
        risk = "板块机会雷达缺失或交易日未与资金榜对齐，等待重建"
    elif radar.get("total") and len(groups) < .85 * radar["total"]:
        risk = f"板块机会雷达覆盖不足 {len(groups)}/{radar['total']}"
    else:
        comments = []
        if radar.get("excluded") or radar.get("themeMissing"):
            comments.append("雷达待补：" + "、".join([*radar.get("excluded", {}), *radar.get("themeMissing", [])]))
        if volume_gaps:
            comments.append("量能不足25日：" + "、".join(volume_gaps))
        waiting = "；".join(filter(None, [waiting, *comments]))
    return {
        "flow_radar": {"name": "板块机会雷达", "source": "交易所份额、净值及成交额",
                       "last": radar_day, "days": len(radar_days), "industry": len(groups), "themes": len(themes),
                       "warning": risk, "pending": waiting, "volume_gaps": volume_gaps},
        "flow_observe": {"name": "板块资金观察", "source": "交易所份额与净值", "mode": "收盘更新",
                         "last": obs_day, "days": obs.get("coverage", 0), "warning": obs_warn, "pending": obs_pending},
        "wide_snapshot": {"name": "宽基ETF服务器快照", "source": "东方财富／腾讯", "mode": "盘中与收盘",
                          "last": quote_day or None, "days": len(quote_days), "warning": live_warn, "pending": live_pending},
        "livehist": {"name": "盘中行业主力历史", "source": "东方财富（含 FTShare 同源备份）", "mode": "收盘留档",
                     "last": max(by_date, default=None), "days": len(hist), "warning": warn, "pending": hist_pending},
        "secflow": {"name": "行业 ETF 资金", "source": "沪深交易所 ETF 份额与基金净值", "mode": "收盘更新",
                    "last": etf_day, "days": len(window), "warning": etf_warn, "pending": etf_pending,
                    "incomplete": inc, "groups": tot, "raw_date": integ.get("raw_date")},
    }


def _heal_hist(hist, today, include_today, target_dates):
    """同源只补目标日期；盘中值不能借一条收盘数据整体变成收盘。"""
    by_date = {d["date"]: d for d in hist}
    codes = _history_codes()
    ok = 0
    deadline = time.monotonic() + 42
    # 错开尝试顺序，避免源持续不稳时每次只查到前几组。
    order = list(codes.items())
    shift = (dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).minute * 7) % len(order)
    for name, bk in [*order[shift:], *order[:shift]]:
        needed = [day for day in target_dates
                  if day not in by_date or by_date[day].get("time") != "收盘"
                  or not valid_value((by_date[day].get("sec") or {}).get(name))]
        if not needed:
            continue
        if time.monotonic() >= deadline:
            print("  自愈补缺达到时间上限，余下留给下一轮")
            break
        try:
            series = _daykline(bk, needed=needed, deadline=min(deadline, time.monotonic() + 10))
        except Exception as e:  # noqa: BLE001
            print("  自愈补缺取不到：", name, bk, e)
            continue
        ok += 1
        for date in target_dates:
            if date > today or date == today and not include_today or not valid_value(series.get(date)):
                continue
            row = by_date.get(date)
            if row is None or row.get("time") != "收盘":
                row = by_date[date] = {"date": date, "time": "收盘", "sec": {}}
            old = row["sec"].get(name)
            if not valid_value(old):
                row["sec"][name] = series[date]
        time.sleep(0.3)
    return sorted(by_date.values(), key=lambda d: d["date"])[-30:], ok


def _mirror_page(day, kind, page, timeout):
    q = urllib.parse.urlencode({"trade_date": day.replace("-", ""), "board_type": kind,
                                "page": page, "page_size": 500})
    payload = json.loads(S.http(f"{MIRROR}?{q}", tries=1, timeout=timeout))
    body = payload.get("data") or {}
    if payload.get("code") != 200 or body.get("pageNum") != page:
        raise ValueError("同源备份返回页码或状态异常")
    return body


def _mirror_day(day, deadline):
    """FTShare 的东方财富日净流入镜像，金额单位亿元。只按原板块代码取值。"""
    found, expected = {}, _history_codes()
    primary = set(SWC.values())
    allowed = set(expected.values())
    for kind in ("industry", "concept"):
        page = 1
        while page <= 3:
            timeout = min(7, deadline - time.monotonic())
            if timeout < 1:
                raise TimeoutError("同源备份超过时间上限")
            body = _mirror_page(day, kind, page, timeout)
            pages = body.get("pages")
            if type(pages) is not int or not page <= pages <= 3:
                raise ValueError("同源备份分页不完整")
            for record in body.get("records") or []:
                if record.get("trade_date") != day.replace("-", "") or record.get("board_type") != kind:
                    raise ValueError("同源备份日期或类别不匹配")
                code = record.get("board_code")
                if code not in allowed:
                    continue
                level = record.get("board_level")
                if ((code in primary and (kind, level) != ("industry", 1))
                        or (code not in primary and (kind, level) not in (("industry", 2), ("concept", 0)))):
                    raise ValueError("同源备份板块层级不匹配")
                value = float(record["main_net"])
                if not valid_value(value) or code in found:
                    raise ValueError("同源备份净额无效或板块重复")
                found[code] = value
            if page == pages:
                break
            page += 1
    return {name: found[code] for name, code in expected.items() if code in found}


def _heal_mirror(hist, days, deadline=None):
    """主源优先；只补确认交易日的缺项，已有收盘值逐条对账且不覆盖。"""
    by_date = {r["date"]: r for r in hist}
    filled = 0
    deadline = time.monotonic() + 38 if deadline is None else deadline
    for day in sorted(set(days), reverse=True):
        previous = by_date.get(day)
        if _coverage(previous) == len(_history_codes()) or deadline - time.monotonic() < 1:
            continue
        old = dict(previous.get("sec") or {}) if previous and previous.get("time") == "收盘" else {}
        try:
            values = _mirror_day(day, deadline)
            if any(abs(v - values[k]) > 0.011 for k, v in old.items()
                   if valid_value(v) and k in values):
                raise ValueError("同源备份与已有东财收盘值不一致")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print("  同源备份不采用：", day, exc)
            continue
        added = {k: round(v, 2) for k, v in values.items() if not valid_value(old.get(k))}
        if added:
            by_date[day] = {"date": day, "time": "收盘", "sec": {**old, **added},
                            "eastmoney_mirror": sorted(set((previous or {}).get("eastmoney_mirror", [])) | added.keys())}
            filled += len(added)
    return sorted(by_date.values(), key=lambda r: r["date"])[-30:], filled


def _write_snapshot(out):
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, allow_nan=False)
    os.replace(tmp, OUT)


def _recover_snapshot(hist, now, confirmed):
    """收盘任务也能补快照。只接收同日真实收盘，不能把昨日板块贴上今日行情的日期。"""
    days = closing_dates([], now.date().isoformat(), now.hour >= 15, confirmed)
    if not days:
        return
    day, stamp = days[-1], now.strftime("%Y-%m-%d %H:%M")
    old = _read_data("live.json", {})
    # 不让昨收覆盖尚未落盘的新交易日盘中快照。
    if (old.get("sec_date") or "") > day:
        return
    out = dict(old)
    quotes = [r for r in old.get("wide_etfs", []) if _valid_quote(r, now)]
    if len({r["code"] for r in quotes if _closed(r, day)}) < len(W.CODES):
        try:
            raw = tencent_quote()
            new = [r["wide"] for r in raw.values() if _valid_quote(r.get("wide"), now)
                   and _closed(r["wide"], day)]
            if new:
                out["wide_etfs"] = W.merge(new, quotes)
                out["wide_checked"] = stamp
        except (OSError, ValueError, TypeError, KeyError) as e:
            print("  宽基收盘待补：", e)
    row = next((r for r in hist if r["date"] == day and r.get("time") == "收盘"), None)
    is_current = (old.get("sec_date") == day and old.get("sec_time", "") >= day + " 15:00"
                  and "行业 东方财富" in old.get("src", "") and "新浪" not in old.get("src", ""))
    current = {r["n"]:r for r in old.get("sec", []) if r.get("n")} if is_current else {}
    if _coverage(row) == len(_history_codes()) and any(
            not valid_value(current.get(n, {}).get("v")) or abs(current[n]["v"]-row["sec"][n]) > .011
            for n in _history_codes()):
        sec = []
        for n in _history_codes():
            v = row["sec"][n]
            prev = current.get(n, {})
            # 留下同日同净额的涨跌、5日、10日；不把旧数据拼入新快照。
            if not valid_value(prev.get("v")) or abs(prev["v"]-v) > .011:
                prev = {}
            sec.append({**prev, "n":n, "v":v})
        source = "行业 东方财富收盘" + ("（含FTShare同源备份）" if row.get("eastmoney_mirror") else "")
        out.update(time=stamp, sec_date=day, sec_time=day+" 15:00", src=source, sec=sec)
        if not is_current:
            out.update(broad=[], hs300={}, etfs=[])
    if out.get("sec_date") == day and "行业 东方财富" in out.get("src", "") and _coverage(row) == len(_history_codes()):
        # 镜像只有单日净额。按实际交易日逐项核对，缺任一天都不做滚动合计。
        by_date = {r["date"]:r["sec"] for r in hist if r.get("time") == "收盘"}
        merged = []
        for item in out.get("sec", []):
            item = dict(item)
            for w in (5, 10):
                key = "v" + str(w)
                values = [by_date.get(d, {}).get(item["n"]) for d in days[-w:]]
                if not valid_value(item.get(key)) and len(values) == w and all(map(valid_value,values)):
                    item[key] = round(sum(values), 2)
                    item["daily_sum"] = True
            merged.append(item)
        out["sec"] = merged
    if out != old:
        _write_snapshot(out)


def run_hist(sec=None, src="", sec_time="", sec_date=""):
    """只存可信同日收盘值；按真实交易日对近五日的全部 48 项补缺。"""
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    today, hp = now.date().isoformat(), os.path.join(ROOT, "data", "livehist.json")
    hist = _read_data("livehist.json", {}).get("days") or []
    known = _history_codes()
    rows = {r["n"]: r["v"] for r in (sec or []) if r.get("n") in known and valid_value(r.get("v"))}
    # fallback 的抓取时间不能冒充数据本身的收盘时间。快照取不到精确源时间，就交给收盘日线接口。
    if (rows and src.endswith("行业 东方财富") and sec_date == today
            and sec_time[:10] == today and sec_time[11:] >= "15:00"):
        saved = next((r for r in hist if r["date"] == today), None)
        if saved and saved.get("time") == "收盘":
            # 补回真实逐行收盘后替代同源镜像，不覆盖更早已确认的主源。
            mirror_codes = set(saved.get("eastmoney_mirror", []))
            rows = {**rows, **{k: v for k, v in saved["sec"].items()
                               if valid_value(v) and (k not in mirror_codes or k not in rows)}}
            saved["eastmoney_mirror"] = sorted(mirror_codes - {r.get("n") for r in sec if valid_value(r.get("v"))})
        hist = [d for d in hist if d["date"] != today]
        row = {"date": today, "time": "收盘", "sec": rows}
        mirror = (saved or {}).get("eastmoney_mirror")
        if mirror:
            row["eastmoney_mirror"] = mirror
        hist.append(row)
    after_close = now.hour >= 15
    confirmed = _hs_dates()
    # 指数尚未落盘的工作日晚间也允许查询当天，但没有东财实际收盘值则不造交易日。
    targets = closing_dates(hist, today, after_close, confirmed)[-5:]
    if after_close and F.is_session(now.date()) and today not in targets:
        targets = ([*targets, today])[-6:]
    by_date = {r["date"]: r for r in hist}
    if any(_coverage(by_date.get(d)) != len(known) for d in targets):
        hist, ok = _heal_hist(hist, today, after_close, targets)
        print("  livehist 补缺：返回历史的板块", ok, "个；最近覆盖",
              [(r["date"], _coverage(r)) for r in hist[-5:]])
    mirror_days = [d for d in targets if d in confirmed and (d < today or now.hour >= 17)]
    hist, mirror_added = _heal_mirror(hist, mirror_days)
    if mirror_added:
        print("  东财同源备份补齐：", mirror_added, "个板块日")
    if hist:
        tmp = hp + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"days": sorted(hist, key=lambda r: r["date"])[-30:]}, fh, ensure_ascii=False)
        os.replace(tmp, hp)
    try:
        if sec is None or after_close:
            _recover_snapshot(hist, now, confirmed)
        if sec is None:
            _patch_live_chg()
    except Exception as e:  # noqa: BLE001
        print("  live.json 收盘补数失败（不影响留档）：", e)
    return hist


def main():
    now = dt.datetime.utcnow() + dt.timedelta(hours=8)
    today = now.date().isoformat()
    bk = os.environ.get("BACKUP") == "1"     # 测试备用接口：跳过东方财富
    src = []
    try:
        if bk:
            raise RuntimeError("测试备用")
        q = _get("/api/qt/ulist.np/get", {"fltt": 2, "invt": 2, "fields": "f12,f14,f2,f3,f5,f6,f10,f34,f35,f124",
                 "secids": ",".join(TQ) + ",1.000300", "ut": "fa5fd1943c7b386f172d6893dbfba10b"},
                 ("push2", "82.push2", "push2delay"))
        by = {r["f12"]: r for r in (q.get("data") or {}).get("diff") or []}
        if not by:
            raise RuntimeError("东方财富行情没有数据")
        src.append("行情 东方财富")
    except Exception as e:  # noqa: BLE001
        print("  东方财富行情取不到，改用腾讯：", e)
        try:
            by = tencent_quote()
            src.append("行情 腾讯")
        except Exception as exc:
            print("  行情主备均未取到，保留旧快照：",exc)
            by = {}
            src.append("行情未更新")
    wide = W.em(by) if "行情 东方财富" in src else [r.get("wide") for r in by.values() if r.get("wide")]
    # Only one fallback batch; a missing quote never becomes a zero amount.
    if "行情 东方财富" in src and (len(wide)<len(W.CODES) or any(
            r["buy"] is None or (now.hour >= 15 and not _closed(r, today)) for r in wide)):
        try:
            alt=tencent_quote()
            wide=W.merge(wide,[r.get("wide") for r in alt.values() if r.get("wide")])
        except Exception as e:
            print("  宽基ETF备用行情未取到：",e)
    try:
        old=json.load(open(OUT,encoding="utf-8")).get("wide_etfs",[])
        wide=W.merge(wide,old)
    except (OSError,ValueError,KeyError):
        pass
    wide=[r for r in wide if r["time"]<=now.strftime("%Y-%m-%d %H:%M")]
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
        etfs.append({"code": sid[2:], "name": nm, "am": round(r["f6"] / 1e8, 2) if isinstance(r.get("f6"),(int,float)) else None,
                     "av": round(av, 2) if av else None})
    hs = by.get("000300", {})
    sec, sec_time, broad, sec_date, src_close_day = [], None, [], "", ""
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
            if ts:
                src_close_day = (dt.datetime.utcfromtimestamp(max(ts)) + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
            dd = [r for r in dd if valid_value(r.get("f124")) and
                  (dt.datetime.utcfromtimestamp(r["f124"]) + dt.timedelta(hours=8)).date().isoformat() == sec_date]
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
        if old.get("sec") and "行业 东方财富" in (old.get("src") or "") and old.get("sec_date") == today:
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
                if old.get("sec") and old.get("sec_date"):
                    sec, sec_date = old["sec"], old["sec_date"]
                    sec_time = old.get("sec_time") or old.get("time")
                    src.append("行业旧快照（" + sec_date + "）")
    # time/sec_time 均为北京时间（utcnow+8）；sec_date 是行业数据本身的日期（休市时为上个交易日）
    out = {"time": now.strftime("%Y-%m-%d %H:%M"), "sec_time": sec_time or now.strftime("%Y-%m-%d %H:%M"), "sec_date": sec_date or today, "src": "、".join(src), "hs300": {"p": hs.get("f2"), "c": hs.get("f3")}, "etfs": etfs, "wide_etfs": wide, "sec": sec, "broad": broad}
    # 晚到的定时任务不能用盘中值、空表或跨日数据覆盖完整收盘。
    old = _read_data("live.json", {})
    if (old.get("sec_date") and (old["sec_date"] > out["sec_date"] or
            (old["sec_date"] == out["sec_date"] and "行业 东方财富" in old.get("src","")
             and (old.get("sec_time") or "") >= today+" 15:00"
             and (not src_close_day or src_close_day < today+" 15:00" or len(sec)<len(old.get("sec",[])))))):
        out = {**old, "wide_etfs":wide}
    _write_snapshot(out)
    # 只让逐行有东财收盘时间戳、且同日的净额进入留档；翻页/备用没有时间戳不写成收盘。
    snap_rows = {r.get("f12") for r in rows if valid_value(r.get("f124")) and
                 (dt.datetime.utcfromtimestamp(r["f124"]) + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") >= today + " 15:00"
                 and (dt.datetime.utcfromtimestamp(r["f124"]) + dt.timedelta(hours=8)).date().isoformat() == today} if src_close_day and src[-1] == "行业 东方财富" else set()
    run_hist([r for r in sec if _history_codes().get(r["n"]) in snap_rows],
             out["src"], src_close_day, out["sec_date"])
    print("今天盘中快照：", out["time"], out["src"], "ETF", [(e["code"], e["am"], e["av"]) for e in etfs], "行业", len(sec))


if __name__ == "__main__":
    main()
