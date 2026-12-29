"""
信号提醒与周报：在仓库里新建 Issue 并 @ 仓库主人，GitHub 会把它发到主人的通知邮箱。

每次运行最多发一封，内容合并整理：
- 信号变化：和上次保存的状态（data/state.json）比较，分“要操作的”（定投板块）和“提醒”（市场温度、见顶灯、
  托底资金、黄金资金、我的基金、海外小仓位）两组。
- 到期复盘（data/reminders.json）：日期到了就并进同一封。
- 周报：周四收盘后的第一次更新就发（周四 17 点后或周五全天，每周一次，记在 data/report.json），REPORT=1 可以强制发；
  按周四收盘的信号，提醒周五 15:00 前下单（场外基金按周五净值）；
  开头是下单提示、一句话总结和“每 1000 元本周下单清单”，当次变化和到期复盘也并进周报，不再另发。
- 平时的提醒分组：今天就做（卖出、红利打分）/ 周五再定（其他定投板块，周中变化不用动，以周报为准）/ 提醒 / 数据源；不再附全部状态表。
- 第一次运行（还没有 state.json）发一封“提醒已开启”。
同时写 data/plan.json（每周下单清单，每 1000 元），给总览页按自己的预算换算。
只在 GitHub Actions 里真正发送；本地运行只打印。
"""
import datetime as dt
import json
import os
import re
import urllib.request
import freshness as F

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATE = os.path.join(DATA, "state.json")
REPO = os.environ.get("GITHUB_REPOSITORY", "964583194/ratio-signal")
OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", REPO.split("/")[0])
TOKEN = os.environ.get("GITHUB_TOKEN") if os.environ.get("GITHUB_ACTIONS") == "true" else None
PAGE = f"https://{OWNER}.github.io/{REPO.split('/')[1]}/"
TODAY = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()


def load(name):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def pc(x, d=1):
    return f"{x * 100:.{d}f}%"


# ---------------------------------------------------------------- 各页签的当前状态
def rotation(d, g, tab):
    """返回 (状态key, 一句话现状, 本周操作, 页签)。状态里带上阈值生效日，半年调整时也会提醒。"""
    L, P, PL = d["latest"], d["params"], d["plan"]
    T, r = P["th"], L["ratio"]
    gap = []
    if r >= T["mid"]:
        gap.append(f"距每周买入线 {T['mid']} 还需跌 {pc(1 - T['mid'] / r)}")
    if r < T["s1"]:
        gap.append(f"距卖出线 {T['s1']} 还需涨 {pc(T['s1'] / r - 1)}")
    txt = "；".join(PL["actions"])
    how = ""
    if "转入" in txt:       # 红利 → 成长（极低值转仓）；注意别写"卖"字，免得被当成"今天就做"
        how = f"；怎么做：从红利池里赎回这一批、申购{g}基金（金额按记账页：{PAGE}ledger.html；同一家基金公司优先用基金转换，15:00 前提交）"
    elif "转红利" in txt:   # 成长 → 红利（高位卖出）
        how = f"；怎么做：把所说比例的{g}基金换成红利低波100 基金（金额按记账页：{PAGE}ledger.html；可转换的优先转换，持有不满 7 天一般收 1.5% 赎回费，先看你的基金）"
    elif PL["zone"] in ("pause", "wk", "day", "dbl"):
        how = "；只改这周定投款买哪只，原有持仓不动"
    act = "；".join(PL["actions"] + PL["warn"]) + how + ("；" + "，".join(gap) if gap else "")
    state = f"{PL['zone_name']}|阈值{P['th_date']}"
    th = f"（阈值 {P['th_date']} 起：每周买 <{T['mid']}，加大 <{T['day']}，翻倍 <{T['dbl']}，卖出 {T['s1']}/{T['s2']}/{T['s3']}）"
    return state, f"信号值 {r:.4f}（{PL['zone_name']}）", act + th, tab


NEAR, FAR = 0.03, 0.05   # 离线 ≤3% 提醒一次；回到 >5% 才算离开（防来回）


def rot_near(d, g, tab, prev_state):
    """轮动预警（2026-12-02 加，只提醒）：信号值快碰到买入线 / 翻倍线 / 第一档卖出线时提前说一声，每次靠近只发一次"""
    L, P = d["latest"], d["params"]
    T, r = P["th"], L["ratio"]
    c = []
    if r >= T["mid"]:
        c.append(("近买入线", 1 - T["mid"] / r))
    elif T["dbl"] <= r < T["day"]:
        c.append(("近翻倍线", 1 - T["dbl"] / r))
    if r < T["s1"]:
        c.append(("近卖出线", T["s1"] / r - 1))
    key, dist = "无", None
    for k, x in c:
        if x <= (FAR if prev_state == k else NEAR) and (dist is None or x < dist):
            key, dist = k, x
    now = f"信号值 {r:.4f}；买入线 {T['mid']}、翻倍线 {T['dbl']}、第一档卖出线 {T['s1']}"
    if key == "近买入线":
        act = (f"离每周买入线 {T['mid']} 只差 {dist:.1%}（{g}再相对红利跌这么多）。连续 3 个交易日在线下才算进入，进入后每周五那份定投款改买{g}，"
               "不用卖任何东西。现在先不用动【预警，只提醒】")
    elif key == "近翻倍线":
        act = (f"离翻倍线 {T['dbl']} 只差 {dist:.1%}。跌破并连续 3 天、破净率又见底，才会开始把红利池的 1/3 分 3 批转进{g}；"
               f"先看一下红利池里有多少钱、基金能不能转换（记账页：{PAGE}ledger.html）【预警，只提醒】")
    elif key == "近卖出线":
        act = (f"离第一档卖出线 {T['s1']} 只差 {dist:.1%}（要再涨这么多）。过线后信号值再跌破 20 日均线才卖 1/3 换红利；"
               "先确认成长基金能不能转换成红利基金、持有满没满 7 天【预警，只提醒】")
    else:
        act = "照常"
    return key, now, act, tab


def th_preview(d):
    """阈值每年 1 月、7 月第一个交易日按 10 年分位重算：重算前两周按现有数据预告新线（只提醒）"""
    N = (d.get("params") or {}).get("th_next")
    if not N:
        return "无", "", "", "rotation"
    days = (dt.date.fromisoformat(N["date"]) - dt.date.fromisoformat(TODAY)).days
    out = []
    for nm, f in (("创业板50", "ratio.json"), ("科创50", "kc.json")):
        x = load(f)
        if not x:
            continue
        P, r, nt = x["params"], x["latest"]["ratio"], (x["params"].get("th_next") or {}).get("th")
        if not nt:
            continue
        zone = lambda T: "暂停区" if r >= T["mid"] else "翻倍买入区" if r < T["dbl"] else "加大买入区" if r < T["day"] else "每周买入区"  # noqa: E731
        out.append(f"{nm}：买入线 {P['th']['mid']} → 约 {nt['mid']}，翻倍线 {P['th']['dbl']} → {nt['dbl']}，卖出线 {P['th']['s1']}/{P['th']['s2']}/{P['th']['s3']} → {nt['s1']}/{nt['s2']}/{nt['s3']}；"
                   f"信号值 {r:.4f}，按新线会在{zone(nt)}（现在在{zone(P['th'])}）")
    if not (0 <= days <= 14) or not out:
        return "无", "轮动阈值下次重算 " + N["date"], "", "rotation"
    return f"预告 {N['date']}", f"{N['date']} 起轮动阈值按近 10 年分位重算（按现有数据预估，到那天会略有出入）", "；".join(out) + "。区间变了的话，下一封周报会按新线写本周怎么买【只提醒】", "rotation"


def dividend(d):
    """红利打分：每天按评分记下该买多少，先攒着；红利低波100 连跌 2 天后第二天一起买。只在“要下单 / 档位变了”时提醒"""
    L = d["latest"]
    es = L.get("eff", L["score"])
    wait = "（新档位还没连续 2 天，先按上一档）" if L.get("pending") else ""
    buy = bool(L.get("buy_next") and L.get("buy_amt"))
    sl = L.get("sell_next", 1 if es <= 6 else 0)     # 旧数据没有 sell_next 时按原来的判断
    if sl:
        act = f"评分到减仓线，{L.get('next_label', '下个交易日')}卖出红利仓位的 {sl:.0%}" if sl != 1 else f"{L['tier']} · 分批卖出"
    elif es <= 6:
        act = f"{L['tier']} · 这条线已经卖过，先不动"
    elif buy:
        act = f"红利低波100 已连跌 2 天，{L.get('next_label', '下个交易日')}下单 {L['buy_amt']} 元（攒着的一起买）"
    elif L["amount"]:
        ow = L.get("owed", 0)
        act = f"{L['tier']} · 先攒着（" + (f"已攒 {ow} 元，" if ow else "") + "等红利低波100 连跌 2 天一起买）"
    else:
        act = f"{L['tier']} · 暂停定投"
    # 只在“要下单 / 要减仓”时提醒；攒钱的日子（档位在少买、空仓之间变）不发
    return ("下单" if buy else f"减仓{sl}" if sl else "攒着" if (L["amount"] or L.get("owed")) else "暂停"), f"评分 {L['score']:.2f} / 20（{L['tier']}）{wait}", act, "dividend"


def a500(d):
    L = d["latest"]
    ma = "，已有效跌破年线" if L["below"] else ""
    if (load("overall.json") or {}).get("kj_pause"):     # 过热预警：见顶灯 ≥3 + 宽基贵 → 这周不买（2026-11-29 规则）
        return "暂停（过热预警）", f"便宜指数 {L['cheap']:.1f}（{L['zone']}）", "暂停：过热预警（见顶灯 ≥3 + 宽基贵），宽基这周不买，钱买红利", "a500"
    return L["zone"], f"便宜指数 {L['cheap']:.1f}（{L['zone']}）", f"{L['action']}{ma}", "a500"


def overseas(d):
    """海外小仓位：只有各基金的状态变化才提醒"""
    fs = d["funds"]
    state = "热:" + ",".join(f["name"][:4] for f in fs if f["latest"]["zone"] == "过热") + "|加:" + \
            ",".join(f["name"][:4] for f in fs if f["latest"]["zone"] in ("大幅回撤", "深度回撤"))   # 正常 ↔ 回调 不提醒
    now = "；".join(f"{f['name']} 回撤 {pc(f['latest']['dd'])}（{f['latest']['zone']}）" for f in fs)
    hot = [f["name"] for f in fs if f["latest"]["zone"] == "过热"]
    add = [f["name"] for f in fs if f["latest"]["zone"] in ("大幅回撤", "深度回撤")]
    act = ("；".join(([f"{'、'.join(hot)} 过热，暂停加钱"] if hot else []) + ([f"{'、'.join(add)} 回撤较大，有余钱可以多加"] if add else []))
           or "都照常持有")
    pr = d.get("premium")
    if pr and pr["value"] > 0.05:
        act += f"；亚太精选场内 ETF 溢价 {pc(pr['value'])}，买场外联接"
    return state, now, act, "funds.html#os"


def topsig(d):
    """见顶信号灯：亮灯个数变化就提醒"""
    L = d["latest"]
    lit = "、".join(L["lit"]) or "无"
    now = f"{L['count']} / 7 个信号亮着（{lit}）"
    return f"亮{L['count']}个", now, L["action"] + "（只作提醒，不改规则）", "temp"


def etf300(d):
    """托底资金（国家队）：状态变化就提醒（先观察，不进规则）"""
    L = d["latest"]
    pct = "—" if L["pct"] is None else pc(L["pct"], 0)
    now = (f"头部沪深300 ETF 规模 {L['size']:,} 亿，占沪深300 流通市值 {L['ratio']:.2f}%（近 252 日分位 {pct}），"
           f"近 20 日份额 {'+' if (L['chg20'] or 0) > 0 else ''}{pc(L['chg20'])}")
    hs, mk = load("hs300.json") or {}, load("market.json") or {}
    cheap = (hs.get("latest") or {}).get("cheap")
    return L["zone"], now, f"{L['action']}。暂定判断：{judge(L['zone'], cheap, mk.get('pb_hot'))}（只作参考，不改规则和倍数）", "temp"


def ntf(d):
    """国家队流向：只提醒集中大买新的一段（加仓）"""
    L = d["latest"]
    now = f"4 只沪深300 ETF 近 20 日净申购 {L['f4_20']:+,} 亿，占沪深300 市值 {(L.get('r20') or 0) * 1000:+.1f}‰（≥2‰ 算集中大买）"
    return L["key"], now, L["action"] + "（只作提醒，不改倍数）", "temp"


def ntf_rush(d):
    """国家队急买（实验）：近 5 日净申购 ≥ 沪深300 流通市值的 1.5‰，第一天发提醒；只作参考，不改倍数"""
    r = d["latest"].get("rush") or {}
    if not r:
        return "无", "无数据", "没有急买", "temp"
    on = r.get("on")
    state = f"急买|{r.get('since')}" if on else "无"
    now = (f"4 只沪深300 ETF 近 5 日净申购 {r.get('d5', 0):+,} 亿，占沪深300 市值 {(r.get('r5') or 0) * 1000:.2f}‰（≥{r['th'] * 1000:.1f}‰ 算急买）"
           + (f"，已连续 {r['days']} 天（{r['since']} 起）" if on else ""))
    act = ("国家队几天内突然大买：历史上之后 60 日沪深300 多半上涨。按规则买，不额外加钱【实验】" if on else "没有急买")
    return state, now, act, "temp"


def verdict(d):
    """组合信号（实验）：几个指标同时出现的组合。只在 跟进买入 / 见底加码 / 高位撤离 / 高位护盘 亮起时发提醒"""
    L = d["latest"]
    facts = "；".join(f"{x['name']} {x['text']}" for x in L.get("facts", []))
    return L["title"], facts, L["act"] + "【实验，只作提醒，不改倍数】", "overview"


def ntfscene(d):
    """国家队场景（实验）：大额买卖一小波一小波地看，场景换了发提醒（"不发"的场景只在网页显示）"""
    L, st = d["latest"], d["latest"].get("stage")
    now = f"{L['loc']}；" + (f"{st['from']} 起{st['dir']}第 {st['days']} 天，累计 {st['sum_yi']:+,} 亿（市值 {abs(st['sum_pm']):.1f}‰，2023 年以来第 {st['rank']} 大），"
                            f"大额 {st['big_days']} 天，近 5 天日均 {st['l5_yi']:+,} 亿（{st['pace']}）；沪深300 {st['hs_from']} → {st['hs_to']}（{st['hs_chg']:+.1f}%）"
                            if st else "没有集中买卖")
    s = (d.get("stats") or {}).get(L["key"]) or {}
    bt = f"；同类节点之后 60 天平均 {s['f60']['avg']:+.1f}%，{s['f60']['n']} 次里涨 {s['f60']['up']} 次" if s.get("f60") else ""
    pv = L.get("pos") or {}, L.get("vol") or {}
    side = f"；手里的量近一年排 {pv[0]['rank']:.0f}（{pv[0]['tag']}）" if pv[0].get("rank") is not None else ""
    side += f"，成交是近半年的 {pv[1]['q']:.2f} 倍（{pv[1]['tag']}）" if pv[1].get("q") else ""
    hint = "。".join(L.get("hint") or [])
    return L["name"], now + side + bt, L['act'].replace('；', '，') + (f"。{hint}" if hint else "") + "【实验，只作参考，不改倍数】", "temp"


def ntfshort(d):
    """短线（实验）：用手里的仓位做 T。只在"加仓"和"卖回"那天发提醒"""
    s, ss = d["latest"]["short"], d["short"]["stats"]
    now = f"条件：5 天跌 ≥2.5% + 国家队当天买 ≥ 市值 0.1‰ + 成交不缩量 + 不在高位；2023 年起 {ss['n']} 次，赚 {ss['win']} 次，平均每次 {ss['avg']:+.2f}%"
    return s["state"], now, s["act"] + "【实验，小钱试】", "temp"


def divjudge(d):
    """红利综合判断（实验）：便宜灯 + 红利 ETF 资金 + 国家队；只在 ⚠ 重点 / 偏弱 时发"""
    on = [x["name"] for x in d["lights"] if x["on"]]
    fl = d.get("flow") or {}
    now = f"便宜灯 {d['n']}/6（{'、'.join(on) or '都没亮'}）；红利 ETF 资金近 20 天 {fl.get('f20', 0):+.1f}%（占规模）：{fl.get('text', '—')}"
    return d["head"], now, d["act"].replace("；", "，") + "【实验，只作参考，不改倍数】", "dividend"


def divlamp(d):
    """红利便宜灯（实验，2026-11-30）：亮到 3 个发一次、亮到 4 个以上再发一次、从 4 个掉回 3 个也发、一个都不亮也发（只在变的那天）。
    回测 2018-05 起：评分照旧记账、只在灯 ≥3 + 跌 2 天时下单，买进的钱年化 10.13%，现行 9.46%，回撤一样；规则不改，只作参考"""
    n = d["n"]
    on = [x["name"] for x in d["lights"] if x["on"]]
    state = "亮 4 个以上" if n >= 4 else "亮 3 个" if n == 3 else "一个没亮" if n == 0 else "亮 1~2 个"
    now = f"便宜灯 {n}/6（{'、'.join(on) or '都没亮'}）"
    act = ("红利很便宜：攒着的钱放心按规则买、该加码就加码" if n >= 4 else "红利便宜，攒着的钱可以放心按规则买、该加码就加码" if n >= 3
           else "红利一点都不便宜，照评分买，别额外加钱" if n == 0 else "照评分买")
    return state, now, act + "【实验，只作参考，不改倍数】", "dividend"


def kuanji_x(d):
    """宽基加大 / 暂停（实验）：只在快速加大、慢慢加、暂停时发"""
    K = d["kuanji"]
    on = [x["name"] for x in K["ups"] if x["on"]]
    off = [x["name"] for x in K["downs"] if x["on"]]
    now = f"大方向 {d['dir']}（{d['score']:+d}）；加码灯 {len(on)}/4（{'、'.join(on) or '无'}）；减速灯 {len(off)}/3（{'、'.join(off) or '无'}）"
    return K["key"], now, K["act"].replace("；", "，") + "【实验：要不要多买由你定，下单清单不变】", "broad"


def kj_ntsell(d):
    """宽基卖出 / 买回（实验）：看国家队手里的量排位，只在"卖出""买回"那天发"""
    N = d.get("ntsell") or {}
    k = N.get("key", "无")
    act = N.get("act", "") if k in ("卖出", "买回", "预警") else N.get("act", "") if k in ("卖出中", "预警中") else f"国家队排位 {N.get('pos')}，照常"
    return k, f"国家队手里的量排位 {N.get('pos')}（2023 年以来 0 最少、100 最多）", act + "【实验：由你定，下单清单不变】", "broad"


def top3_x(d):
    """轮动大顶三项（实验）：信号值偏高 + 见顶灯 ≥3 + 国家队手里少，都达标才发"""
    T = d.get("top3") or {}
    now = "；".join(f"{v['name']}：" + "、".join(f"{i['name']}{'✓' if i['on'] else '✗'}" for i in v["items"]) for v in T.values())
    key = d.get("top3_key", "无")
    now_all = [v["name"] for v in T.values() if v.get("all")]
    act = (f"⚠ 大顶信号齐了（{'、'.join(now_all)}）：轮动到三档线就按规则走，别犹豫，想先减一部分也可以【实验，只提醒】" if now_all
           else f"这一段 {key[6:-3]} 起提醒过，今天三项没有全齐，照规则【实验，只提醒】" if key != "无"
           else "大顶信号没齐，照规则【实验，只提醒】")
    return key, now, act, "rotation"


def ntf_pull(d):
    """国家队大买后回落（实验）：连续 2 天以上才提醒；只作参考，不改倍数"""
    p = d["latest"].get("pull") or {}
    lv, dn = p.get("level"), p.get("days", 0)
    on = lv in ("轻度回落", "明显回落") and dn >= 2
    state = f"{lv}|{p.get('since')}" if on else "无"
    now = f"{lv}：已连续 {dn} 天（{p.get('since')} 起），近 5 日 {p.get('d5', 0):+,} 亿、近 20 日 {p.get('d20', 0):+,} 亿" if on else f"{lv or '无'}（近 5 日 {p.get('d5', 0):+,} 亿）"
    act = ("短期偏弱，按规则买，不额外加钱。想减仓的话这时减比较合适（参考：减 1/3、60 天后买回，回测不稳定）【实验】"
           if on else "没有持续回落")
    return state, now, act, "temp"


def judge(zone, cheap, pb_hot):
    """和页面上的暂定判断同一张表：国家队状态 × 沪深300 便宜指数"""
    lv = "mid" if cheap is None else "cheap" if cheap >= 60 else "mid" if cheap >= 40 else "dear"
    T = {"大幅流入·托底": {"cheap": "有人托底，按规则买可以放心执行；不额外加钱，短期 1~3 个月可能还会下探", "mid": "有人托底，照常买", "dear": "少见：托底资金在买、但指数不便宜，照常"},
         "重仓持有": {"cheap": "下跌有人接，照常买", "mid": "照常", "dear": "托底资金还在，但已不便宜，按规则少买"},
         "撤出中": {"cheap": "接盘的人在减少，别急着加码", "mid": "偏谨慎，照常", "dear": "偏热：少买，止盈可以积极一点"},
         "低仓观望": {"cheap": "没人托底，按规则买，但要接受更大波动", "mid": "照常", "dear": "偏热，按规则少买"}}
    t = T.get(zone, {}).get(lv, "跟着便宜指数走，这个指标不额外说什么")
    if pb_hot and zone in ("大幅流入·托底", "重仓持有"):
        t += "；破净率也已见底"
    return t


def ndx(d, prev_prem):
    L, pr = d["latest"], d.get("premium")
    # 溢价率用滞后区间，避免在 5% 附近来回提醒：>5% 记为“高”，≤3% 记为“低”，中间保持上次
    prem = prev_prem or "未知"
    if pr:
        prem = "高" if pr["value"] > 0.05 else "低" if pr["value"] <= 0.03 else (prev_prem or "中")
    state = f"{L['action']}|溢价{prem}"   # 只在该做的事变了才提醒（回调 ↔ 接近高点都是照常定投，不提醒）
    act = L["action"]
    if pr and prem == "高":
        act += f"；场内ETF溢价 {pc(pr['value'])}，改买场外联接基金"
    elif pr and prem == "低":
        act += f"；场内ETF溢价 {pc(pr['value'])}，可以买场内"
    return state, f"回撤 {pc(L['dd'])}（{L['zone']}），{'跌破' if L['below'] else '位于'}年线", act, "ndx"


def bank_flow(d):
    """银行 ETF 资金回流（实验）：近 10 个交易日净流入 ≥ 规模 12%，只在回流出现那几天提醒，不改买卖"""
    F = (d.get("latest") or {}).get("flow")
    if not F:
        return "无", "银行 ETF 资金：暂无数据", "", "bond"
    hs = [h for h in F["hist"] if h["fwd"].get("60") is not None]
    past = "、".join(f"{h['fwd']['60']:+.1f}%" for h in hs) or "—"
    now = f"近 10 个交易日银行 ETF 净流入 {F['net10']:+.1f} 亿（占规模 {F['r10']}%，≥{F['th']:.0f}% 算回流）"
    act = (f"银行资金在回流：照常定投，不用额外加钱，也不用追。2025-06 以来出现过 {len(F['hist'])} 次，满 60 天的 {len(hs)} 次之后 60 天银行 ETF 走势依次 {past}，有好有坏"
           "【实验，只提醒，不改买卖】") if F["on"] else "照常定投【实验，只提醒】"
    return ("回流" if F["on"] else "无"), now, act, "bond"


SWING = {"银行低点波段（实验）": "中证银行", "红利低点波段（实验）": "红利低波100", "纳指低点波段（实验）": "纳指100"}


def swing_x(d, asset):
    """低点波段雷达（实验）：比近一年高点跌 ≥1 倍自己的年化波动 + 在年线下方才算低点。
    只在"买点（今天触发）"和"该卖"时发邮件；"持有中"是按规则的虚拟单，不是你的持仓。"""
    a = next((x for x in d.get("assets", []) if x["name"] == asset), None)
    if not a:
        return "无", f"{asset}低点波段：暂无数据", "", "bond"
    h = a.get("hist")
    past = f"回测 {h['n']} 次，平均每次 {h['avg']:+.1f}%、{h['win']}% 赚、中途最深浮亏 {h['worst']}%" if h else "历史上没触发过"
    tag = {"有参考": "回测证据：有参考（独立行情只有 4~6 段）", "偏弱": "回测证据：偏弱（次数少）"}.get(a["ev"], "")
    now = f"{asset} {a['price']:g}，比近一年高点 {a['dd']:g}%，触发价 {a['trig']:g}" + (f"（还要再跌 {a['need']:g}%）" if a["need"] > 0 else "（已在线下）")
    if a["pending"] == "买":
        act = (f"{asset}跌到低点区（比近一年高点跌 ≥{a['sig']:g}% 且在年线下方）：想参与，下个交易日收盘前拿一笔单独的钱买、不动定投，"
               f"涨回约 {round((a['trig'] + a['hi']) / 2, 2):g}（触发价和一年高点的中间）或满 250 个交易日再卖。{past}，买了之后还可能再浮亏，只用能接受的钱。{tag}【实验，只提醒，不改下单】")
        return "买点", now, act, "bond"
    if a["pending"] == "卖":
        o = a.get("open") or {}
        act = (f"{asset}这笔波段到卖点，{a['status']}：按规则下个交易日收盘卖。按规则的虚拟单 {o.get('buy', '')} 买入 {o.get('buy_px', '')}，现在 {o.get('ret', 0):+.1f}%。"
               "【实验，只提醒，这是按规则算的虚拟单，不是你的持仓】")
        return "该卖", now, act, "bond"
    if a.get("open"):
        o = a["open"]
        return "持有中", now, f"按规则的虚拟单持有中：{o['buy']} 买入，现在 {o['ret']:+.1f}%，目标 {o['target']:g}（还差 {o['to_target']:g}%）【实验】", "bond"
    return "无", now, "没到低点，照常定投【实验，只提醒】", "bond"


def dip_x(d):
    """红利低波抄底信号（实验）：跌破一年高点 9% + 止跌阳线 + 红利评分 ≥9 才算买点；评分跌回 ≤9 卖。
    只在"买点（今天触发）"和"卖点（今天触发）"时提醒；"持有中"是按规则算的虚拟单，不是你的持仓。"""
    if not d or not d.get("date"):
        return "无", "红利低波抄底：暂无数据", "", "dividend"
    h = d.get("hist") or {}
    past = (f"回测 2018 起 {h['n']} 笔，{h['win']}% 赚、平均每次 {h['avg']:+.1f}%；账户口径年化 {d['bt']['ann']:+.1f}%、"
            f"最大回撤 {d['bt']['mdd']:.1f}%（样本少、评分是主场拟合，打折看）") if h else "历史上没触发过"
    now = (f"红利低波100 {d['price']:g}，比近一年高点 {d['dd']:g}%，评分 {d['score']}"
           + (f"（还要再跌 {d['need']:g}% 到触发线）" if d["need"] > 0 else "（已在触发区）"))
    if d.get("pending") == "买":
        act = (f"抄底信号触发（跌够 9% + 止跌阳线 + 评分 ≥9）：想参与，拿一笔单独的钱买、不动定投，评分跌回 9 以下就走。"
               f"{past}【实验，只提醒，不改下单】")
        return "买点", now, act, "dividend"
    if d.get("pending") == "卖":
        act = "抄底虚拟单到卖点（评分跌回 9 以下）：按规则卖出。【实验，只提醒，这是按规则算的虚拟单，不是你的持仓】"
        return "该卖", now, act, "dividend"
    if d.get("open"):
        o = d["open"]
        return "持有中", now, f"按规则的虚拟单持有中：{o['buy']} 买入，现在 {o['ret']:+.1f}%【实验】", "dividend"
    return "无", now, "没触发抄底信号，照常定投【实验，只提醒】", "dividend"


def gold(d):
    """黄金六档：结论一变就提醒（ETF 资金恐慌撤出、涨得极端可以卖一部分 都在里面）"""
    L = d["latest"]
    return L["zone"], f"{L['why']}；离最高点 {pc(L['dd'])}，比年线{'高' if L['dev'] >= 0 else '低'} {pc(abs(L['dev']))}", L["action"], "gold"


def bond(d):
    L = d["latest"]
    st = "可以多加" if L["zone"] == "便宜" else "照常"     # 偏贵、正常都是照常定投，来回切不提醒
    return st, f"十年国债 {L['close']:.2f}%，比近一年均值{'高' if L['dev'] >= 0 else '低'} {abs(L['dev']):.0f}bp（{L['zone']}）", L["action"], "bond"


def short(n):
    return re.sub(r"ETF发起式联接|ETF联接|发起式|\(QDII\)|（QDII）|混合|股票|指数|[AC]$", "", n)


# 组合比例（2026-11-12 纳指移出组合，其余按原比例放大）；纳指100 单独小额定投，不占比例
WEIGHTS = {"创业板轮动": 31.25, "科创板轮动": 18.75, "红利打分": 18.75, "黄金": 18.75, "A500 / 沪深300": 12.5}


def complete_window(d, name, w):
    mask = ((d.get("series") or {}).get("g") or {}).get(name, {}).get("complete") or []
    return len(mask) >= w and all(x is True for x in mask[-w:])


def broad_alert(d):
    """宽基大额流入（实验）：六大宽基近1周净申购合计>200亿，或单个金额≥50亿且占规模>5%。只提醒，不改下单"""
    six = ["沪深300", "上证50", "科创50", "创业板", "中证500", "中证1000"]
    rows = [r for r in d.get("rows", []) if r.get("name") in six]
    if len(rows) != len(six) or any(not complete_window(d, r["name"], 5) or r.get("w1") is None or r.get("w1p") is None for r in rows):
        return "数据不足", "六大宽基近1周ETF数据不齐，不报合计或大额流入", "照规则【实验，只提醒】", "flow"
    tot1 = sum(r["w1"] for r in rows)
    tot4 = sum(r["w4"] for r in rows) if all(complete_window(d, r["name"], 20) and r.get("w4") is not None for r in rows) else None
    top3 = sorted(rows, key=lambda r: -r["w1"])[:3]
    hot = tot1 > 200 or any(r["w1"] >= 50 and r["w1p"] > 5 for r in rows)
    now = (f"六大宽基近1周净申购 {tot1:+.0f} 亿（" + "、".join(f"{r['name']} {r['w1']:+.0f}亿" for r in top3)
           + (f"），近4周合计 {tot4:+.0f} 亿" if tot4 is not None else "），近4周数据不足"))
    if hot:
        return "大额流入", now, "宽基有大钱在进，托底扩散中；照规则分批跟，不额外追【实验，只提醒】", "flow"
    return "正常", now, "宽基流入未到大额阈值，照规则【实验，只提醒】", "flow"

def collect(prev, readiness=None):
    ready = readiness if readiness is not None else F.readiness(DATA)
    out = {}
    pairs = [("创业板轮动", "ratio.json", lambda d: rotation(d, "创业板50", "rotation")),
             ("科创板轮动", "kc.json", lambda d: rotation(d, "科创50", "kc")),
             ("创业板轮动预警", "ratio.json", lambda d: rot_near(d, "创业板50", "rotation", (prev.get("创业板轮动预警") or {}).get("state"))),
             ("科创板轮动预警", "kc.json", lambda d: rot_near(d, "科创50", "kc", (prev.get("科创板轮动预警") or {}).get("state"))),
             ("轮动阈值重算预告", "ratio.json", th_preview),
             ("红利打分", "dividend.json", dividend),
             ("A500 / 沪深300", "a500.json", lambda d: a500(d)[:3] + ("broad",)),   # 两个用同一个便宜指数
             ("纳指100", "ndx.json", lambda d: ndx(d, (prev.get("纳指100") or {}).get("prem"))),
             ("黄金", "gold.json", gold),
             ("债基", "bond.json", bond),
             ("银行资金回流（实验）", "bank.json", bank_flow),
             *[(n, "swing.json", (lambda a: lambda d: swing_x(d, a))(a)) for n, a in SWING.items()],
             ("红利低波抄底（实验）", "dip.json", dip_x),
             ("海外小仓位", "overseas.json", overseas),
             ("国家队流向", "ntf.json", ntf),
             ("组合信号（实验）", "verdict.json", verdict),
             ("国家队场景（实验）", "ntfstage.json", ntfscene),
             ("短线（实验）", "ntfstage.json", ntfshort),
             ("红利综合判断（实验）", "divjudge.json", divjudge),
             ("红利便宜灯（实验）", "divjudge.json", divlamp),
             ("宽基加大 / 暂停（实验）", "overall.json", kuanji_x),
             ("宽基卖出 · 看国家队（实验）", "overall.json", kj_ntsell),
             ("轮动大顶三项（实验）", "overall.json", top3_x),
             ("宽基大额流入（实验）", "secflow.json", broad_alert),
             ("见顶信号灯", "topsig.json", topsig)]
    for name, f, fn in pairs:
        d = load(f)
        if not d:
            continue
        state, now, act, tab = fn(d)
        out[name] = {"state": state, "now": now, "act": act, "tab": tab, "date": (d.get("latest") or {}).get("date") or d.get("date")}
        if name == "纳指100":
            out[name]["prem"] = state.split("溢价")[-1]
    mf = load("myfunds.json")
    if mf:
        F = mf["funds"]
        add = sorted(f["code"] for f in F if f["tag"] == "add")
        cut = sorted(f["code"] for f in F if f["tag"] == "cut")
        nm = lambda cs: "、".join(short(f["name"]) for f in F if f["code"] in cs) or "无"  # noqa: E731
        c = mf["count"]
        out["我的基金"] = {"state": "加:" + ",".join(add) + "|减:" + ",".join(cut), "tab": "funds.html", "date": mf["updated"][:10],
                       "now": f"{len(F)} 只：可以加 {c['add']}、照常 {c['hold']}、先别加 {c['wait']}、可以减 {c['cut']}",
                       "act": f"可以加：{nm(add)}" + (f"；可以减：{nm(cut)}" if cut else "")}
    m, t = load("market.json"), load("temp.json")
    if t:
        L = t["latest"]
        pb = ""
        if m:
            pb = f"；破净率 {m['extra']['pb_val'] * 100:.1f}%（{'已到' if m['pb_hot'] else '未到'}见底标准，轮动{'可以' if m['pb_hot'] else '暂不'}加码）"
        out["市场温度"] = {"state": f"{L['zone']}·见底{L['bottom']['count']}", "tab": "temp", "date": L["date"],
                       "now": f"{L['zone']}区：见底灯 {L['bottom']['count']}/6，见顶灯 {L['top']['count']}/7，方向{L['dir']['label']}（{L['dir']['text']}）",
                       "act": L["action"] + "（只作提醒，不改规则）" + pb}
    for name, status in ready["items"].items():
        if name not in out:
            out[name] = {"state": "待确认", "now": "无正式信号", "act": "等待数据", "tab": "", "date": None}
        v = out[name]
        v["ready"] = status["ready"] and not ready.get("await_session")
        v["expected"] = ready["target"]
        if not v["ready"]:
            v["act"] = f"截至 {v.get('date') or '无数据'}，等待 {ready['target']} 正式数据；暂不据此操作。"
        v["confirmed_state"] = (v["state"] if v["ready"] else
                                (prev.get(name) or {}).get("confirmed_state", (prev.get(name) or {}).get("state")))
    h = load("health.json") or {}
    stale = [v["name"] for v in (h.get("items") or {}).values()
             if not v.get("warning") and not v.get("ref") and (v.get("stale_days") is None or v["stale_days"] > 12)]
    stale.extend(v["warning"] for v in (h.get("items") or {}).values() if v.get("warning"))
    nt, hs = load("ntf.json"), load("hs300.json")
    try:
        if nt and hs and (dt.date.fromisoformat(hs["latest"]["date"]) - dt.date.fromisoformat(nt["latest"]["date"])).days > 7:
            stale.append("国家队流向（ETF 份额 / 净值）")
        for k in ("ratio.json", "kc.json"):
            pl = (load(k) or {}).get("plan") or {}
            if pl.get("pb_stale") and "全A破净率（加码已暂停）" not in stale:
                stale.append("全A破净率（加码已暂停）")
    except Exception:  # noqa: BLE001
        pass
    pending = [v["pending"] for v in (h.get("items") or {}).values() if v.get("pending")]
    out["数据源"] = {"state": "异常:" + "、".join(stale) if stale else "待确认" if not ready["ready"] else "正常",
                    "now": f"{len(h.get('items') or {})} 项" + ("；待更新：" + "、".join(pending) if pending else ""), "act": "请查看 Actions 运行记录" if stale else "正式信号待确认，暂缓下单" if not ready["ready"] else "无需处理",
                    "tab": "", "date": h.get("updated", "")[:10]}
    return out


# ---------------------------------------------------------------- 发 Issue
SCN_LV = {}


def gh(method, path, body=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json",
                                          "User-Agent": "ratio-signal", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null")


def post(title, body, prefix):
    body += f"\n\n[打开信号看板]({PAGE}) · 提醒给 @{OWNER}"
    if not TOKEN:
        print(f"（本地运行，不发送）\n# {title}\n{body}\n")
        return
    # 不再自动关闭旧提醒：机器人关闭时 GitHub 会再发一封"Closed #N"的空邮件
    it = gh("POST", "/issues", {"title": title, "body": body})
    print(f"已发送：{title} → {it.get('html_url')}")


def brief(act):
    """操作说明只留第一句（去掉“距买入线还需…”“阈值…”这类细节，网页上有）"""
    act = re.split(r"；距|（阈值|。暂定判断", act)[0]
    act = re.sub(r"（只作(提醒|参考)[^）]*）", "", act)
    if len(act) > 45 and "；" in act:     # 太长的只留第一句
        act = act.split("；")[0]
    return act


def table(cur):
    rows = ["| 板块 | 现在 | 怎么做 |", "|---|---|---|"]
    for name, v in cur.items():
        if name == "数据源" and "无需处理" in v["act"]:
            continue
        if name in ("创业板轮动预警", "科创板轮动预警", "轮动阈值重算预告", *SWING) and v["state"] in ("无", "持有中"):
            continue      # 没触发时不占表格
        link = (f"[{name}]({PAGE}{v['tab']})" if ".html" in v["tab"] else f"[{name}]({PAGE}?go={v['tab']})") if v["tab"] else name
        w = f"（{WEIGHTS[name]:g}%）" if name in WEIGHTS else "（不占比例）" if name == "纳指100" else ""
        rows.append(f"| {link}{w} | {v['now']} | {brief(v['act'])} |")
    return "\n".join(rows)


OPS = list(WEIGHTS) + ["纳指100", "债基"]          # 要操作的（定投板块）


def build_plan(cur, readiness=None):
    """按组合比例和本周信号生成清单。红利打分未用款放债基，其他板块按各自规则。"""
    ready = readiness if readiness is not None else F.readiness(DATA)
    base, rows = 1000, []
    for name, f, g in (("创业板轮动", "ratio.json", "创业板50"), ("科创板轮动", "kc.json", "科创50")):
        d = load(f)
        if not d:
            continue
        share = base * WEIGHTS[name] / 100
        acts = d["plan"]["actions"]
        first = acts[0] if acts else ""
        fixed = sum(int(x) for x in re.findall(r"加码\s*(\d+)\s*元", "；".join(acts)))
        if "买" + g in first and "暂停买" + g not in first:
            rows.append({"name": name, "what": g, "amt": share, "fixed": fixed, "note": d["plan"]["zone_name"]})
        else:
            rows.append({"name": name, "what": "红利低波100", "amt": share, "fixed": 0, "note": f"{d['plan']['zone_name']}，这部分买红利"})
    dv = load("dividend.json")
    if dv:
        share = base * WEIGHTS["红利打分"] / 100
        L = dv["latest"]
        m = (L["amount"] or 0) / 200
        if L.get("eff", L["score"]) <= 6:
            rows.append({"name": "红利打分", "what": "红利低波100", "amt": 0, "fixed": 0, "note": "评分很低，按页签分批卖出；这部分存着"})
        elif m == 0:
            rows.append({"name": "红利打分", "what": "债基", "amt": share, "fixed": 0, "note": f"{L['tier']}，暂停，这部分放债基存着"})
        else:
            rows.append({"name": "红利打分", "what": "红利低波100", "amt": share * m, "fixed": 0, "note": f"{L['tier']}{'' if '倍' in L['tier'] or '0.3' in L['tier'] else f' {m:g} 倍'}，先攒着（攒着的钱放债基），红利低波100 连跌 2 天后一起买", "daily": True})
            if m < 1:
                rows.append({"name": "红利打分", "what": "债基", "amt": share * (1 - m), "fixed": 0, "note": "没用到的部分放债基，评分高了再拿出来买红利"})
    for name, f, what, w in (("A500 / 沪深300", "a500.json", "A500（或沪深300）", "A500 / 沪深300"), ("黄金", "gold.json", "黄金", "黄金")):
        d = load(f)
        if not d:
            continue
        share, mm = base * WEIGHTS[w] / 100, d["latest"]["mult"]
        OV = load("overall.json") or {}
        if name.startswith("A500") and OV.get("kj_pause"):   # 2026-11-29：过热预警（见顶灯 ≥3 + 宽基贵）时宽基停买，钱买红利
            rows.append({"name": name, "what": "红利低波100", "amt": share, "fixed": 0, "note": "过热预警（见顶灯 ≥3 + 宽基贵）：宽基这周不买，这部分买红利"})
            continue
        rows.append({"name": name, "what": what, "amt": share * mm, "fixed": 0,
                     "note": (d["latest"]["zone"] + "：" if name == "黄金" else "") + d["latest"]["action"]})
        if mm < 1:
            rows.append({"name": name, "what": "红利低波100", "amt": share * (1 - mm), "fixed": 0, "note": "没买完的部分买红利"})
    side = []
    nd = load("ndx.json")
    if nd:     # 纳指100 不占组合比例，单独小额定投
        pr = (nd.get("premium") or {}).get("value")
        side.append({"name": "纳指100", "what": "纳指100 场外联接" if pr and pr > .05 else "纳指100",
                     "note": "不占比例，单独小额定投（每天约 20~100 元）" + (f"；场内溢价 {pr * 100:.1f}%，买场外" if pr and pr > .05 else "")})
    nt = load("ntf.json")
    if nt and nt["latest"].get("fresh") and not nt["latest"].get("hot") and nt["latest"].get("episode"):
        ds = [x[0] for x in nt["series"]]
        ep = nt["latest"]["episode"]["date"]
        k = len(ds) - 1 - ds.index(ep) if ep in ds else 99
        if k < 10:     # 4 周的量分 2 周买完
            rows.append({"name": "国家队加仓", "what": "A500（或沪深300）", "amt": base * WEIGHTS["A500 / 沪深300"] / 100 * 2, "fixed": 0,
                         "note": f"国家队集中大买（{ep} 开始）：额外 4 周的量分 2 周买，这是第 {1 if k < 5 else 2} / 2 周"})
    for r in rows:
        r["amt"] = round(r["amt"])
    data = {"date": ready["date"], "updated": TODAY, "target": ready["target"],
            "week": F.weekly_window(F.beijing_now().date()),
            "ready": ready["ready"], "readiness": ready["items"],
            "pending": F.missing_text(ready),
            "base": base, "rows": rows, "side": side,
            "buy": sum(r["amt"] for r in rows), "fixed": sum(r["fixed"] for r in rows),
            "note": "金额按每周预算等比例换算；“另外加码”是固定金额（破净率见底时），不随预算变。超出预算的部分从备用金出。"}
    with open(os.path.join(DATA, "plan.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


def plan_md(P):
    lines = ["| 板块 | 买什么 | 金额 | 说明 |", "|---|---|---|---|"]
    for r in P["rows"]:
        amt = f"{r['amt']} 元" + ("（攒着一起买）" if r.get("daily") else "") + (f" + 另外加码 {r['fixed']} 元" if r["fixed"] else "")
        lines.append(f"| {r['name']} | {r['what']} | {amt} | {r['note']} |")
    over = P["buy"] - P["base"]
    lines.append(f"\n合计 {P['buy']} 元" + (f"（比预算多 {over} 元，从备用金出）" if over > 0 else f"（预算里有 {-over} 元没花，存着）" if over < 0 else "")
                 + (f"，另外加码 {P['fixed']} 元" if P["fixed"] else "") + "。按自己的预算等比例换算，网页总览可以直接填预算。")
    for r in P.get("side") or []:
        lines.append(f"\n另外：**{r['name']}**（{r['what']}）{r['note']}。")
    return "\n".join(lines)


SELL = re.compile(r"卖|减|止盈|转红利")


def group_of(n, b, cur, report):
    """今天就做：卖出类、红利打分（按日买）；周五再定：其他定投板块（周五按周四收盘下单）"""
    if n == "数据源":
        return "数据源"
    if n == "短线（实验）" and b.startswith(("加仓", "卖回")):
        return "今天就做"
    if n == "红利打分" and not b.startswith(("下单", "减仓")):
        return "提醒"
    if n in OPS or (n == "国家队流向" and b.startswith("加仓")):
        if SELL.search(re.split(r"；距|（阈值", cur[n]["act"])[0]) or (n == "红利打分" and b.startswith(("下单", "减仓"))):
            return "今天就做"
        return "本周下单" if report else "周五再定"
    return "提醒"


def change_lines(changes, cur, prev, report=False, reference=False):
    """按“今天就做 / 周五再定（周报里叫本周下单）/ 提醒 / 数据源”分组的变化说明"""
    mf = load("myfunds.json") or {"funds": []}
    names = {f["code"]: short(f["name"]) for f in mf["funds"]}
    groups = {"今天就做": [], "本周下单": [], "周五再定": [], "本周参考": [], "提醒": [], "数据源": []}
    for n, a, b in changes:
        g = group_of(n, b, cur, report)
        if reference and g in ("周五再定", "本周下单"):
            g = "本周参考"
        link = f"{PAGE}{cur[n]['tab']}" if ".html" in cur[n]["tab"] else f"{PAGE}?go={cur[n]['tab']}"
        if n == "我的基金":
            pa, pb = [dict(x.split(":") for x in st.split("|")) for st in (a, b)]
            sa, sb = (set(filter(None, pa["加"].split(","))), set(filter(None, pa["减"].split(",")))), \
                     (set(filter(None, pb["加"].split(","))), set(filter(None, pb["减"].split(","))))
            parts = []
            for lab, x, y in (("新变成可以加", sb[0], sa[0]), ("不再是可以加", sa[0], sb[0]), ("新出现可以减", sb[1], sa[1]), ("不再是可以减", sa[1], sb[1])):
                if x - y:
                    parts.append(f"{lab}：{'、'.join(names.get(c, c) for c in sorted(x - y))}")
            groups[g].append(f"- **[我的基金]({link})**：{'；'.join(parts)}")
            continue
        tail = "（下一封周报按周四收盘再确认，现在不用动）" if g == "周五再定" else ""
        groups[g].append(f"- **[{n}]({link})**：{a.replace('|', '，')} → **{b.replace('|', '，')}**\n  - {cur[n]['now']}\n  - **{brief(cur[n]['act'])}**{tail}")
    return groups


def ntf_judge():
    """国家队综合判断（和网页同一套）：买得多不多（近 20 天 ±2‰）× 手里有多少（近一年排名）× 市场高低位"""
    N, E, T = load("ntf.json"), load("etf300.json"), load("temp.json")
    if not (N and E and T):
        return None
    rows = [x for x in N["series"] if len(x) > 6 and x[6]]
    if not rows:
        return None
    r = rows[-1]
    m, pct, z = r[3] / r[6] * 1000, E["latest"].get("pct"), T["latest"]["z"]
    act = "加" if m >= 2 else "减" if m <= -2 else "稳"
    pos = "中" if pct is None else "重" if pct >= .8 else "轻" if pct <= .2 else "中"
    loc = "低" if z <= 1 else "高" if z >= 3 else "中"
    if act == "加" and loc == "低":
        j = "国家队在低位集中加仓：跟着买"
    elif act == "减" and loc == "高":
        j = "国家队在高位撤：别追高，留意卖出"
    elif act == "稳" and pos == "轻" and loc == "高":
        j = "高位而国家队不在场：别追高"
    elif act == "稳" and pos == "重" and loc == "低":
        j = "国家队重仓托着：跌下来有人接，慢慢买"
    elif act == "减":
        j = "国家队在低位降温卖出：短期可能还涨，别追"
    else:
        j = "国家队没有明显动作"
    return f"{j}（近 20 天 {m:+.1f}‰，仓位近一年排 {'—' if pct is None else round(pct * 100)}）"


def headline():
    """一句话总结：市场温度 + 黄金 + 我的基金"""
    out = []
    t, g, mf = load("temp.json"), load("goldmodel.json"), load("myfunds.json")
    if t:
        out.append(f"- **市场温度**：{t['latest']['verdict']}")
    if g:
        out.append(f"- **黄金**：{g['latest']['verdict']}")
    vd = load("verdict.json")
    if vd and vd.get("latest"):
        out.insert(0, f"- **组合信号：{vd['latest']['title']}** → {vd['latest']['act']}（实验，只提醒）")
    nj = ntf_judge()
    if nj:
        out.insert(1, f"- **国家队**：{nj}")
    ov, dj = load("overall.json"), load("divjudge.json")   # 和总览同一份：大方向、宽基、红利
    if ov:
        out.insert(0, f"- **大方向：{ov['dir']}**（{ov['score']:+d}）→ {ov['dtext']}（实验）")
        out.insert(3, f"- **宽基**：{ov['kuanji']['key']} · {ov['kuanji']['act'].lstrip('⚠ ')}（实验，下单清单不变）")
    if dj:
        out.insert(4, f"- **红利**：{dj['head']}，便宜灯 {dj['n']}/6（实验）")
    if mf:
        c = mf["count"]
        add = [short(f["name"]) for f in mf["funds"] if f["tag"] == "add"]
        out.append(f"- **我的基金**：可以加 {c['add']}（{'、'.join(add) or '无'}）、照常 {c['hold']}、先别加 {c['wait']}、可以减 {c['cut']}")
    return "\n".join(out)


def weekly_report_gate(bj, ready, record, force=False):
    wk = "%d-W%02d" % bj.isocalendar()[:2]
    thu = F.weekly_window(bj.date())["thursday"]
    same = record.get("week") == wk
    already = same and record.get("confirmed") is True and record.get("signal_date") == thu
    window = bj.weekday() == 3 and bj.hour >= 17 or bj.weekday() == 4
    # Do not use Friday's close or a stale Wednesday in a Thursday report.
    eligible = bool((window or force) and not already and ready["ready"] and ready["target"] == thu
                    and F.is_session(dt.date.fromisoformat(thu)))
    return wk, thu, eligible, bool(same and not already)


def main():
    global SCN_LV
    SCN_LV = {v["name"]: v["level"] for v in ((load("ntfstage.json") or {}).get("scen") or {}).values()}
    prev = load("state.json")
    first = prev is None
    prev = prev or {}
    ready = F.readiness(DATA)
    cur = collect(prev, ready)
    P = build_plan(cur, ready)
    changes = [(n, (prev[n].get("confirmed_state") or prev[n]["state"]), v["state"]) for n, v in cur.items()
               if n in prev and v.get("ready") is not False
               and (prev[n].get("confirmed_state") or prev[n]["state"]) != v["state"]]
    rem = load("reminders.json") or []
    due = [r for r in rem if not r.get("done") and r["date"] <= TODAY]
    # Weekly plans are executable only when all formal inputs and outputs
    # correspond to Thursday's close. Forced runs must pass the same gate.
    bj = F.beijing_now()
    wk, thu, eligible, correction = weekly_report_gate(bj, ready, load("report.json") or {},
                                                        force=os.environ.get("REPORT") == "1")
    RJ = os.path.join(DATA, "report.json")
    report = eligible and not first
    late = report and (bj.weekday() > 4 or bj.weekday() == 4 and bj.hour >= 15)
    holiday = P["week"]["notice"]
    if not ready["ready"]:
        print("正式信号待确认：" + F.missing_text(ready))
    if not report:   # 平时只为"要做的事"发邮件：红利只在下单 / 减仓时；急买只在开始时（结束、攒着↔暂停这种不发）
        changes = [(n, a, b) for n, a, b in changes
                   if not (n == "红利打分" and not b.startswith(("下单", "减仓")))
                   and not (n == "组合信号（实验）" and b not in ("跟进买入", "见底加码", "高位撤离", "高位护盘"))
                   and not (n == "国家队场景（实验）" and not SCN_LV.get(b))
                   and not (n == "短线（实验）" and not b.startswith(("加仓", "卖回")))
                   and not (n == "宽基加大 / 暂停（实验）" and b == "照常")
                   and not (n == "宽基卖出 · 看国家队（实验）" and b not in ("卖出", "买回", "预警"))
                   and not (n == "轮动大顶三项（实验）" and b == "无")
                   and not (n == "银行资金回流（实验）" and b != "回流")
                   and not (n in SWING and b not in ("买点", "该卖"))
                   and not (n in ("创业板轮动预警", "科创板轮动预警") and b == "无")
                   and not (n == "轮动阈值重算预告" and b == "无")
                   and not (n == "红利便宜灯（实验）" and b not in ("亮 3 个", "亮 4 个以上", "一个没亮"))
                   and not (n == "红利综合判断（实验）" and not (b in ("跌透转头", "很便宜", "偏弱") or b.startswith(("突发大额 + 国家队", "大额流出", "红利流出 + 国家队买大盘", "大盘资金躲进红利"))))]
    G = change_lines(changes, cur, prev, report, reference=bool(holiday or late)) if changes else {}
    chg = "\n\n".join(f"**{k}**\n\n" + "\n".join(v) for k, v in G.items() if v)
    dues = "\n\n".join(f"### {r['title']}\n\n{r['body']}" for r in due)

    if first:
        post(f"【提醒已开启】{TODAY} 信号看板", "以后信号有变化时会发这样的邮件，每周收盘信号确认后还会发一封周报。下面是当前状态：\n\n"
             + table(cur), "【提醒已开启】")
    elif report:
        if holiday or late:
            when = "周五休市，清单仅供参考" if holiday else "本周下单时段已过"
            intro = holiday or "请先核对平台扣款记录，避免重复下单。"
            heading = "本周参考比例"
        else:
            when = ("明天" if bj.weekday() == 3 else "今天") + "（周五）15:00 前下单"
            intro = "按周四收盘的信号，以平台实际受理时间为准。"
            heading = "本周下单清单"
        body = (f"**{when}**\n\n{intro}\n\n"
                + headline() + f"\n\n### {heading}（每 1000 元）\n\n" + plan_md(P)
                + (f"\n\n### 这周有变化的\n\n{chg}" if chg else "") + (f"\n\n## 到期复盘\n\n{dues}" if dues else "")
                + "\n\n### 各板块现在\n\n" + table(cur)
                + "\n\n红利打分按日记录，未用款放债基，红利低波100 连跌 2 天后按信号处理。其他板块的资金去向见清单。")
        if correction:
            body = "**更正：此前本周周报发出时正式收盘数据尚未齐全，请以本封为准。**\n\n" + body
        post(f"【{'更正周报' if correction else '周报'}】{TODAY} {when}" + ("（含变化）" if chg else "") + ("（含到期复盘）" if due else ""), body, "【周报】")
        with open(RJ, "w", encoding="utf-8") as fh:
            json.dump({"week": wk, "sent": bj.strftime("%Y-%m-%d %H:%M"), "signal_date": thu,
                       "confirmed": True}, fh)
    elif changes or due:
        tt = []
        for k, lab in (("今天就做", "今天就做"), ("周五再定", "本周参考" if holiday else "周五再定"), ("提醒", "提醒"), ("数据源", "数据源")):
            ns = [n for n, _, b in changes if group_of(n, b, cur, False) == k]
            if ns:
                tt.append(f"{lab}：" + "、".join(ns))
        if due:
            tt.append("到期复盘")
        body = (chg + (f"\n\n## 到期复盘\n\n{dues}" if dues else "")
                + ("\n\n" + holiday if holiday else "" if G.get("今天就做") else "\n\n今天没有要马上做的事，定投照常等下一封周报（周四收盘后发）。")).lstrip()
        warn = "⚠ " if any((n == "国家队场景（实验）" and SCN_LV.get(b) == "重点")
                           or (n == "红利综合判断（实验）" and str(b).startswith(("突发大额", "红利流出 + 国家队", "大盘资金躲进红利", "跌透转头", "很便宜")))
                           or (n == "宽基加大 / 暂停（实验）" and str(b).startswith(("快速加大", "暂停")))
                           or (n == "宽基卖出 · 看国家队（实验）" and b in ("卖出", "买回", "预警"))
                           or (n == "轮动大顶三项（实验）" and b != "无")
                           or (n == "红利便宜灯（实验）" and b in ("亮 3 个", "亮 4 个以上")) for n, _, b in changes) else ""
        post(f"【{'要操作' if G.get('今天就做') else '提醒'}】{TODAY} {warn}" + "；".join(tt), body, ("【提醒】", "【要操作】", "【信号提醒】"))
    else:
        print("信号没有变化，不发提醒")

    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
    if due and not first:
        for r in due:
            r["done"], r["sent"] = True, TODAY
        with open(os.path.join(DATA, "reminders.json"), "w", encoding="utf-8") as f:
            json.dump(rem, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
