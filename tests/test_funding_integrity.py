import json, sys, unittest, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notify, live, divflow, secflow
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
class FundingIntegrity(unittest.TestCase):
    def test_real_snapshot_matches_masks(self):
        d=json.loads((ROOT/"data/secflow.json").read_text())
        for r in d["rows"]:
            g=d["series"]["g"][r["name"]]
            for n,k in [(5,"w1"),(20,"w4"),(60,"w13")]:
                self.assertEqual(r[k] is not None, len(g["complete"])>n and all(g["complete"][-n:]),(r["name"],k))
    def test_public_series_masks_all_incomplete_fields(self):
        d=json.loads((ROOT/"data/secflow.json").read_text())
        for name,g in d["series"]["g"].items():
            if g["kind"]=="概念（东财主力）":
                continue
            for j,ok in enumerate(g["complete"]):
                if not ok:
                    self.assertTrue(all(g[k][j] is None for k in ("f","s","p")), (name,j))
        self.assertEqual(secflow._public_series([9.0,0.0,-2.34],[False,True,True],3,1),[None,0.0,-2.3])
        self.assertEqual(secflow._public_series([100,110,120],[False,True,False],3),[None,110,None])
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
        data={"livehist.json":{"days":h},"secflow.json":{"date":"2026-12-22","integrity":{"total":70,"incomplete":4}},"flow_observe.json":{"date":"2026-12-22","coverage":38,"total":40},"live.json":{"wide_etfs":[{"code":c,"amount":123,"time":"2026-12-23 15:00"} for c in live.W.CODES]}}
        with patch.object(live,"_hs_dates",return_value=dates),patch.object(live,"_read_data",side_effect=lambda n,f:data.get(n,f)):
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertFalse(x["secflow"]["warning"]);self.assertTrue(x["secflow"]["pending"]);self.assertFalse(x["wide_snapshot"]["warning"])
            data["secflow.json"]["date"]="2026-12-21"
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertTrue(x["secflow"]["warning"])
            data["secflow.json"]["date"]="2026-12-22";data["secflow.json"]["integrity"]["incomplete"]=59
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertTrue(x["secflow"]["warning"])
            data["live.json"]["wide_etfs"]=[]
            x=live.health_checks(dt.datetime(2026,12,23,23,0));self.assertTrue(x["wide_snapshot"]["warning"])
    def test_renamed_etf_short_names_still_group(self):
        # 2026-12-24 简称改名后份额没存：半导设备/半导材料/标普红利/500增强
        self.assertEqual(secflow.group_of("半导设备","560780"),"半导体")
        self.assertEqual(secflow.group_of("半导材料","562590"),"半导体")
        self.assertEqual(secflow.group_of("标普红利","562060"),"红利")
        self.assertEqual(secflow.group_of("500增强ETF博时","159678"),"中证500")
        self.assertIsNone(secflow.group_of("标普500","513500"))
    def test_szse_backup_keeps_by_code_for_verified_groups(self):
        z={"names":{},"shares":{}}
        with patch.object(divflow,"szse_now",return_value=("2026-12-23",{"159335":("央企科创ETF融通",123),"159761":("新材料ETF国泰",456)})):
            divflow._szse_backup(z,lambda nm,c=None: secflow.group_of(nm,c) is not None)
        self.assertEqual(z["shares"]["159335"]["2026-12-23"],123)
        self.assertEqual(z["shares"]["159761"]["2026-12-23"],456)
if __name__=="__main__": unittest.main()
