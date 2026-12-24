"""Actual input/market dates; no estimate is promoted to a confirmed signal."""
import csv
import datetime as dt
import json
from pathlib import Path

ANCHORS = ("hs300", "cyb50", "kc50", "a500")
# These daily inputs directly feed formal rules. PE/interest rates must not be
# silently carried forward as a new confirmed signal; data disclosure may lag.
RULE_INPUTS = {
    "创业板轮动": ("ratio.json", ("cyb50", "hl100", "hl100_tr", "hl100_pe", "cn10y")),
    "科创板轮动": ("kc.json", ("kc50", "hl100", "hl100_tr", "hl100_pe", "cn10y", "cyb50")),
    "红利打分": ("dividend.json", ("hl100", "hl100_pe", "hl100_tr", "cn10y", "cyb50")),
    "A500 / 沪深300": ("a500.json", ("a500", "hs300", "pe300", "cn10y")),
    "黄金": ("gold.json", ("gold",)),
}
CORE_DAILY = set(ANCHORS).union(*(set(v[1]) for v in RULE_INPUTS.values()))
# Domestic auxiliary data have their own date/historical input. A normal
# disclosure delay does not block the full weekly plan unless listed above.
CN_DAILY = CORE_DAILY | {"hl50", "hl50_pe", "hl50_tr", "pe_a500", "zz1000",
                         "bank", "bank_pe", "bank_tr2", "pb_below", "mkt_amt",
                         "sh510300", "sh510310", "sh510330", "sz159919",
                         "unav510300", "unav510310", "unav510330", "unav159919"}
CN_CLOSE = set(ANCHORS) | {"hl100", "hl100_tr", "hl50", "hl50_tr", "gold", "zz1000", "bank"}

def beijing_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))

def raw_dates(data_dir, key):
    try:
        with (Path(data_dir) / "raw" / f"{key}.csv").open(encoding="utf-8") as f:
            return {r[0] for r in csv.reader(f) if r and len(r[0]) == 10 and r[0][0].isdigit()}
    except OSError:
        return set()

def market_dates(data_dir, now=None):
    now = now or beijing_now()
    today = now.date().isoformat()
    return sorted({d for k in ANCHORS for d in raw_dates(data_dir, k)
                   if d < today or d == today and now.time() >= dt.time(15, 10)})

def last_market(data_dir, now=None):
    return max(market_dates(data_dir, now), default="")

def _json(data_dir, file):
    try:
        return json.loads((Path(data_dir) / file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def input_dates(data_dir, keys, signal_date):
    return {k: max((d for d in raw_dates(data_dir, k) if d <= signal_date), default=None)
            for k in keys}


def readiness(data_dir, target=None, now=None):
    now = now or beijing_now()
    target = last_market(data_dir, now) if target is None else target
    await_session = (now.weekday() < 5 and now.time() >= dt.time(15, 10)
                     and target < now.date().isoformat())
    raw = {k: raw_dates(data_dir, k) for k in CORE_DAILY}
    items = {}
    for name, (file, keys) in RULE_INPUTS.items():
        artifact = _json(data_dir, file)
        d = (artifact.get("latest") or {}).get("date")
        missing = [k for k in keys if target not in raw[k]]
        stale_inputs = [k for k in keys if (artifact.get("input_dates") or {}).get(k) != target and k not in missing]
        missing.extend(k + "未复算" for k in stale_inputs)
        if name in ("创业板轮动", "科创板轮动"):
            if (artifact.get("input_dates") or {}).get("dividend_signal") != target:
                missing.append("红利评分未复算")
        if name == "A500 / 沪深300":
            # The independent broad-market output and the existing overheat
            # gate must also correspond to the same session.
            for extra in ("hs300.json", "overall.json", "temp.json", "topsig.json"):
                v = _json(data_dir, extra)
                if ((v.get("latest") or {}).get("date") or v.get("date")) != target:
                    missing.append(extra)
                elif extra == "hs300.json" and any((v.get("input_dates") or {}).get(k) != target for k in ("hs300", "pe300", "cn10y")):
                    missing.append("沪深300估值未复算")
        items[name] = {"date": d, "ready": bool(target and d == target and not missing),
                       "missing": missing}
    dates = [v["date"] for v in items.values()]
    return {"target": target, "date": min(dates) if all(dates) else None,
            "await_session": await_session,
            "ready": bool(target and not await_session and all(v["ready"] for v in items.values())), "items": items}

def missing_text(readiness_result):
    waiting = "本日交易日尚未确认（或休市）；" if readiness_result.get("await_session") else ""
    return waiting + "、".join(f"{k}（{v['date'] or '无数据'}"
                   + ("；缺 " + "、".join(v["missing"]) if v["missing"] else "") + "）"
                   for k,v in readiness_result["items"].items() if not v["ready"])
