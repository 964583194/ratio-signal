"""Offline regression tests for session dates, outages and as-seen radar records."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import freshness as F
import live
import radar_log as RL
import radar_support as RS

DAY = "2026-12-30"
OLD = "2026-12-29"
DAYS = ["2026-12-23","2026-12-24","2026-12-25","2026-12-28",OLD,DAY]
NOW = dt.datetime(2026,12,30,18,5)
CODES = list(live._history_codes())


def row(day):
    return {"date":day,"time":"收盘","sec":{k:0 for k in CODES}}


class ClosingTests(unittest.TestCase):
    def test_weekends_holidays_and_bond_sessions(self):
        for d in ("2026-09-12","2026-09-25","2026-10-05","2027-01-01"):
            self.assertFalse(F.valid_day("hs300",d))
            self.assertFalse(F.valid_day("hl100_pe",d))
            self.assertTrue(F.valid_day("cn10y",d))
        self.assertTrue(F.valid_day("kc50","2026-10-08"))

    def test_calendar_independent_of_shares(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root/"data"
            (p/"raw").mkdir(parents=True)
            (p/"raw"/"hs300.csv").write_text("date,value\n"+OLD+",10\n"+DAY+",11\n")
            (p/"etf300.json").write_text(json.dumps({"series":[[OLD,1,1,1,10]]}))
            with patch.object(live,"ROOT",t), patch.object(F,"beijing_now",return_value=NOW):
                self.assertEqual(live._hs_dates(),[OLD,DAY])
                self.assertEqual(RS.benchmark(p),{OLD:10,DAY:11})
            with patch.object(F,"beijing_now",return_value=NOW.replace(hour=13)):
                self.assertEqual(RS.benchmark(p),{OLD:10})

    def inspect(self,t,quotes=None):
        files={"livehist.json":{"days":[row(d) for d in DAYS[:-1]]},
               "live.json":{"wide_etfs":quotes or []},
               "secflow.json":{"series":{"dates":DAYS[:-1]},"date":OLD},
               "flow_radar.json":{"groups":{"a":{"volumeDays":25}},"dates":DAYS[:-2]}}
        with patch.object(live,"_hs_dates",return_value=DAYS),patch.object(live,"_read_data",side_effect=lambda k,x:files.get(k,x)):
            return live.health_checks(t)

    def test_whole_day_absent(self):
        x=self.inspect(NOW)
        self.assertIn("0/48",x["livehist"]["pending"])
        self.assertFalse(x["livehist"]["warning"])
        self.assertTrue(x["flow_radar"]["warning"])
        self.assertFalse(x["secflow"]["warning"])
        for t in (NOW.replace(hour=22,minute=30),NOW+dt.timedelta(days=1)):
            self.assertIn("0/48",self.inspect(t)["livehist"]["warning"])

    def test_no_intraday_alarm(self):
        self.assertFalse(self.inspect(NOW.replace(hour=14))["livehist"]["pending"])

    def test_intraday_or_future_not_marked_closed(self):
        q=[dict(code=c,time=DAY+" 15:04",amount=10) for c in live.W.CODES]
        self.assertFalse(self.inspect(NOW,q)["wide_snapshot"]["pending"])
        for stamp in ("14:59","23:59"):
            q[0]["time"]=DAY+" "+stamp
            self.assertIn("21/22",self.inspect(NOW,q)["wide_snapshot"]["pending"])

    def test_wrong_day_chg_not_borrowed(self):
        sec=[dict(n=CODES[0],v=1)]
        history={d:(1,10) for d in DAYS[:-1]}
        history[DAY]=(5,11)
        with patch.object(live,"_daykline",return_value=history):
            self.assertEqual(live._fill_chg(sec,DAY)[0],0)

    def test_recovery_respects_gaps_and_is_idempotent(self):
        hist=[row(d) for d in DAYS]
        del hist[-2]["sec"][CODES[0]]
        old={"sec_date":OLD,"sec":[{"n":CODES[0],"c":9.9}],"broad":[{"v":100}]}
        with patch.object(live,"_read_data",return_value=old),patch.object(live,"tencent_quote",side_effect=OSError()),patch.object(live,"_write_snapshot") as write:
            live._recover_snapshot(hist,NOW,DAYS)
            out=write.call_args.args[0]
            self.assertEqual(out["sec_date"],DAY)
            self.assertEqual(out["broad"],[])
            self.assertNotIn("c",out["sec"][0])
            self.assertNotIn("v5",out["sec"][0])
            self.assertEqual(out["sec"][1]["v5"],0)
            self.assertNotIn("v10",out["sec"][1])
            old.update(out)
            live._recover_snapshot(hist,NOW,DAYS)
            write.assert_called_once()

    def test_bad_mirror_does_not_replace_current(self):
        partial=row(DAY)
        del partial["sec"][CODES[0]]
        with patch.object(live,"_mirror_day",return_value={CODES[0]:1,CODES[1]:5}):
            self.assertEqual(live._heal_mirror([partial],[DAY]),([partial],0))
        with patch.object(live,"_mirror_day",return_value={CODES[0]:1,CODES[1]:0}):
            h,n=live._heal_mirror([partial],[DAY])
            self.assertEqual((n,live._coverage(h[0])),(1,len(CODES)))
            self.assertEqual(h[0]["eastmoney_mirror"],[CODES[0]])

    def test_dual_gap_without_nav(self):
        z={"shares":{"x":{DAYS[1]:2,DAYS[3]:3}},"nav":{}}
        self.assertEqual(RS.pending(z,["x"],DAYS),{DAYS[2]:{"x"}})


class LogTests(unittest.TestCase):
    def setUp(self):
        self.days=[(dt.date(2026,11,1)+dt.timedelta(days=i)).isoformat() for i in range(24)]
        self.p=[100]*23+[103]
        self.g=dict(p=self.p,f=[0]*24,events=[],rank=10,ratio=0)
        self.b=[100]*24
    def test_detection_not_backdated(self):
        args=({"a":self.g},{"a":["1"]},self.days,self.b,None)
        x=RL.advance(None,*args,NOW)
        self.assertEqual(x[0]["type"],"价格先行")
        self.assertTrue(x[0]["replay"])
        self.assertEqual(x[0]["seen"][:10],DAY)
        self.assertEqual(RL.advance(x,*args,NOW+dt.timedelta(days=1)),x)
        self.assertFalse(RL.advance([], *args, NOW)[0]["replay"])

    def test_breakout_and_risk(self):
        self.g["events"]=[[21,23,1.0]]
        self.assertEqual(RL.review(self.g,self.b),{"启动":23})
        self.assertAlmostEqual(self.g["breakout"]["buffer"],3)
        self.g["events"]=[]
        self.g["f"][-1]=1
        self.p[-1]=95
        self.assertIn("资金流入但走弱",RL.review(self.g,self.b))
        self.g["observing"]=True
        self.assertEqual(RL.review(self.g,self.b),{})

    def test_frozen_basket_missing_day_and_horizons(self):
        x=dict(seen="2026-12-30 19:00",codes=["1"],results={})
        days=[OLD,DAY,"2026-12-31","2027-01-04","2027-01-05","2027-01-06","2027-01-07","2027-01-08"]
        raw={"shares":{"1":dict.fromkeys(days,10)},"nav":{"1":dict(zip(days,[1,1,1,1.1,.99,1,1.1,1.2]))}}
        del raw["shares"]["1"][days[4]]
        b=[100]*7+[105]
        RL.follow(x,days,b,raw)
        self.assertEqual(x["start"],"2026-12-31")
        self.assertEqual(x["results"],{})
        raw["shares"]["1"][days[4]]=10
        RL.follow(x,days,b,raw)
        self.assertEqual(x["results"],{"5":{"date":days[-1],"return":20.0,"excess":15.0,"drawdown":-10.0}})
        raw["nav"]["1"][days[-1]]=2
        RL.follow(x,days,b,raw)
        self.assertEqual(x["results"]["5"]["return"],20)


if __name__=="__main__":
    unittest.main()
