import unittest, math, tempfile, pathlib, json
import cao50_forward as c

class Tests(unittest.TestCase):
    def test_ofac_windows_and_thresholds(self):
        t=c.START
        rows={t-i*c.H:[100.0,10.0,8.0] for i in range(2,74)}
        rows[t-73*c.H][0]=110.
        z=c.ofac(rows,t)
        self.assertEqual(z['flow24'],23*6)
        self.assertEqual(z['flow72'],71*6)
        self.assertTrue(z['entry'])
        rows[t-2*c.H][0]=110.
        self.assertFalse(c.ofac(rows,t)['entry'])
        del rows[t-3*c.H]
        with self.assertRaises(ValueError):c.ofac(rows,t)
    def test_seven_day_hold(self):
        t=c.START
        rows={t-i*c.H:[100.,10.,8.] for i in range(2,74)}
        rows[t-73*c.H][0]=110.
        a=c.replay_ofac(t,rows,[],{})
        self.assertTrue(a['active']);self.assertEqual(a['until'],t+7*c.D)
        a=c.replay_ofac(t+6*c.D,{},[],a)
        self.assertTrue(a['active']);self.assertEqual(a['last_day'],t+6*c.D)
    def test_trade_cost_and_weight(self):
        a=c.initial(); q={'mid':100.,'bid':99.99,'ask':100.01,'bid_size':200.,'ask_size':200.,'quote_utc':c.utc(c.START)}
        tar={'CAO50':.125,'core-only':0.,'cycle-only':0.,'buy-hold':1.,'cash':0.}
        b,f=c.trade(a,tar,q)
        for name, cost in [('CAO50-40bp',.004),('CAO50-80bp',.008),('buy-hold-80bp',.008)]:
            x=b[name]; eq=x['cash']+x['btc']*100.
            self.assertAlmostEqual(x['btc']*100/eq,tar[c.MODELS[name][0]])
            fill=next(y for y in f if y['account']==name)
            self.assertAlmostEqual(fill['spread_cost_usd']+fill['residual_cost_usd'],fill['all_in_cost_usd'])
            self.assertAlmostEqual(10000-eq,abs(x['btc'])*100*cost)
        self.assertEqual(a['CAO50-40bp']['btc'],0)
        z,f2=c.trade(b,{n:0. for n in tar},q)
        self.assertEqual(z['CAO50-40bp']['btc'],0)
        self.assertEqual(z['CAO50-40bp']['closed_trades'],1)
    def test_final_public_stream_requires_exact_hour_and_hash(self):
        t=c.START; old=c.P; old_now=c.now
        try:
            with tempfile.TemporaryDirectory() as d:
                c.P=pathlib.Path(d); c.now=lambda:t+c.H+15
                base=c.P/'cao50-feed';base.mkdir()
                z={'e':'kline','s':'BTCUSDT','E':(t+c.H)*1000,'k':{'s':'BTCUSDT','i':'1h','x':True,'t':t*1000,'T':(t+c.H)*1000-1,'c':'100','q':'10','Q':'8'}}
                raw=json.dumps(z)
                item={'source':'wss://fstream.binance.com/market/ws/btcusdt@kline_1h','received_ts':t+c.H+1,'open_ts':t,'raw_sha256':c.sha(raw.encode()),'raw_message':raw,'received_utc':c.utc(t+c.H+1),'request_utc':c.utc(t+c.H-60)}
                p=base/(str(t)+'.json');p.write_text(json.dumps(item))
                rows={};ev=[]
                self.assertTrue(c.stream_futures(t+c.H,ev,rows))
                self.assertEqual(rows[t],[100,10,8])
                self.assertEqual(len(ev),1)
                z['k']['x']=False;raw=json.dumps(z)
                item.update(raw_message=raw,raw_sha256=c.sha(raw.encode()))
                p.write_text(json.dumps(item))
                with self.assertRaises(ValueError):c.stream_futures(t+c.H,[],{})
                p.unlink()
                with self.assertRaises(ValueError):c.stream_futures(t+c.H,[],{})
        finally:c.P=old;c.now=old_now
    def test_same_hour_recovery_retains_gap_without_credit(self):
        old=c.LEDGER; t=c.START; spec='frozen'
        try:
            with tempfile.TemporaryDirectory() as d:
                c.LEDGER=pathlib.Path(d)/'ledger'
                base={'slot':t,'registered_protocol_sha256':spec,'strict_required_sources':True}
                gap=dict(base,status='DATA_GAP_NO_FILL',attempt_utc=c.utc(t+10),prev_sha256=None,coverage_credit=True)
                gap['record_sha256']=c.sha(c.canonical(gap))
                recovered=dict(base,status='RESUMED_AFTER_GAP',attempt_utc=c.utc(t+20),prev_sha256=gap['record_sha256'],same_hour_recovery_attempt=True,coverage_credit=False)
                recovered['record_sha256']=c.sha(c.canonical(recovered))
                c.LEDGER.write_text(json.dumps(gap)+'\n'+json.dumps(recovered)+'\n')
                self.assertEqual(len(c.history()),2)
                self.assertEqual(c.verified_coverage(c.history(),spec),0)
                self.assertTrue(c.same_hour_retry(gap,t,spec))
                self.assertFalse(c.same_hour_retry(recovered,t,spec))
                self.assertFalse(c.same_hour_retry(gap,t+c.H,spec))
                fresh=dict(base,slot=t+c.H,status='VERIFIED_OBSERVATION',coverage_credit=True)
                self.assertEqual(c.verified_coverage([gap,recovered,fresh,fresh],spec),1)
                bad=dict(recovered);bad.pop('record_sha256');bad['coverage_credit']=True
                bad['record_sha256']=c.sha(c.canonical(bad))
                c.LEDGER.write_text(json.dumps(gap)+'\n'+json.dumps(bad)+'\n')
                with self.assertRaises(ValueError):c.history()
        finally:c.LEDGER=old
    def test_ledger_tamper(self):
        old=c.LEDGER
        try:
            with tempfile.TemporaryDirectory() as d:
                c.LEDGER=pathlib.Path(d)/'ledger'
                r={'slot':c.START,'prev_sha256':None,'status':'DATA_GAP_NO_FILL'}
                r['record_sha256']=c.sha(c.canonical(r))
                c.LEDGER.write_text(json.dumps(r)+'\n')
                self.assertEqual(len(c.history()),1)
                r['status']='VERIFIED_OBSERVATION'
                c.LEDGER.write_text(json.dumps(r)+'\n')
                with self.assertRaises(ValueError):c.history()
        finally:c.LEDGER=old
if __name__=='__main__': unittest.main()
