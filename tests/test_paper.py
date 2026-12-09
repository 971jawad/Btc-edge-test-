import unittest
import paper
from unittest.mock import patch

class PaperTests(unittest.TestCase):
    def setUp(self):
        self.s=paper.new_state(); self.t=1700006400; self.targets=dict(core=.5,wco=.625,arm=.5,cycle=.5,short=0.,hold=1.,cash=0.)
    def observe(self,t,b=99.,a=101.,target=None): return paper.observe(self.s,t,b,a,target or self.targets)
    def test_accounting(self):
        self.observe(self.t); a=self.s['accounts']['CA-LS25-R10']; self.assertAlmostEqual(a['units'],50); self.assertAlmostEqual(a['cash'],4909.6); self.assertAlmostEqual(paper.equity(a,100),9909.6)
    def test_spot_buy_hold_fully_cash_funded(self):
        self.observe(self.t)
        a=self.s['accounts']['BTC-buy-hold']
        self.assertGreaterEqual(a['cash'],-1e-8)
        self.assertAlmostEqual(a['units'],10000/(101*1.008))
    def test_legacy_cash_repair_preserves_old_event(self):
        self.observe(self.t)
        a=self.s['accounts']['BTC-buy-hold']
        a['cash']=-80.; a['units']=100.; a['target']=1.
        before=list(self.s['events'])
        self.observe(self.t+3600)
        self.assertGreaterEqual(a['cash'],0)
        self.assertLess(a['units'],100.)
        self.assertEqual(self.s['events'][:len(before)],before)
        self.assertTrue(a['legacy_accounting_repair']['prior_performance_not_valid_for_unlevered_benchmark'])
        self.assertTrue(any(e.get('reason')=='legacy_cash_deficit_repair' for e in self.s['events']))
    def test_duplicate(self):
        self.assertTrue(self.observe(self.t)); n=len(self.s['events']); self.assertFalse(self.observe(self.t)); self.assertEqual(n,len(self.s['events']))
    def test_limit_no_same_tick(self):
        self.observe(self.t); a=self.s['accounts']['ETX-1-quote-challenger']; self.assertEqual(a['units'],0); self.assertIsNotNone(a['pending']); self.observe(self.t+3600,97,98); self.assertIsNone(a['pending']); self.assertGreater(a['units'],0)
    def test_limit_timeout(self):
        self.observe(self.t); self.observe(self.t+13*3600,102,103); a=self.s['accounts']['ETX-1-quote-challenger']; self.assertIsNone(a['pending']); self.assertTrue(any(e.get('reason')=='deadline_market' for e in self.s['events']))
    def test_short_funding_and_gap(self):
        self.targets['core']=-.25; self.observe(self.t); self.observe(self.t+paper.DAY); a=self.s['accounts']['CA-LS25-R10']; self.assertAlmostEqual(a['funding'],.75); self.assertTrue(any(e['kind']=='observation_gap' for e in self.s['events']))
    def test_cancel_pending_on_flip(self):
        self.observe(self.t); self.targets['core']=-.25; self.observe(self.t+3600); a=self.s['accounts']['ETX-1-quote-challenger']; self.assertIsNone(a['pending']); self.assertLess(a['units'],0)
    def test_cash_control(self):
        self.observe(self.t); self.observe(self.t+3600,149,151); self.assertEqual(paper.equity(self.s['accounts']['Cash'],150),paper.INITIAL)
    def test_bad_bar(self): self.assertFalse(paper.valid_bar([0,100,90,80,100,1]))
    def test_gap_rejected(self):
        with patch.object(paper,'FIRST',0),patch.object(paper,'get_json',return_value={'data':{'ohlc':[]}}):
            with self.assertRaises(ValueError): paper.refresh([],paper.DAY*2)
    def test_revision_rejected(self):
        b=[0,100.,110.,90.,105.,1.]; raw={'data':{'ohlc':[dict(timestamp='0',open='100',high='110',low='90',close='106',volume='1')]}}
        with patch.object(paper,'FIRST',0),patch.object(paper,'get_json',return_value=raw):
            with self.assertRaises(ValueError): paper.refresh([b],paper.DAY)
    def test_signal_no_current_day(self):
        start=int(paper.dt.datetime(2024,1,1,tzinfo=paper.dt.timezone.utc).timestamp()); bars=[[start+i*paper.DAY,100+i,102+i,99+i,101+i,1] for i in range(160)]; t=start+160*paper.DAY
        a=paper.signals(bars,t); self.assertEqual(a['core'],.5); self.assertEqual(a['cash'],0)
    def test_signal_bear(self):
        start=int(paper.dt.datetime(2026,1,1,tzinfo=paper.dt.timezone.utc).timestamp()); bars=[[start+i*paper.DAY,100+i,102+i,99+i,101+i,1] for i in range(160)]; self.assertEqual(paper.signals(bars,start+160*paper.DAY)['core'],-.25)
if __name__=='__main__': unittest.main()
