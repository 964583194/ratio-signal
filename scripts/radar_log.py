"""Observation-only. Record what a run actually saw, separately from recomputed historical events."""
from copy import deepcopy
from statistics import mean

import radar_support as RS
import sources


def review(g, bench):
    """No change to sector(), alerts, execution or backtest rules."""
    if g.get("observing") or len(bench) < 21:
        return {}
    p, f = g["p"], g["f"]
    if not all(RS.positive(x) for x in p[-21:] + bench[-21:]) or None in f[-5:]:
        return {}
    end = len(bench) - 1
    out = {}
    # Same two-step logic as the web panel. Wait and breakout are distinct events.
    for i, j, _ in g["events"]:
        if j is None:
            out["潜伏"] = i
        elif end - j <= 41:
            high = max(p[i-4:i+1])
            g["breakout"] = {"dateIndex": j, "level": high,
                             "buffer": round(100*(p[-1]/high-1), 2), "held": p[-1] > high}
            out["启动"] = j
    if g["rank"] >= 90 and g["ratio"] > 0 and sum(x>0 for x in f[-5:]) >= 4:
        out["资金异动"] = end
    if (p[-1] > max(p[-21:-1]) and p[-1]/p[-21] > max(1, bench[-1]/bench[-21])
            and out.get("启动") != end):
        out["价格先行"] = end
    if (sum(f[-5:]) > 0 and p[-1] < mean(p[-5:])
            and p[-1]/p[-6] < min(1, bench[-1]/bench[-6])):
        out["资金流入但走弱"] = end
    return out


def follow(row, dates, bench, raw):
    """Freeze the basket at detection, never borrow another basket's historical returns."""
    if len(row["results"]) == 3 or not raw:
        return
    day = row["seen"][:10]
    # Conservative: first confirmed session strictly AFTER detection day.
    pos = next((i for i,d in enumerate(dates) if d > day), None)
    if pos is None:
        return
    if row.get("start") and row["start"] != dates[pos]:
        return
    row["start"] = dates[pos]
    for n in (5,20,60):
        if str(n) in row["results"] or pos+n >= len(dates):
            continue
        window = dates[pos:pos+n+1]
        g = RS.theme_data(raw, window, row["codes"], sources.split_ratio)
        if not all(g["complete"][1:]) or not all(RS.positive(v) for v in g["px"]):
            continue
        path = g["px"]
        ret = path[-1] - 100
        dd = min(100*(v/max(path[:i+1])-1) for i,v in enumerate(path))
        row["results"][str(n)] = {"date":window[-1], "return":round(ret,2),
            "excess":round(ret - 100*(bench[pos+n]/bench[pos]-1),2), "drawdown":round(dd,2)}


def advance(previous, groups, codes, dates, bench, raw, now):
    """Bootstrap, repeated builds, backfills and new signals remain distinguishable."""
    rows = deepcopy(previous or [])
    today = dates[-1]
    stamp = now.strftime("%Y-%m-%d %H:%M")
    prior = {(x["name"],x["type"]):x for x in rows}
    for name, g in groups.items():
        flags = review(g, bench)
        g["notes"] = [k for k in flags if k in ("价格先行","资金流入但走弱")]
        for kind, index in flags.items():
            last = prior.get((name,kind))
            if last and (last["date"] == dates[index] or
                         (kind not in ("潜伏","启动") and last["through"] in dates[-2:])):
                last["through"] = today
                continue
            # A newly loaded historical breakout must never be counted as a live call.
            rows.append(dict(name=name,type=kind,date=dates[index],seen=stamp,through=today,
                             replay=previous is None or dates[index]!=today,
                             codes=sorted(set(codes[name])),results={}))
    for row in rows:
        follow(row, dates, bench, raw)
    return rows
