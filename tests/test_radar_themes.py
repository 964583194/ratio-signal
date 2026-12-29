import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import flow_radar as radar
import radar_support as rs
import sources

class ThemeTests(unittest.TestCase):
    def test_split_does_not_remove_price_move(self):
        days = ['2026-07-13','2026-07-14']
        data = {'shares':{'159320':dict(zip(days,[100,330]))},
                'nav':{'159320':dict(zip(days,[3,1.02]))}}
        g = rs.theme_data(data,days,['159320'],sources.split_ratio)
        self.assertAlmostEqual(g['px'][1],102)
        self.assertAlmostEqual(g['flow'][1]*1e8,30.6)

    def test_storage_restarts_comparison(self):
        days = ['2026-09-18','2026-09-21','2026-09-22']
        data = {k:{'a':dict.fromkeys(days,1)} for k in ('shares','nav')}
        g = rs.theme_data(data,days,['a'],sources.split_ratio,rs.BASE_DATE['储能电池'])
        self.assertEqual(g['flow'],[None,None,0])

    def test_short_sample_never_changes_signal(self):
        days = [str(i).zfill(3) for i in range(130)]
        data = {k:{'a':dict.fromkeys(days,1),'562720':dict.fromkeys(days[-6:],1)} for k in ('shares','nav')}
        data['shares']['562720'][days[-1]]=1e9
        g=radar.theme_row(data,days,[1]*len(days),'电网设备',['a'],sources.split_ratio)
        self.assertEqual(g['rank'],0)
        self.assertEqual(sum(g['f'][-5:]),0)
        self.assertAlmostEqual(g['contributions']['562720'],10)
        self.assertIsNone(g['contributions']['562220'])
