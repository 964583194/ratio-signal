"""行业 ETF 资金（实验，只作参考，不改任何买卖）：钱最近流到哪个板块

上交所、深交所每天的 ETF 份额里，按名字把行业 ETF 分组（半导体、机器人、航天军工、人工智能……），
每组取份额最大的几只（覆盖大部分规模），份额变化 × 当天净值 = 净申购。
相对值：净申购 ÷ 这一组 ETF 的规模（%），不同板块大小不一样也能比。
缓存 data/raw/sec_etf.json；历史从 2025-06 起，每次更新补一批（上交所慢慢抓，免得被封）。
"""
import bisect
import datetime as dt
import json
import os
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import sources as S
import radar_support as RS
from divflow import _sse, _sse_ak, _timed, _szse_backup, nav_hist

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "raw", "sec_etf.json")
OUT = os.path.join(ROOT, "data", "secflow.json")
with open(os.path.join(ROOT, "data", "secflow_verified_groups.json"), encoding="utf-8") as fh:
    VERIFIED_GROUPS = json.load(fh)
SINCE = "2025-06-02"
PER_RUN, TOP = int(os.environ.get("SEC_PER_RUN", 40)), 10   # 2026-12-02 每组取份额最大的 5 只改 10 只（拆分后小 ETF 没算进规模）；份额 <0.5 亿份的不算
SKIP = ("标普", "海外", "美国", "印度", "德国", "法国", "沙特", "东南亚",
        "债", "货币", "现金", "短融", "豆粕", "能源化工", "有色金属期货")
GROUPS = [  # 先匹配到的算（顺序有讲究：港股最先，"港股通红利"算港股不算红利；行业在宽基前，"创业板人工智能"算人工智能；机器人在人工智能前，半导体在电子前）
    ("恒生科技", ("恒生科", "恒生互联", "港股科技", "港股通科", "港股互联", "港股通互联", "互联港股", "互联香港", "香港互联", "香港科技",
                  "科技恒生", "科技港股", "中概互联", "中国互联", "港股通信息", "港股信息", "信息港股", "香港信息", "港股技术")),   # 上交所给的是简称（恒生科TH、科技港股…），都要认出来
    # 2026-11-30 把原来的"港股其他"拆开（医药、红利、券商涨跌各走各的）；只是换分组，已存的份额不用重抓
    ("港股医药", ("港股创新药", "港股通创新药", "恒生医疗", "港股医疗", "港股通医疗", "香港医药", "港股医药", "港股通医药", "恒生医药", "恒生生物", "港股生物", "港股新药", "港股创新", "恒生创新药", "香港创新药", "港股药", "生科", "恒生新药", "港药", "通药", "香港医疗", "港股通生物", "HK创新药", "HK医药", "创新药HK", "港创新药", "港生物")),
    ("港股红利", ("港股红利", "港股通红利", "香港红利", "港股高股息", "港股通高股息", "恒生红利", "恒生高股息", "红利港股", "港股央企红利", "港股通央企红利", "红利恒生", "红利香港", "恒生股息", "港股股息", "香港股息", "港股通股息")),
    ("港股金融", ("香港证券", "港股证券", "港股通证券", "港股非银", "港股通非银", "香港金融", "港股金融", "港股通金融", "恒生金融", "香港银行", "港股银行", "H股金融", "香港非银", "港股券商")),
    ("港股其他", ("港股", "恒生", "香港", "H股", "中概", "HK")),       # 剩下的：恒生指数、国企指数、港股通 50 / 100、港股消费、港股汽车等
    ("红利低波", ("红利低波", "低波红利", "红利低波动")),   # 2026-12-02 从红利里拆出（对应红利打分用的红利低波100 / 50）；kind 仍是"红利"
    ("红利", ("红利",)),
    # 2026-12-01 行业改成申万一级的叫法（ETF 按名字归到最接近的一级行业；"消费"类宽主题 ETF 没法归，单列"大消费"）
    ("机器人", ("机器人",)),     # 2026-12-17 从机械设备里拆出单列（用户要求）；下面合并成「机械设备（含机器人）」+机器人单列
    ("机械设备", ("工程机械", "机床")),
    ("半导体", ("半导体", "半导", "芯片", "集成电路")),   # 2026-12-24 上交所简称改名 UC半导体→半导设备/半导材料，原关键词匹配不上、份额没存,     # 2026-12-02 从电子里拆出
    ("电子", ("电子", "智能硬件", "面板", "显示")),
    ("商业航天", ("商业航天", "卫星", "太空", "火箭")),     # 2026-12-02 从国防军工里单独拿出来（卫星 ETF 走势、资金和军工各走各的）；"航空航天ETF"仍算国防军工
    ("国防军工", ("军工", "国防", "航天", "航空", "卫星", "低空", "通航")),
    ("软件服务", ("软件", "信创", "信息技术", "信息安全", "网络安全")),     # 2026-12-02 从计算机里拆出（软件 / 信创 / 安全）；人工智能、算力、云计算、大数据仍在计算机
    ("金融科技", ("金融科技",)),      # 2026-12-02 计算机再拆：金融科技单列（金融和 IT 交叉，不归哪边）
    ("人工智能", ("人工智能", "AI", "算力")),   # 人工智能 + 算力合在一起（算力是 AI 的基础设施，单独只有约 89 亿份）
    ("计算机", ("大数据", "云计算", "数据", "计算机", "TMT")),   # 剩下的：云计算、大数据、计算机 ETF、TMT 都很小，合在一起
    ("CPO", ("CPO", "光模块")),     # 2026-12-17 概念细拆：从通信里拆出单列，下面合并成「通信（含CPO）」；PCB/MLCC/物理AI/算力租赁/脑机接口/CRO 无对应 ETF，不硬凑，只在东财主力口径单列
    ("通信", ("通信", "5G", "物联网")),
    ("券商", ("证券", "券商", "非银")),          # 2026-12-02 非银金融拆成券商、保险
    ("保险", ("保险",)),
    ("银行", ("银行",)),
    ("美容护理", ("美容", "医美", "化妆")),
    ("创新药", ("创新药", "新药")),          # 2026-12-02 从医药生物里拆出（港股创新药仍在港股医药）
    ("医药生物", ("医药", "医疗", "创新药", "生物", "中药", "疫苗", "健康")),
    ("汽车", ("汽车", "智能车", "车")),
    ("电力设备", ("电网", "光伏", "新能源", "储能", "电池", "锂", "碳中和", "风电")),
    ("食品饮料", ("食品", "酒", "饮料")),
    ("家用电器", ("家电",)),
    ("社会服务", ("旅游", "教育")),
    ("大消费", ("消费",)),
    ("黄金股", ("黄金股",)),           # 2026-12-02 从有色金属里单独拿出来（金矿股和工业金属走势、资金各走各的）；在黄金、有色前面
    ("有色金属", ("有色", "稀土", "矿业", "金属", "资源")),
    # 海外（QDII，常限购，资金进出会失真），2026-11-30 加；标普、德国、法国等其他海外仍不算
    ("纳指", ("纳指", "纳斯达克")),   # 513100、159941、513300 等
    ("日经", ("日经", "日本", "东证ETF")),   # 513520、513880、513000、513800 等
    ("亚太", ("亚太",)),               # 159687 南方亚太精选
    ("黄金", ("黄金", "上海金", "金ETF")),     # 实物黄金 ETF（518880、159934 等），2026-11-29 加
    ("煤炭", ("煤炭",)),
    ("钢铁", ("钢铁",)),
    ("基础化工", ("化工",)),
    ("建筑材料", ("建材",)),
    ("石油石化", ("石油", "油气")),
    ("公用事业", ("电力", "公用", "核电")),
    ("金融地产", ("金融地产",)),
    ("房地产", ("地产", "房地产")),
    ("建筑装饰", ("基建", "建筑")),
    ("交通运输", ("物流", "航运", "交运", "港口", "快递")),
    ("环保", ("环保",)),
    ("传媒", ("传媒", "游戏", "动漫", "影视")),
    ("农林牧渔", ("农业", "养殖", "畜牧", "粮食")),
    # 宽基（国家队常买的那几类），放最后
    ("A500", ("A500",)),
    ("A50", ("A50",)),                      # 中证A50（不是上证50）
    ("科创创业", ("科创创业", "双创")),     # 2026-12-02 从创业板里拆出（科创创业50 同时含科创板和创业板）
    ("科创100", ("科创100", "科创板100")),
    ("科创50", ("科创50", "科创板50")),
    ("创业板", ("创业板", "创50", "创业")),
    ("沪深300", ("沪深300", "300ETF")),
    ("中证1000", ("中证1000", "1000ETF")),
    ("中证500", ("中证500", "500ETF", "500增强")),   # 2026-12-24 深交所简称改名 中证500增强ETF→500增强ETF博时,
    ("上证50", ("上证50",)),
]
CONCEPTS = {"CPO": "BK1128", "PCB": "BK0877", "MLCC": "BK0890", "物理AI": "BK1793",
            "算力租赁": "BK1792", "脑机接口": "BK0706", "CRO": "BK0899"}   # 2026-12-17 无对应 ETF 的概念细分，东财主力口径（编号已核实），只进板块进出图 series，不进 ETF 份额榜


def concept_series(days):
    """概念板块逐日主力净流入（东财 fflow/daykline，收盘值）+ 板块收盘走势。
    接口最多给 120 个交易日（物理AI/算力租赁 2026-11-13 才有，只有 24 天），
    对齐到 series 日期轴，之前填 None；取不到的概念返回 None，调用方沿用上次数据。"""
    ix = {d: i for i, d in enumerate(days)}
    out = {}
    deadline = time.monotonic() + 50
    for name, bk in CONCEPTS.items():
        if time.monotonic() >= deadline:
            break
        q = urllib.parse.urlencode({"secid": "90." + bk, "klt": "101", "lmt": "120",
                                    "fields1": "f1,f2,f3,f7", "fields2": "f51,f52,f62",
                                    "ut": "b2884a393a59ad64002292a3e90d46a5"})
        kl = []
        for h in ("push2his", "82.push2his", "91.push2his", "63.push2his", "33.push2his", "push2delay"):
            if time.monotonic() >= deadline:
                break
            try:
                j = json.loads(S.http(f"https://{h}.eastmoney.com/api/qt/stock/fflow/daykline/get?" + q,
                                      "https://data.eastmoney.com/", tries=1, timeout=5))
                payload = j.get("data") or {}
                kl = payload.get("klines") if payload.get("code") == bk else []
                if kl:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1)
        if not kl:
            print("  概念", name, bk, "取不到，沿用上次")
            continue
        flow, px, base = [None] * len(days), [None] * len(days), None
        for x in kl:
            d, v, c = x.split(",")[:3]
            if d not in ix:
                continue
            flow[ix[d]] = round(float(v) / 1e8, 1)
            if base is None and float(c):
                base = float(c)
            if base:
                px[ix[d]] = round(float(c) / base * 100, 2)
        out[name] = {"kind": "概念（东财主力）", "f": flow, "s": [0] * len(days), "p": px}
        got = [d for d in days if flow[ix[d]] is not None]
        print(f"  概念 {name}：{len(got)} 天（{got[0]} ~ {got[-1]}）" if got else f"  概念 {name}：无对齐数据")
        time.sleep(0.3)
    return out


BROAD = {"科创创业", "沪深300", "上证50", "中证500", "中证1000", "A500", "A50", "科创50", "创业板", "科创100", "科创成长", "MSCI中国A50", "深证50", "沪港深300", "沪港深500", "沪深300成长", "中证500成长"}


def group_of(nm, code=None):
    if code in VERIFIED_GROUPS:
        return VERIFIED_GROUPS[code][0]
    if nm and "标普红利" in nm:   # 2026-12-24 562060 简称 UC红利→标普红利（标普中国A股红利），不是海外标普
        return "红利"
    if not nm or any(s in nm for s in SKIP):
        return None
    for g, kws in GROUPS:
        if any(k in nm for k in kws):
            return g
    return None


def _sse_with_empty_retry(date, retry_empty):
    """An empty primary response is not completed for the latest market day."""
    date, rows = _sse(date)
    if rows == [] and retry_empty and not os.environ.get("FORCE_BACKUP"):
        try:
            rows = _sse_ak(date) or []
            print(f"  上交所主接口空表；备用 {date}：{len(rows)} 只")
        except Exception as exc:
            print(f"  上交所主接口空表；备用 {date} 未取到：{exc}")
    return date, rows


def fetch(Z):
    if os.environ.get("NO_FETCH"):
        return
    if Z.get("ver", 1) < 4:   # 2026-11-30 加纳指、日经、亚太 ETF：同样要把之前的日子重抓一遍（已有的板块数据不动）
        Z["sse_days"], Z["szse_last"], Z["ver"] = [], "", 4
    if Z.get("ver", 1) < 3:   # 2026-11-29 加黄金、港股（恒生科技等）：之前抓的日子没存这些 ETF，全部重抓一遍（每次 40 天，几天补完）
        Z["sse_days"], Z["szse_last"], Z["ver"] = [], "", 3
    names, sh, nav = Z.setdefault("names", {}), Z.setdefault("shares", {}), Z.setdefault("nav", {})
    done = set(Z.setdefault("sse_days", []))
    wd = S._wdays(SINCE)
    # 补历史的顺序（2026-11-30 改）：先每月一天、再每周一天、最后补每天——这样几次更新后近 1 周 / 4 周 / 3 个月就大致准了；
    # 没抓的日子，进出会算进下一个有数的日子里，所以先疏后密不影响合计
    rest = [(i, d) for i, d in enumerate(wd[:-5]) if d not in done]
    pri = sorted(rest, key=lambda t: (0 if (len(wd) - 1 - t[0]) % 20 == 0 else 1 if (len(wd) - 1 - t[0]) % 5 == 0 else 2, -t[0]))
    todo = wd[-5:] + [d for _, d in pri][:PER_RUN]
    # The latest confirmed market session is eligible for one empty-response retry.
    try:
        latest_market = max(S.load_cache("hs300"), default="")
    except Exception:
        latest_market = ""
    t0, ok = time.time(), 0
    for d in todo:
        d, rows = _sse_with_empty_retry(d, d == latest_market)
        if rows is None:
            if "403" in getattr(S, "_last_err", ""):
                print("  上交所拒绝访问（403），这次先停，下次再补")
                break
            continue
        saved = 0
        for r in rows:
            nm = r.get("SEC_NAME") or ""
            if r.get("STAT_DATE", d) == d and group_of(nm, r["SEC_CODE"]) and r.get("TOT_VOL"):
                names[r["SEC_CODE"]] = nm
                sh.setdefault(r["SEC_CODE"], {})[d] = float(r["TOT_VOL"]) * 1e4
                saved += 1
        if saved or (not rows and d != latest_market):
            done.add(d)
        elif d == latest_market and not any(d in sh.get(c,{}) for c in names if c.startswith("5")):
            done.discard(d)
            print(f"  上交所 {d} 无有效份额；未标为完成，等待下次补齐")
        ok += bool(saved)
        time.sleep(0.3)
    Z["sse_days"] = sorted(done)
    print(f"  上交所：抓 {len(todo)} 天，有数 {ok} 天，{time.time() - t0:.0f}s；还差 {len([d for d in wd if d not in done])} 天")
    try:
        import akshare as ak  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        ak = None
    if ak:
        # 深交所：一次取最近半年（和国家队那只 159919 用的是同一个接口，它能取到）；接口偶尔断，多试两次
        last_sz = Z.get("szse_last", "")
        # 2026-12-23 修：原条件 last_sz<昨天，收盘当天（如12-22）根本不尝试抓当天深市份额，
        # 榜单却已推进到当天、不完整分组59/70。改为落后于最近确认交易日就抓。
        if last_sz < (latest_market or (dt.date.today() - dt.timedelta(days=1)).isoformat()):
            d0 = max(dt.date.fromisoformat(SINCE), dt.date.today() - dt.timedelta(days=175))
            if last_sz:
                d0 = max(d0, dt.date.fromisoformat(last_sz) - dt.timedelta(days=7))
            df = None
            for k in range(3):
                df = _timed(lambda: ak.fund_scale_daily_szse(start_date=d0.strftime("%Y%m%d"), end_date=dt.date.today().strftime("%Y%m%d")), 240)
                if df is not None:
                    break
                time.sleep(5 * (k + 1))
            if df is None:
                print("  深交所：取不到，下次再补")
            else:
                col = "基金简称" if "基金简称" in df.columns else [c for c in df.columns if "简称" in c][0]
                n0 = 0
                for _, r in df.iterrows():
                    c = str(r["基金代码"]).zfill(6)
                    if not group_of(str(r[col]), c):
                        continue
                    names[c] = str(r[col])
                    sh.setdefault(c, {})[str(r["日期"])[:10]] = float(r["基金份额"])
                    n0 += 1
                Z["szse_last"] = str(df["日期"].max())[:10]
                print(f"  深交所：{d0} 起 {n0} 条，到 {Z['szse_last']}")
    # 2026-12-02 补深交所历史：上面只取最近半年，2025-06 到 2026-07 的深交所 ETF（159 开头）份额一直是空的；
    # 和红利 ETF 一样按月补，每次最多 12 个月（取不到就停，下次再补；当月不算补完）
    if ak:
        mdone, cur_m = set(Z.setdefault("szse_months", [])), dt.date.today().strftime("%Y-%m")
        for m in [m for m in sorted({d[:7] for d in wd}, reverse=True) if m not in mdone and m < cur_m][:12]:
            a0 = dt.date.fromisoformat(m + "-01")
            b0 = (a0.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
            try:
                df = _timed(lambda: ak.fund_scale_daily_szse(start_date=a0.strftime("%Y%m%d"), end_date=b0.strftime("%Y%m%d")), 90)
                if df is None:
                    print("  深交所", m, "超时，下次再补")
                    break
                col = "基金简称" if "基金简称" in df.columns else [c for c in df.columns if "简称" in c][0]
                n1 = 0
                for _, r in df.iterrows():
                    c = str(r["基金代码"]).zfill(6)
                    if not group_of(str(r[col]), c):
                        continue
                    names[c] = str(r[col])
                    sh.setdefault(c, {})[str(r["日期"])[:10]] = float(r["基金份额"])
                    n1 += 1
                mdone.add(m)
                print(f"  深交所补历史 {m}：{n1} 条")
            except Exception as e:  # noqa: BLE001
                print("  深交所", m, e)
                break
        Z["szse_months"] = sorted(mdone)
    _szse_backup(Z, lambda nm, c=None: group_of(nm, c) is not None)   # 按代码放行：央企科技/新材料/深证50 只靠 verified 分组，名字匹配不上
    # 每组份额最大的几只拿净值
    top = _tops(Z)
    extra = {c for cs in (*RS.THEMES.values(), *RS.EXTRA.values()) for c in cs}
    targets = {c for cs in top.values() for c in cs} | extra
    try:
        sessions = [d for d in RS.benchmark(os.path.join(ROOT, "data")) if d >= SINCE]
        def sz_rows(a, b):
            if not ak:
                return []
            frame = _timed(lambda: ak.fund_scale_daily_szse(
                start_date=a.replace("-", ""), end_date=b.replace("-", "")), 45)
            if frame is None:
                return []
            return [(str(r["基金代码"]).zfill(6), str(r["日期"])[:10], r["基金份额"])
                    for _,r in frame.iterrows()]
        selected = targets
        added = RS.repair(Z, selected, sessions, _sse, sz_rows)
        print("雷达补回份额", added)
    except Exception as exc:
        print("::warning::雷达补数跳过", exc)
    last = max((max(v) for v in sh.values() if v), default="")

    def one(c):
        # 最近126个已披露份额日逐项检查，近期缺洞也重试。
        share_dates = sorted(sh.get(c, {}))
        target = share_dates[-1] if share_dates else last
        missing = [d for d in share_dates[-126:] if d not in nav.get(c, {})]
        if nav.get(c) and max(nav[c]) >= target and not missing:
            return c, None
        try:
            # 刚披露份额、净值尚未发布时，只需翻近期页。旧缺口仍取完整历史。
            recent_only = bool(nav.get(c)) and all(
                (dt.date.fromisoformat(target) - dt.date.fromisoformat(d)).days <= 30
                for d in missing)
            return c, nav_hist(c, "2025-05-01", recent_only, target=target, missing=missing)
        except Exception as e:  # noqa: BLE001
            print("  净值", c, e)
            return c, None
    with ThreadPoolExecutor(3) as ex:
        for c, v in ex.map(one, sorted(targets)):
            if v:
                recent = set(sorted(sh.get(c, {}))[-5:])
                for d, x in v.items():
                    if RS.positive(x) and (d in recent or d not in nav.setdefault(c, {})):
                        nav.setdefault(c, {})[d] = x


def _tops(Z):
    out = {}
    for c, nm in Z.get("names", {}).items():
        g = group_of(nm, c)
        s = Z["shares"].get(c) or {}
        if g and s and s[max(s)] >= 5e7:
            out.setdefault(g, []).append((s[max(s)], c))
    return {g: [c for _, c in sorted(v, reverse=True)[:TOP]] for g, v in out.items()}


def _public_series(values, complete, end, digits=None):
    """Missing observations must stay missing, including size and price."""
    return [((round(v) if digits == 0 else round(v, digits) if digits is not None else v)
             if ok and v is not None else None)
            for v, ok in zip(values[:end], complete[:end])]


def _atomic(path, data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def run():
    try:
        with open(CACHE, encoding="utf-8") as fh:
            Z = json.load(fh)
    except (OSError, ValueError):
        Z = {}
    fetch(Z)
    if not Z.get("shares") or not Z.get("nav"):
        raise ValueError("份额或净值缓存不可用，保留既有文件")
    _atomic(CACHE, Z)
    SH, NV = Z.get("shares", {}), Z.get("nav", {})
    top = _tops(Z)
    prices = RS.benchmark(os.path.join(ROOT, "data"))
    # 尚未开始披露的交易日留待下一轮，不能将它算成全组缺数。
    latest = max((d for cs in top.values() for c in cs for d in SH[c] if d in prices), default="")
    days = [d for d in prices if SINCE <= d <= latest]
    if days != sorted(set(days)):
        raise ValueError("沪深300交易日历乱序")
    if not days:
        raise ValueError("沪深300交易日历缺失，保留旧资金快照")
    ix = {d: i for i, d in enumerate(days)}
    n = len(days)
    G = {}
    for g, cs in top.items():
        flow, size, measured = [0.0] * n, [0.0] * n, [0.0] * n
        for c in cs:
            ks = sorted(d for d in SH[c] if d in ix)
            nk = sorted(NV.get(c, {}))
            if len(ks) < 2 or not nk:
                continue

            def nav(d):
                j = bisect.bisect_right(nk, d) - 1
                return NV[c][nk[j]] if j >= 0 else None
            for a, b in zip(ks, ks[1:]):
                v = nav(b)
                if v:
                    flow[ix[b]] += (SH[c][b] - SH[c][a] / S.split_ratio(SH[c][a], SH[c][b], nav(a), v)) * v / 1e8   # 份额折算那天不算买卖
                    if ix[b] == ix[a] + 1 and NV[c].get(a) and NV[c].get(b):
                        measured[ix[b]] += SH[c][a] * NV[c][a] / 1e8
            j = 0
            for i, d in enumerate(days):
                while j + 1 < len(ks) and ks[j + 1] <= d:
                    j += 1
                if ks[0] <= d and (v := nav(d)):
                    size[i] += SH[c][ks[j]] * v / 1e8
        # 板块走势：这几只 ETF 每天净值涨跌按规模加权，连起来（起点 = 100）；份额折算那天净值跳一大截，不算涨跌
        px, lvl = [None] * n, 100.0
        for i in range(1, n):
            num = den = 0.0
            for c in cs:
                nk = sorted(NV.get(c, {}))
                if not nk:
                    continue
                a0, a1 = NV[c].get(days[i - 1]), NV[c].get(days[i])
                if a0 and a1 and 0.85 < a1 / a0 < 1.15:
                    w = SH[c].get(days[i - 1]) or SH[c][max(k for k in SH[c] if k <= days[i - 1])] if any(k <= days[i - 1] for k in SH[c]) else 0
                    num += w * a0 * (a1 / a0 - 1); den += w * a0
            if den:
                lvl *= 1 + num / den
            px[i] = round(lvl, 2)
        px[0] = 100.0
        G[g] = {"flow": flow, "size": size, "px": px, "measured": measured, "codes": cs, "navCodes": [c for c in cs if NV.get(c) and len(SH[c]) >= 2], "etfs": [Z["names"][c] for c in cs[:5]]}   # 页面只列前 5 只名字
    # 2026-12-17 全站统一口径：大类改「含细分」合并行 + 细分单列（与资金页东财口径一致），
    # 如机械设备（含机器人）+机器人、电子（含半导体）+半导体；两行不能相加，页面合计已剔除细分
    for agg_name, (par, sub) in {"机械设备（含机器人）": ("机械设备", "机器人"),
                                 "电子（含半导体）": ("电子", "半导体"),
                                 "医药生物（含创新药）": ("医药生物", "创新药"),
                                 "国防军工（含商业航天）": ("国防军工", "商业航天"),
                                 "计算机（含软件服务）": ("计算机", "软件服务"),
                                 "有色金属（含黄金股）": ("有色金属", "黄金股"),
                                 "通信（含CPO）": ("通信", "CPO")}.items():
        if par in G and sub in G:
            a, b = G.pop(par), G[sub]
            px, lvl = [None] * n, 100.0
            for i2 in range(1, n):
                num = den = 0.0
                for g0 in (a, b):
                    if g0["px"][i2] and g0["px"][i2 - 1] and g0["size"][i2 - 1]:
                        num += g0["size"][i2 - 1] * (g0["px"][i2] / g0["px"][i2 - 1] - 1)
                        den += g0["size"][i2 - 1]
                if den:
                    lvl *= 1 + num / den
                px[i2] = round(lvl, 2)
            px[0] = 100.0
            G[agg_name] = {"flow": [x + y for x, y in zip(a["flow"], b["flow"])],
                           "size": [x + y for x, y in zip(a["size"], b["size"])],
                           "px": px, "measured": [x+y for x,y in zip(a["measured"],b["measured"])],
                           "codes": a["codes"]+b["codes"], "navCodes": a["navCodes"]+b["navCodes"],
                           "etfs": (b["etfs"] + a["etfs"])[:5]}
    for g in G.values():
        g["complete"] = [False] + [
            bool(len(g["navCodes"]) == len(g["codes"]) and g["size"][j-1] > 0
                 and g["measured"][j] >= .999999*g["size"][j-1])
            for j in range(1,n)]
        g["radar_flow"] = [f if ok else None for f,ok in zip(g["flow"],g["complete"])]
    i = n - 1
    if not G or n < 2:
        raise ValueError("ETF资金无法形成有效快照")
    # 2026-12-23 完整性：最新日不完整分组过多（如深市份额整批未到，59/70）时，
    # 榜单/合计退回最近一个足够完整的交易日，缺数不按 0 计入；原始最新日与不完整数
    # 写进 integrity 供 health 告警和页面红字标注，补齐后下次运行自动推进。
    raw_i, total_g = i, len(G)
    incomplete = [sum(1 for g in G.values() if not g["complete"][j]) for j in range(n)]
    while i > 0 and incomplete[i] > max(10, total_g * 0.15):
        i -= 1
    if not i:
        raise ValueError("没有满足覆盖率的交易日，保留旧资金快照")
    integrity = {"raw_date": days[raw_i] if days else None, "date": days[i] if days else None,
                 "total": total_g, "incomplete": incomplete[raw_i] if days else 0,
                 "complete": total_g - (incomplete[raw_i] if days else 0),
                 "szse_last": Z.get("szse_last", ""),
                 "incomplete_groups": sorted(g for g in G if days and not G[g]["complete"][raw_i])}
    if raw_i != i:
        print(f"  ETF资金完整性：{days[raw_i]} 不完整 {incomplete[raw_i]}/{total_g} 分组"
              f"（深市最新 {integrity['szse_last'] or '无'}），榜单截至 {days[i]}，缺数未按0计入")

    def win(g, w):
        if i < w or not all(G[g]["complete"][i-w+1:i+1]):
            return None, None
        f = sum(G[g]["flow"][i-w+1:i+1])
        s = G[g]["size"][i] or 1
        return round(f, 1), round(f / s * 100, 1)
    rows = []
    for g in G:
        if not G[g]["size"][i]:
            continue
        r = {"name": g, "kind": "宽基" if g in BROAD else "红利" if g in ("红利", "红利低波") else g if g == "黄金" else "港股" if g in ("恒生科技", "港股医药", "港股红利", "港股金融", "港股其他") else "海外" if g in ("纳指", "日经", "亚太", "海外油气") else "跨行业" if g == "金融地产" else "行业", "size": round(G[g]["size"][i]), "etfs": G[g]["etfs"]}
        for w, k in ((5, "w1"), (20, "w4"), (60, "w13")):
            r[k], r[k + "p"] = win(g, w)
        rows.append(r)
    rows.sort(key=lambda r: (r["w4p"] is None, -(r["w4p"] or 0)))
    # 概念细分（东财主力口径）并入 series 供板块进出图下拉；取不到时沿用上次 secflow.json 里的
    concepts = {} if os.environ.get("NO_FETCH") else concept_series(days[:i + 1])
    try:
        with open(OUT, encoding="utf-8") as fh:
            previous = json.load(fh)
        prev_g = previous["series"]["g"]
        prev_days = previous["series"]["dates"]
    except (OSError, ValueError, KeyError, TypeError):
        prev_g, prev_days = {}, []
    if prev_days and (days[i] < prev_days[-1] or len(G) < .85 * sum(
            v.get("kind") != "概念（东财主力）" for v in prev_g.values())):
        raise ValueError("ETF资金日期倒退或分组骤减，保留已有榜单")
    for name in CONCEPTS:
        if prev_g.get(name, {}).get("kind") == "概念（东财主力）":
            old = prev_g[name]
            if name in concepts:
                # 新接口可能只返回更旧的行情，按日保留已确认的资金值，不拼接不同基点的走势。
                cur = concepts[name]
                by_date = dict(zip(prev_days, old["f"]))
                cur["f"] = [x if x is not None else by_date.get(d) for d,x in zip(days,cur["f"])]
                if max((d for d,x in zip(days,cur["p"]) if x),default="") >= max(
                        (d for d,x in zip(prev_days,old["p"]) if x),default=""):
                    continue
                by_date = dict(zip(prev_days, old["p"]))
                cur["p"] = [by_date.get(d) for d in days[:i+1]]
                continue
            concepts[name] = {"kind": old["kind"], "s": [0] * (i + 1)}
            for key in ("f", "p"):
                by_date = dict(zip(prev_days, old[key]))
                concepts[name][key] = [by_date.get(d) for d in days[:i+1]]
    cover = len([d for d in days if d in set(Z.get("sse_days", []))]) / max(1, len(S._wdays(SINCE)))
    data = {"updated": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"),
            "date": days[i] if days else None, "rows": rows, "cover": round(cover, 2), "since": SINCE,
            "integrity": integrity,
            # 每天的明细（资金页图用）：f = 净流入（亿元），s = 规模（亿元），p = 板块走势（起点 100）
            "series": {"dates": days[:i + 1], "g": {**{g: {"kind": "宽基" if g in BROAD else "红利" if g in ("红利", "红利低波") else g if g == "黄金" else "港股" if g in ("恒生科技", "港股医药", "港股红利", "港股金融", "港股其他") else "海外" if g in ("纳指", "日经", "亚太", "海外油气") else "跨行业" if g == "金融地产" else "行业",
                                                       "f": _public_series(G[g]["flow"], G[g]["complete"], i + 1, 1), "s": _public_series(G[g]["size"], G[g]["complete"], i + 1, 0),
                                                       "p": _public_series(G[g]["px"], G[g]["complete"], i + 1), "codes": G[g]["codes"], "navCodes": G[g]["navCodes"], "complete": G[g]["complete"][:i + 1]} for g in G if G[g]["size"][i]}, **concepts}}}
    _atomic(OUT, data)
    try:
        import flow_radar
        flow_radar.build(data, G, top, None if os.environ.get("NO_FETCH") else S.http, raw=Z)
    except Exception as exc:
        print("::warning::板块雷达跳过，不影响资金页", exc)
    try:
        import flow_observe
        flow_observe.build(data, Z)
    except Exception as exc:
        print("::warning::板块资金观察构建失败，保留上次有效快照", exc)
    top3 = "、".join(f"{r['name']} {r['w4p']:+.1f}%" for r in rows[:3] if r["w4p"] is not None)
    print(f"写入 {OUT}：{data['date']} {len(rows)} 个板块；近 4 周流入最多（占规模）：{top3}；历史补齐 {cover:.0%}")
    return data


if __name__ == "__main__":
    run()
