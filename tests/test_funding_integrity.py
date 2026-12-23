import json, sys, unittest, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notify, live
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
if __name__=="__main__": unittest.main()
