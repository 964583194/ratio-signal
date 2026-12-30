"""Build the optional ETF observation panel from existing public caches only."""
import json
import math
import os
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_COVERAGE = 0.85
KEYS = ("flow", "size", "price", "stock")
KINDS = ("行业", "宽基", "红利")


def positive(x):
    return finite(x) and x > 0


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def check_codes(group):
    codes = group.get("codes")
    if not isinstance(codes, list) or not codes or not all(isinstance(x, str) and x for x in codes):
        raise ValueError("样本代码缺失或格式异常")
    return list(dict.fromkeys(codes))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def calendar(data, benchmark):
    rows = benchmark["series"]
    dates = [r[0] for r in rows if r[0] >= data["since"]]
    if not dates or dates != sorted(set(dates)):
        raise ValueError("沪深300交易日为空、乱序或重复")
    for day in dates:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("无效的日期格式")
    close = {r[0]: r[-1] for r in rows if len(r) >= 5 or (len(r) == 2 and benchmark.get("index_only"))}
    if not all(positive(close.get(d)) for d in dates):
        raise ValueError("基准收盘缺数")
    return dates, close


def fixed_series(codes, dates, raw, split_ratio):
    """Keep identical constituents. Missing group days break flows and lines."""
    sh, nav = raw["shares"], raw["nav"]
    buckets = {key: [] for key in KEYS}
    base, last = {}, {}
    adjust = dict.fromkeys(codes, 1.0)
    previous_valid = False
    for day in dates:
        quotes = {}
        # Track each fund independently, including days another fund is absent.
        for code in codes:
            units, value = sh.get(code, {}).get(day), nav.get(code, {}).get(day)
            if not positive(units) or not positive(value):
                continue
            ratio = 1.0
            if code in last:
                old_units, old_value = last[code]
                ratio = split_ratio(old_units, units, old_value, value)
                if not positive(ratio):
                    raise ValueError("无效折算系数")
                adjust[code] *= ratio
            quotes[code] = (units, value, ratio)
        if len(quotes) != len(codes):
            for a in buckets.values():
                a.append(None)
            previous_valid = False
        else:
            if not base:
                base = {c: (q[0], q[1], adjust[c]) for c, q in quotes.items()}
                initial = sum(a * b for a, b, _ in base.values())
            size = price = stock = net = 0.0
            for c, (units, value, ratio) in quotes.items():
                u0, v0, adj0 = base[c]
                factor = adjust[c] / adj0
                size += units * value
                price += u0 * value / factor
                stock += units * factor * v0
                if previous_valid:
                    net += (units - last[c][0] / ratio) * value
            buckets["flow"].append(round(net / 1e8, 4) if previous_valid else None)
            buckets["size"].append(round(size / 1e8, 4))
            buckets["price"].append(round(100 * price / initial, 4))
            buckets["stock"].append(round(100 * stock / initial, 4))
            previous_valid = True
        # Never infer a split from observations months apart. A fund that did
        # report on both days can still be adjusted while another fund is missing.
        last = {c: q[:2] for c, q in quotes.items()}
    return {"codes": codes, **buckets}


def snapshot(data, raw, benchmark, split_ratio):
    dates, close = calendar(data, benchmark)
    groups = {}
    for name, group in data["series"]["g"].items():
        if group.get("kind") == "行业":
            groups[name] = fixed_series(check_codes(group), dates, raw, split_ratio)
    if not groups:
        raise ValueError("无行业 ETF 样本")
    counts = [sum(g["flow"][i] is not None for g in groups.values()) for i in range(len(dates))]
    cutoff = next((i for i in reversed(range(len(dates)))
                   if counts[i] >= MIN_COVERAGE * len(groups)), None)
    if cutoff is None:
        raise ValueError("所有日期完整率均低于 85%，保留旧快照")
    for g in groups.values():
        for k in KEYS:
            g[k] = g[k][:cutoff+1]
    return {
        "schema": 2, "updated": data.get("updated"), "date": dates[cutoff],
        "latest": dates[-1], "coverage": counts[cutoff], "total": len(groups),
        "latestCoverage": counts[-1], "dates": dates[:cutoff+1],
        "benchmark": [close[d] for d in dates[:cutoff+1]], "groups": groups,
    }


def history(data, raw, benchmark, through, split_ratio):
    """Keep the existing overview series separate. Never join mismatched windows."""
    days = data["series"]["dates"]
    dates, close = calendar(data, benchmark)
    use = [d for d in days if d <= through]
    if not use or use != [d for d in dates if use[0] <= d <= use[-1]] or days[:len(use)] != use:
        raise ValueError("资金总览历史与交易日历不符")
    groups = {}
    for name, g in data["series"]["g"].items():
        if g.get("kind") not in KINDS or not g.get("codes"):
            continue
        if any(len(g.get(k, [])) != len(days) for k in ("f", "s", "p", "complete")):
            raise ValueError("历史数组长度不一致")
        codes = check_codes(g)
        count = len(use)
        if (not all(type(x) is bool for x in g["complete"][:count])
                or any(x is not None and not finite(x)
                       for k in ("f", "s", "p") for x in g[k][:count])):
            raise ValueError("历史数据格式异常")
        # A fixed, continuously disclosed subset is used only for the two share plots.
        stable = [c for c in codes if all(
            positive(raw[key].get(c, {}).get(d)) for key in ("shares", "nav") for d in use)]
        stock = fixed_series(stable, use, raw, split_ratio)["stock"] if stable else [None]*len(use)
        groups[name] = {
            "kind": g["kind"], "codes": codes, "shareCodes": stable, "stock": stock,
            "flow": [f if ok is True else None for f, ok in zip(g["f"][:count], g["complete"])],
            "size": g["s"][:count],
            "price": [p if positive(p) and (i == 0 or g["complete"][i]) else None
                      for i, p in enumerate(g["p"][:count])]
        }
    return {"dates": use, "benchmark": [close[d] for d in use], "groups": groups}


def previous(path):
    if not path.exists():
        return {}
    try:
        old = read_json(path)
        if (old.get("schema") in (1, 2) and old["date"] == old["dates"][-1]
                and isinstance(old["groups"], dict)
                and isinstance(old["coverage"], int)):
            return old
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        pass
    return {}


def publish(payload, path):
    old = previous(path)
    if old:
        if old["date"] > payload["date"] or old.get("latest", "") > payload["latest"]:
            raise ValueError("观察日倒退，保留原文件")
        if old["date"] == payload["date"] and old["coverage"] > payload["coverage"]:
            raise ValueError("同日有效板块减少，保留原文件")
        if len(old.get("groups", {})) > payload["total"] / MIN_COVERAGE:
            raise ValueError("分组数量异常减少，保留原文件")
        if old["dates"][0] < payload["dates"][0] and len(payload["dates"]) < len(old["dates"]) * MIN_COVERAGE:
            raise ValueError("交易日历明显缩短，保留原文件")
        if payload == old:
            return
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(encoded)
            tmp.flush()
            os.fsync(tmp.fileno())
        tmp_path.chmod(0o644)
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def build(data, raw=None, root=ROOT, adjust=None):
    if adjust is None:
        from sources import split_ratio as adjust
    folder = Path(root) / "data"
    if raw is None:
        raw = read_json(folder / "raw/sec_etf.json")
    import radar_support as rs
    benchmark = {"series": list(rs.benchmark(folder).items()), "index_only": True}
    payload = snapshot(data, raw, benchmark, adjust)
    # The secondary archive is optional on initial installations.
    file = folder / "flow_observe.json"
    old = previous(file).get("history")
    if not (isinstance(old, dict) and old.get("dates") and old.get("groups")
            and old["dates"][-1] <= payload["date"]):
        old = None
    try:
        payload["history"] = history(data, raw, benchmark, payload["date"], adjust)
        if not payload["history"]["groups"]:
            raise ValueError("总览历史为空")
        if old and (old["dates"][-1] > payload["history"]["dates"][-1]
                    or len(old["groups"]) * MIN_COVERAGE > len(payload["history"]["groups"])):
            raise ValueError("历史日期倒退或板块骤减")
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError, AttributeError) as error:
        print("::warning::板块资金观察的总览历史待补齐", error)
        payload.pop("history", None)
        if old:
            payload["history"] = old
    publish(payload, file)
    if payload["date"] != payload["latest"]:
        print("::warning::最新行业 ETF 数据不足 85%，沿用可用日", payload["date"])
    print("板块资金观察", payload["date"], f"{payload['coverage']}/{payload['total']}",
          "最新交易日", payload["latest"], payload["latestCoverage"])
    return payload


if __name__ == "__main__":
    build(read_json(ROOT / "data/secflow.json"))
