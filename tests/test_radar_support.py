import unittest,sys,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import radar_support as rs
import flow_radar as radar
class Maintenance(unittest.TestCase):
    def setUp(self):
        self.days=['2026-10-01','2026-10-02']
        self.z={'nav':{c:dict.fromkeys(self.days,1.) for c in ['500001','100001']},
                'shares':{'500001':{self.days[0]:42},'100001':{}}}
    def test_repair(self):
        n=rs.repair(self.z,self.z['nav'],self.days,lambda d:(d,[dict(SEC_CODE='500001',TOT_VOL='3')]),
                    lambda a,b:[('100001',a,44),('100001',b,float('nan')),('100001','2020-01-01',2)])
        self.assertEqual(n,2)
        self.assertEqual(list(self.z['shares']['500001'].values()),[42,30000])
        self.assertEqual(list(self.z['shares']['100001'].values()),[44])
    def test_stale(self):
        self.assertEqual(rs.repair(self.z,self.z['nav'],self.days,lambda d:('wrong',[]),lambda a,b:[]),0)
    def test_gap(self):
        row=rs.theme_data(self.z,self.days,['500001'],lambda *a:1)
        self.assertEqual(row['flow'],[None,None])
    def test_split(self):
        self.z['shares']['500001'][self.days[1]]=21
        self.z['nav']['500001'][self.days[1]]=2
        row=rs.theme_data(self.z,self.days,['500001'],lambda *a:2)
        self.assertEqual(row['flow'][1],0)
        self.assertEqual(row['px'][1],100)
    def test_retry(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'q.json'
            self.assertTrue(rs.needs_retry(p,'a'))
            p.write_text(json.dumps(dict(dates=['a'],groups={'x':{}},themes={})))
            self.assertFalse(rs.needs_retry(p,'a'))
            self.assertTrue(rs.needs_retry(p,'b'))
    def test_no_imputation(self):
        g=dict(flow=[0]*130,size=[10]*130,px=[100]*130)
        g['flow'][10]=None
        self.assertIsNone(radar.sector(g,[100]*130))
