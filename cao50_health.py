"""Independent CAO50 operational audit. Read-only: never trade, backfill or edit the ledger."""
import datetime as dt, json, math, pathlib
import cao50_forward as c
SPEC='17dfa53dd2b5fe96620db5875ef1447dffde0133eb28fc2ad6a8ae1f50fe3089'
URL='wss://fstream.binance.com/market/ws/btcusdt@kline_1h'
VALID=('VERIFIED_OBSERVATION','RESUMED_AFTER_GAP')
def ts(s):return dt.datetime.fromisoformat(s).timestamp()
def read_feed(path,opening,asof):
    r=json.loads(path.read_text()); raw=r['raw_message']; z=json.loads(raw); k=z['k']
    received=float(r['received_ts']); event=int(z['E'])
    if r['source']!=URL or c.sha(raw.encode())!=r['raw_sha256']:raise ValueError('source or checksum mismatch')
    if z['e']!='kline' or z['s']!='BTCUSDT' or k['s']!='BTCUSDT' or k['i']!='1h' or k['x'] is not True:raise ValueError('wrong or nonfinal candle')
    if not (r['open_ts']==opening and int(k['t'])==opening*1000 and int(k['T'])==(opening+c.H)*1000-1 and int(k['T'])<=event<=received*1000+5000 and received*1000-event<=120000 and abs(ts(r['received_utc'])-received)<.00001 and ts(r['request_utc'])<=received<=asof):raise ValueError('invalid timestamps')
    o,h,l,cl,v,q,b=map(float,[k[x] for x in ('o','h','l','c','v','q','Q')])
    if not (all(math.isfinite(x) for x in (o,h,l,cl,v,q,b)) and 0<l<=min(o,cl)<=max(o,cl)<=h and v>=0 and 0<=b<=q):raise ValueError('invalid candle values')
    return r
def audit(asof=None):
    asof=c.now() if asof is None else asof
    # Give publication ten minutes, but never treat absent data as observed.
    current=int(asof)//c.H*c.H
    mature=current if asof-current>=600 else current-c.H
    slots=list(range(c.START,mature+c.H,c.H)); feed={}; invalid=[]
    base=c.P/'cao50-feed'
    for p in sorted(base.glob('*.json')):
        try:
            opening=int(p.stem)
            if opening+c.H>current:raise ValueError('future candle')
            feed[opening+c.H]=read_feed(p,opening,asof)
        except Exception as e:invalid.append({'file':p.name,'error':str(e)})
    hist=c.history()
    spec_ok=c.sha((c.P/'frozen/cao50/forward_protocol.json').read_bytes())==SPEC
    accounts=c.initial(); verified=[]; issues=[]; audited=[]
    for r in hist:
        if not (r.get('strict_required_sources') is True and r.get('registered_protocol_sha256')==SPEC):continue
        try:
            if r['status'] not in VALID:
                if r['fills'] or r['accounts']!=accounts:raise ValueError('gap changed holdings')
                continue
            if r['errors'] or not r.get('binance_latest_hour_verified') or not r.get('binance_signal_inputs_verified'):raise ValueError('required source gate')
            if 'spot_hourly' not in r or not any(x.get('http_status')==200 and x.get('url','').startswith('https://www.bitstamp.net/api/v2/ohlc/btcusd/') for x in r['sources']):raise ValueError('spot OHLC evidence absent')
            if not any(x.get('http_status')==200 and x.get('url')=='https://www.bitstamp.net/api/v2/order_book/btcusd/' for x in r['sources']):raise ValueError('executable quote source absent')
            q=r['quote']; attempt=ts(r['attempt_utc']); decision=ts(r['decision_utc']); receipt=ts(q['receipt_utc']); done=ts(r['completed_utc'])
            if not (r['slot']<=attempt<=decision<=receipt<=done<r['slot']+c.H and -5<=receipt-q['quote_ts']<=120 and abs(receipt-q['quote_ts']-q['quote_age_s'])<.001 and 0<q['bid']<=q['ask']):raise ValueError('quote chronology')
            if r.get('binance_live_transport')=='official final websocket':
                f=feed.get(r['slot'])
                if not f or f['received_ts']>decision or not any(x.get('sha256')==f['raw_sha256'] for x in r['sources']):raise ValueError('missing matching observed final candle')
            elif r.get('binance_live_transport')=='official REST':
                if not any(x.get('http_status')==200 and x.get('url','').startswith('https://fapi.binance.com/fapi/v1/klines?') for x in r['sources']):raise ValueError('REST evidence absent')
            else:raise ValueError('unrecognized live transport')
            z=r['model']; o=r['ofac_replay']['active']
            target=.5 if z['cycle'] and z['arm'] else .125 if o else 0.
            targets={'CAO50':target,'core-only':.5 if z['cycle'] and z['arm'] else 0.,'cycle-only':.5 if z['cycle'] else 0.,'buy-hold':1.,'cash':0.}
            if r['targets']!=targets:raise ValueError('target mismatch')
            next_accounts,fills=c.trade(accounts,targets,q)
            if next_accounts!=r['accounts'] or fills!=r['fills']:raise ValueError('accounting replay mismatch')
            accounts=next_accounts
            audited.append(r['slot'])
            if r.get('coverage_credit',True):verified.append(r['slot'])
        except Exception as e:
            issues.append({'slot':r['slot_utc'],'record':r['record_sha256'],'error':str(e)})
    def coverage(s):
        missing=[x for x in s if x not in feed]
        return {'eligible':len(s),'observed_final_candles':len(s)-len(missing),'fraction':(len(s)-len(missing))/len(s) if s else None,'missing_slots_utc':[c.utc(x) for x in missing]}
    recent=list(range(max(c.START,mature-23*c.H),mature+c.H,c.H))
    report={'audit_utc':c.utc(asof),'frozen_protocol_hash_pass':spec_ok,'ledger_chain_pass':True,'ledger_records':len(hist),'invalid_feed_records':invalid,'accounting_issues':issues,'final_websocket_coverage_since_registration':coverage(slots),'final_websocket_coverage_last_24_mature_hours':coverage(recent),'latest_mature_hour_utc':c.utc(mature),'latest_mature_hour_captured':mature in feed,'last_final_candle_utc':c.utc(max(feed)) if feed else None,'audited_compliant_observation_slots':len(set(audited)),'credited_verified_slots':len(set(verified)),'last_compliant_observation_utc':c.utc(max(audited)) if audited else None,'eligible_observation_hours':len(slots),'credited_coverage':len(set(verified)&set(slots))/len(slots) if slots else None,'accounts':accounts,'scope':'Independent timestamp, checksum, target and accounting audit; REST response hashes are metadata, not independently retained raw bodies. OFREV is external and not certified by this audit. Historical gaps remain missing.'}
    report['continuous_final_coverage_last_24h']=len(recent)==24 and all(x in feed for x in recent) and not invalid
    report['execution_audit_pass']=bool(audited) and not issues and not invalid and spec_ok
    return report
if __name__=='__main__':
    print(json.dumps(audit(),indent=2,allow_nan=False))
