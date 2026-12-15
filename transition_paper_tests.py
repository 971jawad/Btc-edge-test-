import unittest, numpy as np
import transition_paper as p
from positive_component_hybrid_v1 import build
import intermediate_transition_v1 as it
class TestPaper(unittest.TestCase):
    def bars(self):
        rng=np.random.default_rng(1234);n=24*900;t=np.arange(n)*3600+1577836800
        c=10000*np.exp(np.cumsum(rng.normal(0,.006,n)));o=np.r_[c[0],c[:-1]]
        b=np.column_stack([t,o,np.maximum(o,c),np.minimum(o,c),c,np.ones(n)*100,np.ones(n)*50])
        return b
    def test_core_parity(self):
        b=self.bars();w,v,_=build(b);C=p.daily_core(b)
        np.testing.assert_array_equal(C['base'],w['trend-asym__calendar'])
        np.testing.assert_array_equal(C['vol'],w['trend-asym__calendar']*np.where(v>.04,.5,1.))
    def test_intermediate_parity(self):
        b=self.bars();t=b[:,0].astype(int);rates={int(x):0.0001 for x in t[::8]};fr=np.array([rates.get(int(x),0.) for x in t])
        for h in (12,24,48,120):
            for d,a in ((30,5),(90,15)):
                x,_,_,_,_=it.plans(b,fr,np.zeros(len(b)),h,d,a,.008,'cash',.125);y=p.intermediate(b,rates,h,d,a,.008)
                for k in x:np.testing.assert_array_equal(x[k][:-120],y[k][:-120],err_msg=f'{h}/{d}/{k}')
    def test_fill(self):
        q={'mid':100.,'bid':99.,'ask':101.,'bid_size':10.,'ask_size':10.}
        r=p.fill_leg(2.,q,.004);self.assertAlmostEqual(r['cash_delta'],-202.);self.assertEqual(r['cost'],2.)
        with self.assertRaises(ValueError):p.fill_leg(11.,q,.004)
    def test_no_duplicate(self):
        spec={'rule':'test','fee':.008,'carry':False,'target':-.25};a=p.initial(spec,100.)
        f={'mid':100.,'bid':99.99,'ask':100.01,'bid_size':100.,'ask_size':100.,'received':100.}
        b=np.array([[0,100,100,100,100,1,1]],float)
        self.assertTrue(p.observe(a,spec,0,f,None,None,{}, {},b,100.))
        self.assertFalse(p.observe(a,spec,0,f,None,None,{}, {},b,101.))
        self.assertEqual(len(a['fills']),1);self.assertAlmostEqual(a['q'],-25.)
        self.assertAlmostEqual(a['observations'][-1]['equity'],9980.)
    def test_official_rest_recovery(self):
        import base64,hashlib,json,urllib.parse
        t=1797292800;slot=t+3600
        raw=json.dumps([[t*1000,'100','101','99','100','5',t*1000+3599999,'500',10,'2','200','0']]).encode()
        r={'url':'https://fapi.binance.com/fapi/v1/klines?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',interval='1h',endTime=slot*1000-1,limit=1000)),'closed_before':slot,'received_ts':slot+10,'sha256':hashlib.sha256(raw).hexdigest(),'raw_b64':base64.b64encode(raw).decode()}
        rows={}
        self.assertEqual(p.recover_rest_evidence(r,rows,slot),1)
        self.assertEqual(rows[t],(100.,101.,99.,100.,500.,200.))
        self.assertEqual(p.recover_rest_evidence(r,rows,slot),0)
        with self.assertRaises(ValueError):p.recover_rest_evidence(dict(r,sha256='bad'),{},slot)
        with self.assertRaises(ValueError):p.recover_rest_evidence(r,{},t)
        with self.assertRaises(ValueError):p.recover_rest_evidence(r,{t:(101.,101.,99.,100.,500.,200.)},slot)
    def test_quarter_archive_recovery(self):
        import io,zipfile
        day=1797292800
        def archive(n):
            lines=[]
            for i in range(n):
                t=day+i*900
                lines.append(','.join(map(str,[t*1000,'100','101','99','100','5',(t+900)*1000-1,'125.125',10,'2','50.25','0'])))
            b=io.BytesIO()
            with zipfile.ZipFile(b,'w') as z:z.writestr('BTCUSDT-15m.csv','\n'.join(lines))
            return b.getvalue()
        expected=(100.,101.,99.,100.,500.5,201.)
        rows,n=p.quarter_archive_rows(archive(96),day,{day:expected})
        self.assertEqual(n,1)
        self.assertEqual(len(rows),24)
        self.assertEqual(rows[day+3600],expected)
        with self.assertRaises(ValueError):p.quarter_archive_rows(archive(95),day,{day:expected})
        with self.assertRaises(ValueError):p.quarter_archive_rows(archive(96),day,{})
        with self.assertRaises(ValueError):p.quarter_archive_rows(archive(96),day,{day:(100.,101.,99.,100.,500.,201.)})
if __name__=='__main__':unittest.main()


