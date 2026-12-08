import unittest
from unittest.mock import patch
import recovered_forward as f
class RecoveredTests(unittest.TestCase):
    def test_flow_windows(self):
        t=100*f.H; bars={k:(100.,10.,6.) for k in range(t-73*f.H,t-f.H,f.H)}
        bars[t-2*f.H]=(99.,10.,6.)
        z=f.signal(bars,t)
        self.assertEqual(z['short_flow'],46.)
        self.assertEqual(z['long_flow'],142.)
        self.assertTrue(z['active'])
    def test_strict_gates(self):
        t=100*f.H; b={k:(100.,10.,5.) for k in range(t-73*f.H,t-f.H,f.H)}
        self.assertFalse(f.signal(b,t)['active'])
    def test_targets(self):
        z=dict(core=True,arm=False,cycle=True,bear=False)
        self.assertEqual(f.targets(z,False,False),dict(uds=.5,ofac=0.))
        z['bear']=True
        self.assertEqual(f.targets(z,True,False),dict(uds=-.25,ofac=1.))
        z.update(bear=False,cycle=False)
        self.assertEqual(f.targets(z,True,True),dict(uds=0.,ofac=1.))
    def test_paper_short_and_duplicate(self):
        s=f.new(); t=1796768000
        z=dict(core=False,arm=False,cycle=False,bear=True)
        self.assertTrue(f.apply(s,t,99.,101.,z))
        a=s['accounts']['UDS-LS25-Recovered-v1-40bp']
        self.assertLess(a['units'],0)
        self.assertEqual(a['fills'],1)
        self.assertFalse(f.apply(s,t,99.,101.,z))
        self.assertTrue(f.apply(s,t+3600,99.,101.,z))
        self.assertGreater(a['funding'],0)
    def test_cash_and_expiry(self):
        s=f.new(); t=1796768000
        s['ofac_until']=t+3600
        z=dict(core=False,arm=False,cycle=False,bear=False)
        f.apply(s,t,99.,101.,z)
        a=s['accounts']['OFAC-7-Recovered-v1-40bp']
        self.assertGreater(a['units'],0)
        self.assertGreaterEqual(a['cash'],-1e-8)
        f.apply(s,t+3600,99.,101.,z)
        self.assertEqual(a['units'],0.)
    def test_daily_flow_retry(self):
        s=f.new(); t=1796768000
        with patch.object(f.ff,'futures_signal',side_effect=ValueError('missing')),patch.object(f,'fetch_flow',side_effect=ValueError('missing')):
            f.collect(s,t)
        self.assertIsNone(s['last_flow_day'])
        self.assertIsNone(s['ofac_until'])
        self.assertIn('awaiting source',s['status']['flow'])
if __name__=='__main__': unittest.main()
