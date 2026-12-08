import unittest
import analytics as a
def ledger(fills, prices):
    name='test'; cash=10000.; qty=0.; fees=0.; funding=0.; marks=[]; peak=10000.; dd=0.; last=None
    for t,p in prices:
        if last and qty<0:
            c=abs(qty)*(last[1]+p)/2*.0003*(t-last[0])/86400
            funding+=c;cash-=c
        for f in fills:
            if f['ts']==t:
                cash-=f['units']*f['price']+f['fee'];qty+=f['units'];fees+=f['fee']
        e=cash+qty*p;peak=max(peak,e);dd=max(dd,1-e/peak)
        marks.append(dict(ts=t,bid=p,ask=p,equity={name:e}));last=(t,p)
    return dict(accounts={name:dict(cash=cash,units=qty,fees=fees,funding=funding,dd=dd,target=0)},events=fills,marks=marks,last_mid=prices[-1][1],last_ts=prices[-1][0])
def fill(t,q,p,fee=1.):return dict(ts=t,account='test',kind='simulated_fill',units=q,price=p,fee=fee)
class AttributionTests(unittest.TestCase):
    def test_long_open(self):
        x,_,_=a.attribute(ledger([fill(1,2,100)],[(1,100),(3601,110)]),'test','core')
        self.assertTrue(x['reconciled']);self.assertAlmostEqual(x['net_unrealized'],19);self.assertEqual(x['closed_trades'],0)
    def test_long_close(self):
        x,f,c=a.attribute(ledger([fill(1,2,100),fill(3601,-2,110)],[(1,100),(3601,110)]),'test','core')
        self.assertTrue(x['reconciled']);self.assertAlmostEqual(x['net_realized'],18);self.assertEqual(c[0]['net_pnl'],18);self.assertEqual(x['win_rate'],1)
    def test_partial(self):
        x,f,c=a.attribute(ledger([fill(1,2,100,2),fill(3601,-1,110)],[(1,100),(3601,110)]),'test','core')
        self.assertTrue(x['reconciled']);self.assertAlmostEqual(x['net_realized'],8);self.assertAlmostEqual(x['net_unrealized'],9)
    def test_reversal(self):
        x,f,c=a.attribute(ledger([fill(1,2,100,2),fill(3601,-3,110,3)],[(1,100),(3601,110),(7201,105)]),'test','core')
        self.assertTrue(x['reconciled']);self.assertEqual(c[0]['net_pnl'],16);self.assertEqual(x['position'],'short');self.assertGreater(x['funding'],0)
    def test_cash(self):
        x,_,_=a.attribute(ledger([],[(1,100),(3601,110)]),'test','core')
        self.assertTrue(x['reconciled']);self.assertEqual(x['net_pnl'],0);self.assertIsNone(x['win_rate']);self.assertIsNone(x['risk']['sharpe'])
    def test_hac(self):
        x=[(i%11-5)/100 for i in range(200)];y=[.001+.4*v+((i%3)-1)*.0001 for i,v in enumerate(x)]
        h=a.hac(y,x,7);self.assertAlmostEqual(h['beta'],.4,places=3);self.assertAlmostEqual(h['alpha_annual'],.365,places=3)
if __name__=='__main__':unittest.main()
