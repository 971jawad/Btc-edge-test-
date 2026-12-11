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
if __name__=='__main__':unittest.main()
