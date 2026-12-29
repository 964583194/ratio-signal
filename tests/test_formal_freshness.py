import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import freshness as F
import notify
import sources as S

DAY = "2026-12-24"
OLD = "2026-12-23"
NOW = dt.datetime(2026, 12, 24, 17, 45)

class FormalFreshness(unittest.TestCase):
    def test_turnover_requires_both_closes_on_same_day(self):
        def quote(code, stamp):
            fields = [""] * 38
            fields[2], fields[30], fields[37] = code[-6:], stamp, "10000"
            return 'v_' + code + '="' + '~'.join(fields) + '";'
        sh = quote("sh000001", "20261224150000")
        sz = quote("sz399001", "20261224150100")
        with patch.object(S, "http", return_value=sh + sz):
            self.assertEqual(S.tx_mkt_amount(), {DAY: 2.0})
        for text in (sh, sh+sh, sh+quote("sz399001","20261224135500"),
                     sh+quote("sz399001","20261223150000")):
            with patch.object(S, "http", return_value=text), self.assertRaises(ValueError):
                S.tx_mkt_amount()

    def test_aux_backup_replaces_only_current_snapshot(self):
        for key in F.CLOSE_AUX:
            cat = {key: ("快照", 1, [("主", lambda _: {OLD: 100.}),
                                    ("备", lambda _: {OLD: 100.1, DAY: 101.})])}
            with (self.subTest(key=key), patch.object(S, "CATALOG", cat),
                  patch.object(S, "_MEMO", {}), patch.object(S, "HEALTH", {}),
                  patch.object(S, "load_cache", return_value={OLD: 100., DAY: 65.}),
                  patch.object(S, "save_cache") as save,
                  patch.object(F, "beijing_now", return_value=NOW),
                  patch.object(F, "last_market", return_value=OLD),
                  patch.object(S, "_check", return_value=None)):
                data, src = S._get_series(key)
                self.assertEqual((data, src), ({OLD: 100., DAY: 101.}, "备"))
                save.assert_called_once_with(key, data)

    def test_holiday_week_is_reference_only(self):
        holiday = dt.date(2027, 1, 1)
        self.assertFalse(F.is_session(holiday))
        self.assertEqual(F.session_on_or_after(holiday), dt.date(2027, 1, 4))
        self.assertIn("仅供参考", F.weekly_window(dt.date(2026,12,29))["notice"])
        self.assertFalse(F.weekly_window(dt.date(2027,1,5))["notice"])

    def test_rotation_requires_same_dividend_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture(root)
            p=root/"ratio.json"
            obj=json.loads(p.read_text())
            for value in (None, 7.21, True):
                obj["plan"]["score"]=value
                p.write_text(json.dumps(obj))
                result=F.readiness(root,now=NOW)
                self.assertFalse(result["ready"])
                self.assertIn("红利评分未复算", result["items"]["创业板轮动"]["missing"])
                self.assertTrue(result["items"]["科创板轮动"]["ready"])

    def test_stale_valid_primary_uses_backup_before_18(self):
        cache = {OLD: 100.0}
        called = []
        def backup(since):
            called.append(True)
            return {OLD: 100.1, DAY: 101.0}
        cat = {"hl100": ("红利", 1, [("中证指数官网", lambda s: {OLD:100.}), ("备用", backup)])}
        with patch.object(S, "CATALOG", cat), patch.object(S, "_MEMO", {}), patch.object(S, "HEALTH", {}), patch.object(S,"load_cache",return_value=cache),patch.object(S,"save_cache") as save,patch.object(F,"beijing_now",return_value=NOW),patch.object(F,"last_market",return_value=DAY),patch.object(S,"_check",return_value=None):
            data, src = S._get_series("hl100")
            self.assertEqual(src, "备用")
            self.assertEqual(data, {OLD:100., DAY:101.})
            self.assertTrue(called)
            self.assertIn("最新只到", S.HEALTH["hl100"]["failed"][0])
            save.assert_called_once()
    def test_exact_close_snapshot_validates_id_date_and_previous_close(self):
        stamp=int(dt.datetime(2026,12,24,15,1,tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp())
        q={"f57":"930955","f43":11942.57,"f60":11986.25,"f86":stamp}
        with patch.object(S,"jget",return_value={"data":q}),patch.object(S,"load_cache",return_value={OLD:11986.25}),patch.object(F,"market_dates",return_value=[OLD,DAY]):
            self.assertEqual(S.em_verified_index_close("hl100","2.930955"),{DAY:11942.57})
            q["f57"]="515100"
            with self.assertRaises(ValueError):S.em_verified_index_close("hl100","2.930955")
            q["f57"]="930955";q["f60"]=11900
            with self.assertRaises(ValueError):S.em_verified_index_close("hl100","2.930955")
    def test_all_stale_sources_do_not_create_date(self):
        cache = {OLD: 100.0}
        def fail(since): raise RuntimeError("503")
        cat = {"hl100": ("红利", 1, [("中证指数官网", lambda s: cache), ("备用",fail)])}
        with patch.object(S,"CATALOG",cat),patch.object(S,"_MEMO",{}),patch.object(S,"HEALTH",{}),patch.object(S,"load_cache",return_value=cache),patch.object(S,"save_cache") as save,patch.object(F,"beijing_now",return_value=NOW),patch.object(F,"last_market",return_value=DAY),patch.object(S,"_check",return_value=None):
            data,_=S._get_series("hl100")
            self.assertEqual(max(data), OLD)
            self.assertEqual(S.HEALTH["hl100"]["last"],OLD)
            save.assert_not_called()
    def test_intraday_not_saved_as_close(self):
        cache={OLD:100.}
        cat={"hl100":("红利",1,[("主",lambda s:{OLD:100.,DAY:101.})])}
        now=NOW.replace(hour=14)
        with patch.object(S,"CATALOG",cat),patch.object(S,"_MEMO",{}),patch.object(S,"HEALTH",{}),patch.object(S,"load_cache",return_value=cache),patch.object(S,"save_cache") as save,patch.object(F,"beijing_now",return_value=now),patch.object(F,"last_market",return_value=OLD),patch.object(S,"_check",return_value=None):
            data,_=S._get_series("hl100")
            self.assertNotIn(DAY,data);save.assert_not_called()
    def fixture(self, root):
        (root/"raw").mkdir()
        for key in F.CORE_DAILY:
            (root/"raw"/f"{key}.csv").write_text(f"date,value\n{OLD},100\n{DAY},101\n")
        for file,keys in F.RULE_INPUTS.values():
            dates={k:DAY for k in keys}
            dates["dividend_signal"]=DAY
            data = {"latest":{"date":DAY},"input_dates":dates}
            if file == "dividend.json":
                data["latest"]["score"] = 7.22
            elif file in ("ratio.json", "kc.json"):
                data["plan"] = {"score": 7.22}
            (root/file).write_text(json.dumps(data))
        for file in ("hs300.json","overall.json","temp.json","topsig.json"):
            (root/file).write_text(json.dumps({"latest":{"date":DAY},"input_dates":{k:DAY for k in ("hs300","pe300","cn10y")}}))
    def test_raw_and_artifact_provenance_both_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root)
            self.assertTrue(F.readiness(root,now=NOW)["ready"])
            p=root/"raw/hl100_pe.csv";p.write_text(f"date,value\n{OLD},100\n")
            d=F.readiness(root,now=NOW);self.assertFalse(d["ready"]);self.assertIn("hl100_pe",d["items"]["红利打分"]["missing"])
            p.write_text(f"date,value\n{OLD},100\n{DAY},101\n")
            v=json.loads((root/"dividend.json").read_text());v["input_dates"]["hl100_pe"]=OLD
            (root/"dividend.json").write_text(json.dumps(v))
            d=F.readiness(root,now=NOW);self.assertFalse(d["ready"]);self.assertIn("hl100_pe未复算",d["items"]["红利打分"]["missing"])
    def test_missing_output_and_market_day_not_assumed_on_holiday(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root)
            (root/"kc.json").unlink()
            r=F.readiness(root,now=NOW);self.assertFalse(r["ready"]);self.assertIsNone(r["date"])
            self.assertEqual(F.last_market(root,NOW+dt.timedelta(days=2)),DAY)
    def test_weekly_correction_once_and_force_cannot_bypass(self):
        old={"week":"2026-W52","sent":"2026-12-24 17:58"}
        ok={"ready":True,"target":DAY}
        bad={"ready":False,"target":DAY}
        self.assertEqual(notify.weekly_report_gate(NOW,bad,old,force=True)[2:],(False,True))
        self.assertEqual(notify.weekly_report_gate(NOW,ok,old)[2:],(True,True))
        record=dict(old,confirmed=True,signal_date=DAY)
        self.assertFalse(notify.weekly_report_gate(NOW,ok,record)[2])
        self.assertFalse(notify.weekly_report_gate(NOW+dt.timedelta(days=1),{"ready":True,"target":"2026-12-25"},old,force=True)[2])

if __name__=="__main__":unittest.main()
