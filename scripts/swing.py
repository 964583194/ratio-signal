"""
低点波段雷达（实验，只提醒，不改下单清单）：写入 data/swing.json。

统一规则（2026-12-02 用 43 个品种回测，不给品种单独调参）：
- 低点：收盘价比近一年（250 个交易日）最高点已跌 ≥ 该品种自己的年化波动（近 750 个交易日、至少 250 天）× 1，
  且收盘价在年线（250 日均线）下方。银行约 −16%、红利低波约 −15%、纳指约 −22%。
- 信号出现后的下一个交易日收盘买；卖：涨回"触发那天的价格和近一年高点的中间"；最长拿 250 个交易日；
  卖出后 20 个交易日内不再买。
- 只用当天及之前的数据（没有未来函数）。
- 这里的"持有中"是按规则算的虚拟单，不是你的真实持仓。

回测结论（见《待办与复盘》一点七）：银行最一致（27 个参数格全为正、独立行情只有 4~6 段），纳指、红利偏弱，
沪深300 / A500 / 创业板 / 科创左侧买会被套，黄金、债券不做。所以只给银行、红利低波100、纳指100 发提醒，
其余品种只在页面上列状态、不提醒。
"""
import datetime as dt
import json
import math
import os

import sources as S
from value import ROOT, now_str

WARM = 250       # 至少 250 个交易日才有一年高点 / 年线
SW = 750         # 波动取近 750 个交易日（至少 250）
TH = 1.0         # 跌幅 ≥ 1 倍自己的年化波动
TMAX = 250       # 最长拿多久
COOL = 20        # 卖出后多少个交易日内不再买
COST = 0.0015    # 单边成本（回测用，申购费 + 赎回费 + 滑点的粗估）

# (名字, 数据缓存键, 证据, 说明, 是否发提醒)
ASSETS = [
    ("中证银行", "bank", "有参考", "回测最一致：2016 起每次买入后平均约 +10%、八成赚，但独立行情只有 4~6 段，所以只算实验", True),
    ("红利低波100", "hl100", "偏弱", "方向对但次数少，统计上分不出和随便哪天买的差别；红利主线仍按红利打分", True),
    ("纳指100", "ndx", "偏弱", "方向对但次数少；纳指不占组合比例，单独小额定投", True),
    ("沪深300", "hs300", "没有", "回测里左侧买会被套（2008 年最深 −59%），加止损更差；大盘用见底灯 / 底部区的规则", False),
    ("创业板50", "cyb50", "没有", "左侧买会被套；成长用轮动规则", False),
    ("科创50", "kc50", "没有", "左侧买会被套；成长用轮动规则", False),
    ("黄金", "gold", "不做", "回测里不比随机强；黄金暂不给建议", False),
]


def _scan(dates, P):
    """逐日跑规则，返回 (当前状态字典, 历史交易列表)。signal 用 j=i-1 的收盘，当天 i 收盘成交。"""
    n = len(P)
    if n < WARM + 50:
        return None, []
    hi = [None] * n
    ma = [None] * n
    sig = [None] * n
    r = [None] + [P[i] / P[i - 1] - 1 for i in range(1, n)]
    for j in range(WARM - 1, n):
        w = P[j - WARM + 1: j + 1]
        hi[j] = max(w)
        ma[j] = sum(w) / WARM
        rs = r[max(1, j - SW + 1): j + 1]
        if len(rs) >= WARM:
            m = sum(rs) / len(rs)
            sig[j] = math.sqrt(sum((x - m) ** 2 for x in rs) / (len(rs) - 1)) * math.sqrt(250)

    def low(j):      # j 日收盘是不是"低点"
        return sig[j] is not None and hi[j] is not None and P[j] / hi[j] - 1 <= -TH * sig[j] and P[j] < ma[j]

    trades, hold, last_exit, ei, ep, tgt = [], False, -999, 0, 0.0, 0.0
    for i in range(WARM, n):
        j = i - 1
        if not hold:
            if low(j) and i - last_exit > COOL:
                hold, ei, ep = True, i, P[i]
                tgt = P[j] + 0.5 * (hi[j] - P[j])
        else:
            if P[j] >= tgt or i - ei >= TMAX:
                hold, last_exit = False, i
                seg = P[ei: i + 1]
                trades.append({"buy": dates[ei], "sell": dates[i], "ret": P[i] / ep - 1 - 2 * COST, "days": i - ei,
                               "mae": min(seg) / ep - 1, "why": "到目标" if P[j] >= tgt else "满 250 天"})
    # 今天收盘后的信号（明天收盘成交）
    j = n - 1
    pending, status = None, "观望"
    if hold:
        status = "持有中"
        if P[j] >= tgt:
            pending, status = "卖", "该卖（涨回中间）"
        elif n - ei >= TMAX:
            pending, status = "卖", "该卖（满 250 天）"
    elif low(j) and n - last_exit > COOL:
        pending, status = "买", "低点区（今天触发）"
    elif low(j):
        status = "低点区（卖出后冷却中）"
    cur = {"status": status, "pending": pending, "price": P[j], "hi": hi[j], "ma": ma[j], "sig": sig[j],
           "trig": hi[j] * (1 - TH * sig[j]) if sig[j] is not None else None}
    if hold:
        cur["open"] = {"buy": dates[ei], "buy_px": ep, "ret": P[j] / ep - 1, "days": n - 1 - ei, "target": tgt,
                       "to_target": tgt / P[j] - 1, "left": TMAX - (n - ei)}
    return cur, trades


def _hist(trades):
    if not trades:
        return None
    rs = [t["ret"] for t in trades]
    return {"n": len(rs), "avg": sum(rs) / len(rs), "win": sum(1 for x in rs if x > 0) / len(rs),
            "worst": min(t["mae"] for t in trades), "days": sum(t["days"] for t in trades) / len(rs)}


def run():
    out = []
    for name, key, ev, note, alert in ASSETS:
        try:
            c = S.load_cache(key)
            ds = sorted(d for d, v in c.items() if v and float(v) > 0)
            P = [float(c[d]) for d in ds]
            cur, trades = _scan(ds, P)
        except Exception as e:  # noqa: BLE001
            print(f"波段雷达 {name} 失败：{e}")
            continue
        if not cur:
            continue
        h = _hist(trades)
        row = {"name": name, "ev": ev, "note": note, "alert": alert, "date": ds[-1],
               "price": round(cur["price"], 2), "hi": round(cur["hi"], 2), "ma": round(cur["ma"], 2),
               "sig": round(cur["sig"] * 100, 1), "trig": round(cur["trig"], 2),
               "dd": round((cur["price"] / cur["hi"] - 1) * 100, 1),
               "need": round((cur["price"] / cur["trig"] - 1) * 100, 1),     # 还要再跌多少触发（≤0 表示已在线下）
               "below_ma": round((cur["price"] / cur["ma"] - 1) * 100, 1),
               "status": cur["status"], "pending": cur["pending"],
               "first": ds[WARM],
               "hist": ({"n": h["n"], "avg": round(h["avg"] * 100, 1), "win": round(h["win"] * 100), "worst": round(h["worst"] * 100),
                         "days": round(h["days"])} if h else None),
               "last": [{"buy": t["buy"], "sell": t["sell"], "ret": round(t["ret"] * 100, 1), "days": t["days"], "mae": round(t["mae"] * 100)}
                        for t in trades[-4:]]}
        if cur.get("open"):
            o = cur["open"]
            row["open"] = {"buy": o["buy"], "buy_px": round(o["buy_px"], 2), "ret": round(o["ret"] * 100, 1), "days": o["days"],
                           "target": round(o["target"], 2), "to_target": round(o["to_target"] * 100, 1), "left": o["left"]}
        out.append(row)
    res = {"updated": now_str(), "date": max((x["date"] for x in out), default=""), "rule": f"比近一年高点跌 ≥{TH:g} 倍自己的年化波动 + 在年线下方 → 下一个交易日收盘买；涨回「触发价和一年高点的中间」或满 {TMAX} 个交易日卖",
           "assets": out}
    with open(os.path.join(ROOT, "data", "swing.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    for a in out:
        print(f"波段雷达 {a['name']}：{a['status']}，现价 {a['price']}，触发价 {a['trig']}（还差 {a['need']}%）")
    return res


if __name__ == "__main__":
    run()
