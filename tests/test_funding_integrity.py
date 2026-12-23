import json, sys, unittest, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notify, live, divflow
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
class FundingIntegrity(unittest.TestCase):
    def test_real_snapshot_matches_masks(self):
        d=json.loads((ROOT/"data/secflow.json").read_text())
        for r in d["rows"]:
            g=d["series"]["g"][r["name"]]
            for n,k in [(5,"w1"),(20,"w4"),(60,"w13")]:
                self.assertEqual(r[k] is not None, len(g["complete"])>n and all(g["complete"][-n:]),(r["name"],k))
    def test_broad_alert_fails_closed_even_if_legacy_numbers_exist(self):
        names=["沪深300","上证50","科创50","创业板","中证500","中证1000"]
        d={"rows":[dict(name=n,w1=60,w1p=6,w4=120) for n in names],
           "series":{"g":{n:{"complete":[True]*20} for n in names}}}
        self.assertEqual(notify.broad_alert(d)[0],"大额流入")
        d["series"]["g"][names[0]]["complete"][-1]=False
        self.assertEqual(notify.broad_alert(d)[0],"数据不足")
        d["series"]["g"][names[0]]["complete"]=[False]+[True]*19
        self.assertIn("近4周数据不足",notify.broad_alert(d)[1])
    def test_health_reports_live_and_observe(self):
        h=live.health_checks(dt.datetime(2026,12,23,15,48))
        self.assertIn("flow_observe",h)
        self.assertIn("wide_snapshot",h)
    def test_backup_fills_each_missing_code_without_overwriting(self):
        z={"names":{"159001":"红利一","159002":"红利二"},"shares":{"159001":{"2026-12-22":100},"159002":{"2026-12-21":200}}}
        with patch.object(divflow,"szse_now",return_value=("2026-12-22",{"159001":("红利一",999),"159002":("红利二",210)})):
            divflow._szse_backup(z,lambda n: True)
        self.assertEqual(z["shares"]["159001"]["2026-12-22"],100)
        self.assertEqual(z["shares"]["159002"]["2026-12-22"],210)
    def test_stale_nav_primary_tries_backup(self):
        with patch.object(divflow.S,"em_pzd",return_value={"2026-12-21":1}),patch.object(divflow.S,"em_lsjz",return_value={"2026-12-22":2}),patch.object(divflow.S,"sina_nav",return_value={}):
            self.assertEqual(divflow.nav_hist("159001","2026-12-21",True,target="2026-12-22"),{"2026-12-21":1,"2026-12-22":2})
    def test_only_one_session_lag_is_pending(self):
        dates=["2026-12-17","2026-12-18","2026-12-21","2026-12-22","2026-12-23"]
        h=[{"date":d,"time":"收盘","sec":{n:0 for n in live._history_codes()}} for d in dates]
        data={"livehist.json":{"days":h},"secflow.json":{"date":"2026-12-22","integrity":{"total":70,"incomplete":4}},"flow_observe.json":{"date":"2026-12-22","coverage":38,"total":40},"live.json":{"wide_etfs":[{"code":c,"time":"2026-12-23 15:00"} for c in live.W.CODES]}}
        with patch.object(live,"_hs_dates",return_value=dates),patch.object(live,"_read_data",side_effect=lambda n,f:data.get(n,f)):
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertFalse(x["secflow"]["warning"]);self.assertTrue(x["secflow"]["pending"]);self.assertFalse(x["wide_snapshot"]["warning"])
            data["secflow.json"]["date"]="2026-12-21"
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertTrue(x["secflow"]["warning"])
            data["secflow.json"]["date"]="2026-12-22";data["secflow.json"]["integrity"]["incomplete"]=59
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertTrue(x["secflow"]["warning"])
            data["live.json"]["wide_etfs"]=[]
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertTrue(x["wide_snapshot"]["warning"])
if __name__=="__main__": unittest.main()
