import unittest
from unittest.mock import patch
import frozen_forward as f
class FrozenTests(unittest.TestCase):
    def test_cash_and_full(self):
        s=f.new(); n='OFREV-40bp'; f.trade(s,n,1,100,99,101,0)
        self.assertAlmostEqual(s['accounts'][n]['cash'],0,places=7)
        self.assertAlmostEqual(s['accounts'][n]['units'],10000/(101*1.004))
        f.trade(s,n,0,101,99,101,0)
        self.assertEqual(s['accounts'][n]['units'],0)
    def test_partial_self_financing(self):
        s=f.new(); n='BACM-v3-40bp'; f.trade(s,n,.5,100,99,101,0)
        a=s['accounts'][n]; self.assertAlmostEqual(a['units']*101/(a['cash']+a['units']*101),.5)
    def test_frozen_signal(self):
        t=168*f.HOUR; bars={(t+k*f.HOUR)*1000:(100,40 if k>=-24 else 70) for k in range(-168,-1)}
        self.assertTrue(f.baseline.signal(bars,t*1000)[2])
    def test_missing_data_cash(self):
        t=1796774400; t=f.day(t); s=f.new()
        with patch.object(f,'futures_signal',side_effect=ValueError('missing')),patch.object(f,'clocks',return_value=(True,True)),patch.object(f,'snapshot',return_value={'for_day':t+f.DAY,'observed_utc':t+10,'errors':{'macro':'missing'}}):
            f.observe(s,t+20,99,101,[],now=t+20)
        self.assertEqual(s['accounts']['BACM-v3-40bp']['target'],0)
        self.assertFalse(f.observe(s,t+20,99,101,[],now=t+20))
    def test_clock_bear(self):
        t=int(f.dt.datetime(2026,12,9,tzinfo=f.dt.timezone.utc).timestamp())
        self.assertFalse(f.clocks([[t-f.DAY,100,102,99,101,1]],t)[0])
if __name__=='__main__': unittest.main()
