"""
红利低波抄底信号（实验，只提醒，不改下单清单）：写入 data/dip.json。

来历（2026-12-09）：小红书一个"红利低波抄底系统"（跌破一年高点 10% + 止跌 K 线 + 买 7 成），
拿红利低波100 的数据验了一遍，再叠加自己的红利评分，定下这套实验版：

- 触发：红利低波100 收盘 ≤ 近 252 个交易日最高收盘 × 0.91（跌 9% 比原帖的 10% 容错更好，质量不降）。
- 买点：触发区内第一根"止跌阳线"（指数没有开盘价，用收盘比昨天高近似），且当天红利评分 ≥ 9，当天收盘买（虚拟单 7 成仓）。
  触发解除（涨回线以上）后重新待命；持有期间不理新信号。
- 卖点：持有后红利评分跌回 ≤ 9 全卖（进出同一把尺子：评分 ≥9 算便宜、跌回 9 以下就是便宜消失了）。
- 只用当天及之前的数据（没有未来函数）。这里的"持有中"是按规则算的虚拟单，不是你的真实持仓。

回测（2018-05 起，评分从这天才有）：11 笔全胜，年化约 +6%、最大回撤约 −6%（7 成仓口径）；
但样本只有 11 笔，且评分本身是在这段历史上打磨的（主场优势），成绩要打折看；
2018 年之前没有评分、验不了，慢熊 / 股灾里这类"跌够就买"胜率只有约五成（2010–2018 指数口径）。
定位和低点波段雷达一样：当"闹钟"——信号响了说明真便宜，可以把本来就要买红利的钱提前买；
独立波段跑不赢拿着不动（同期全仓持有年化约 +7.7%、回撤 −21%），卖出仍按红利打分主规则。
"""
import json
import os

import sources as S
from value import ROOT, now_str

WIN = 252        # 一年高点窗口（交易日）
DROP = 0.09      # 跌幅触发线
BUY_SCORE = 9    # 买入评分门槛
SELL_SCORE = 9   # 评分跌回这条线全卖
POS = 0.7        # 虚拟单仓位（回测口径，现金不计息）


def _scan(days, P, TR, score):
    """逐日跑规则（days 为有评分的交易日，P/TR 已按 days 对齐，P 另带完整历史算 252 日高点）。
    返回 (当前状态字典, 历史交易列表, 账户口径年化/回撤)。"""
    full = sorted(P)                       # 完整价格历史的日期
    fidx = {d: i for i, d in enumerate(full)}
    trades, hold, buy_i, armed = [], False, None, True
    cash, shares = 1.0, 0.0
    eq = []
    last_ev = None                          # (日期, "买"/"卖")
    for i, d in enumerate(days):
        s = score.get(d)
        fi = fidx[d]
        w = [P[x] for x in full[max(0, fi - WIN + 1): fi + 1]]
        trig = len(w) >= 60 and P[d] <= (1 - DROP) * max(w)
        if hold and s is not None and s <= SELL_SCORE:
            cash += shares * TR[i]
            trades.append({"buy": days[buy_i], "sell": d, "ret": TR[i] / TR[buy_i] - 1, "days": i - buy_i})
            hold, shares, buy_i = False, 0.0, None
            last_ev = (d, "卖")
        if not trig:
            armed = True
        elif armed and not hold and i > 0 and P[d] > P[days[i - 1]] and s is not None and s >= BUY_SCORE:
            buy_i = i
            shares = cash * POS / TR[i]
            cash *= 1 - POS
            hold = True
            armed = False
            last_ev = (d, "买")
        eq.append(cash + shares * TR[i])
    peak, mdd = eq[0], 0.0
    for e in eq:
        peak = max(peak, e)
        mdd = min(mdd, e / peak - 1)
    yrs = len(days) / 244
    bt = {"tot": eq[-1] - 1, "ann": eq[-1] ** (1 / yrs) - 1, "mdd": mdd}
    # 当前状态
    d = days[-1]
    fi = fidx[d]
    w = [P[x] for x in full[max(0, fi - WIN + 1): fi + 1]]
    hi = max(w)
    cur = {"date": d, "price": P[d], "hi": hi, "dd": P[d] / hi - 1, "score": score.get(d),
           "in_zone": P[d] <= (1 - DROP) * hi, "need": P[d] / ((1 - DROP) * hi) - 1}
    pending = None
    if last_ev and last_ev[0] == d:
        pending = last_ev[1]
    if hold:
        cur["status"] = "持有中（虚拟单）"
        cur["open"] = {"buy": days[buy_i], "ret": TR[-1] / TR[buy_i] - 1, "days": len(days) - 1 - buy_i}
    elif pending == "买":
        cur["status"] = "买点（今天触发）"
    elif pending == "卖":
        cur["status"] = "卖点（今天触发）"
    elif cur["in_zone"]:
        cur["status"] = "已触发，等止跌阳线 / 评分"
    else:
        cur["status"] = "观望"
    cur["pending"] = pending
    return cur, trades, bt


def run():
    pc = S.load_cache("hl100")
    tc = S.load_cache("hl100_tr")
    P = {d: float(v) for d, v in pc.items() if v and float(v) > 0}
    TRm = {d: float(v) for d, v in tc.items() if v and float(v) > 0}
    with open(os.path.join(ROOT, "data", "dividend.json"), encoding="utf-8") as fh:
        div = json.load(fh)
    score = {r[0]: r[1] for r in div["series"]}
    days = sorted(d for d in score if d in P and d in TRm)
    TR = [TRm[d] for d in days]
    cur, trades, bt = _scan(days, P, TR, score)
    rs = [t["ret"] for t in trades]
    hist = ({"n": len(rs), "win": round(sum(1 for x in rs if x > 0) / len(rs) * 100),
             "avg": round(sum(rs) / len(rs) * 100, 1), "worst": round(min(rs) * 100, 1),
             "days": round(sum(t["days"] for t in trades) / len(trades))} if rs else None)
    res = {"updated": now_str(), "date": cur["date"],
           "rule": f"收盘比近 {WIN} 日最高收盘跌 ≥{DROP:.0%} + 止跌阳线（收盘比昨天高）+ 红利评分 ≥{BUY_SCORE} → 买；评分跌回 ≤{SELL_SCORE} → 卖",
           "status": cur["status"], "pending": cur["pending"],
           "price": round(cur["price"], 2), "hi": round(cur["hi"], 2), "dd": round(cur["dd"] * 100, 1),
           "need": round(cur["need"] * 100, 1), "in_zone": cur["in_zone"], "score": cur["score"],
           "first": days[0], "hist": hist,
           "bt": {"ann": round(bt["ann"] * 100, 1), "mdd": round(bt["mdd"] * 100, 1), "tot": round(bt["tot"] * 100, 1)},
           "last": [{"buy": t["buy"], "sell": t["sell"], "ret": round(t["ret"] * 100, 1), "days": t["days"]} for t in trades[-6:]]}
    if cur.get("open"):
        o = cur["open"]
        res["open"] = {"buy": o["buy"], "ret": round(o["ret"] * 100, 1), "days": o["days"]}
    with open(os.path.join(ROOT, "data", "dip.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    print(f"红利低波抄底（实验）：{res['status']}，现价 {res['price']}，比一年高点 {res['dd']}%，评分 {res['score']}")
    return res


if __name__ == "__main__":
    run()
