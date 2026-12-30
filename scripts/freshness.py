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
CLOSE_AUX = {"mkt_amt", "etf513100", "etf159687"}
CN_DAILY = CORE_DAILY | CLOSE_AUX | {"hl50", "hl50_pe", "hl50_tr", "pe_a500", "zz1000",
                         "bank", "bank_pe", "bank_tr2", "pb_below",
                         "sh510300", "sh510310", "sh510330", "sz159919",
                         "unav510300", "unav510310", "unav510330", "unav159919"}
CN_CLOSE = set(ANCHORS) | CLOSE_AUX | {"hl100", "hl100_tr", "hl50", "hl50_tr", "gold",
                                      "zz1000", "bank", "cap300", "pb_below"}

# 仅用于日期提示和检查，正式交易日与信号仍以公布的收盘数据为准。
# https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml
# https://www.sse.com.cn/disclosure/announcement/general/c/c_20261223_10841920.shtml
HOLIDAYS = {dt.date(y, m, d) for y, spans in {
    2026: [(1,1,3), (2,15,23), (4,4,6), (5,1,5), (6,19,21), (9,25,27), (10,1,7)],
    2027: [(1,1,3), (2,5,13), (4,3,5), (5,1,5), (6,9,9), (9,15,15), (10,1,7)],
}.items() for m, start, end in spans for d in range(start, end + 1)}

def is_session(day):
    return day.weekday() < 5 and day not in HOLIDAYS

# 部分指数源会把下一次开市值重复写在周末或法定休市日。
# 只过滤 A 股指数日线和估值。国债、海外、基金净值有自己的披露日历。
INDEX_DAILY = set(ANCHORS) | {"hl100", "hl100_tr", "hl100_pe", "hl50", "hl50_tr",
                             "hl50_pe", "pe300", "pe_a500", "zz1000", "bank", "bank_pe"}

def valid_day(key, day):
    if key not in INDEX_DAILY:
        return True
    try:
        return is_session(dt.date.fromisoformat(day))
    except (ValueError, TypeError):
        return False


def session_on_or_after(day):
    while not is_session(day):
        day += dt.timedelta(days=1)
    return day

def weekly_window(day):
    thu = day + dt.timedelta(days=3 - day.weekday())
    fri = thu + dt.timedelta(days=1)
    note = ""
    if not is_session(fri):
        reopen = session_on_or_after(fri)
        note = (f"{fri.month}月{fri.day}日周五休市，{reopen.month}月{reopen.day}日开市。"
                "本周清单仅供参考，请核对平台扣款安排，避免重复。")
    elif not is_session(thu):
        note = f"{thu.month}月{thu.day}日周四休市，缺少当周周四收盘信号，本周清单仅供参考。"
    return {"thursday": thu.isoformat(), "friday": fri.isoformat(), "notice": note}

def valid_score(value):
    return type(value) in (int, float) and 0 <= value <= 20

def beijing_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))

def raw_dates(data_dir, key):
    try:
        with (Path(data_dir) / "raw" / f"{key}.csv").open(encoding="utf-8") as f:
            return {r[0] for r in csv.reader(f) if r and len(r[0]) == 10 and r[0][0].isdigit()
                    and valid_day(key, r[0])}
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
    await_session = (is_session(now.date()) and now.time() >= dt.time(15, 10)
                     and target < now.date().isoformat())
    raw = {k: raw_dates(data_dir, k) for k in CORE_DAILY}
    items = {}
    dividend = _json(data_dir, "dividend.json").get("latest") or {}
    for name, (file, keys) in RULE_INPUTS.items():
        artifact = _json(data_dir, file)
        d = (artifact.get("latest") or {}).get("date")
        missing = [k for k in keys if target not in raw[k]]
        stale_inputs = [k for k in keys if (artifact.get("input_dates") or {}).get(k) != target and k not in missing]
        missing.extend(k + "未复算" for k in stale_inputs)
        if name in ("创业板轮动", "科创板轮动"):
            score = (artifact.get("plan") or {}).get("score")
            if ((artifact.get("input_dates") or {}).get("dividend_signal") != target
                    or dividend.get("date") != target or not valid_score(score)
                    or score != dividend.get("score")):
                missing.append("红利评分未复算")
        if name == "红利打分" and not valid_score(dividend.get("score")):
            missing.append("评分无效")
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
