"""BTC-CAO50-PROSPECTIVE-v1, read-only market data; independent paper observer.
No broker credentials, orders, shorts, leverage, historical fills or changes to other strategies.
"""
import csv, datetime as dt, hashlib, io, json, math, os, pathlib, statistics, time, urllib.request, urllib.parse, urllib.error, zipfile, copy
P=pathlib.Path(__file__).resolve().parent
H=3600; D=86400; UTC=dt.timezone.utc
START=int(dt.datetime(2026,12,9,tzinfo=UTC).timestamp())
PEAK_START=int(dt.datetime(2019,5,3,tzinfo=UTC).timestamp())
VERSION='BTC-CAO50-PROSPECTIVE-v1'
MODELS={f'{n}-{c}bp':(n,c/10000) for n in ('CAO50','core-only','cycle-only','buy-hold','cash') for c in (40,80)}
LEDGER=P/'cao50-ledger.jsonl'; SUMMARY=P/'cao50-summary.json'
def utc(t): return dt.datetime.fromtimestamp(t,UTC).isoformat()
def now(): return time.time()
def sha(x): return hashlib.sha256(x).hexdigest()
def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def req(url,evidence):
    for i in range(3):
        t=now()
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'CAO50-read-only/1'}),timeout=15) as f:
                raw=f.read(); status=f.status
            evidence.append({'url':url,'request_utc':utc(t),'received_utc':utc(now()),'latency_s':now()-t,'http_status':status,'sha256':sha(raw)})
            return raw
        except Exception as e:
            evidence.append({'url':url,'request_utc':utc(t),'received_utc':utc(now()),'latency_s':now()-t,'error':str(e)})
            if isinstance(e,urllib.error.HTTPError) and e.code in (403,404,451): raise
            if i==2: raise
            time.sleep(2**i)
def parse_spot(raw,step):
    out={}
    for r in json.loads(raw)['data']['ohlc']:
        t=int(r['timestamp']); a=[float(r[k]) for k in ('open','high','low','close','volume')]
        assert t%step==0 and all(math.isfinite(x) for x in a) and 0<a[2]<=min(a[0],a[3])<=max(a[0],a[3])<=a[1] and a[4]>=0
        assert t not in out or out[t]==a
        out[t]=a
    return out
def bitstamp(step,start,end,ev):
    assert start<=end
    url='https://www.bitstamp.net/api/v2/ohlc/btcusd/?'+urllib.parse.urlencode(dict(step=step,limit=(end-start)//step+1,start=start,end=end+step-1,exclude_current_candle='true'))
    rows=parse_spot(req(url,ev),step)
    need=set(range(start,end+step,step))
    if not need<=set(rows): raise ValueError('incomplete Bitstamp OHLC window')
    return {t:rows[t] for t in sorted(need)}
def daily(today,ev):
    # Registered protocol: use hourly-derived UTC daily closing marks, not native daily candles.
    path=P/'cao50-hourly-derived-daily.json'
    rows={int(k):v for k,v in json.loads(path.read_text()).items()} if path.exists() else {}
    first=PEAK_START-D
    if rows:
        if set(rows)!=set(range(first,max(rows)+D,D)): raise ValueError('hourly-derived cache gap')
        if max(rows)>=today: raise ValueError('future daily cache')
    start=max(first,max(rows)-D) if rows else first
    for a in range(start,today,40*D):
        b=min(today,a+40*D)
        hourly=bitstamp(H,a,b-H,ev)
        for day in range(a,b,D):
            candles=[hourly[t] for t in range(day,day+D,H)]
            v=[candles[0][0],max(x[1] for x in candles),min(x[2] for x in candles),candles[-1][3],sum(x[4] for x in candles)]
            if day in rows and rows[day]!=v: raise ValueError('hourly-derived daily revision')
            rows[day]=v
        # Persist only validated completed contiguous history.
        path.write_text(json.dumps(rows,separators=(',',':'))+'\n')
    if set(rows)!=set(range(first,today,D)): raise ValueError('incomplete hourly-derived daily history')
    return rows
def known_halving(slot,ev):
    # Prior known block 840000; future halvings are accepted only after public chain verification.
    last=dt.date(2024,4,20)
    if dt.datetime.fromtimestamp(slot,UTC).year<2027: return last
    base='https://blockstream.info/api/'
    tip=int(req(base+'blocks/tip/height',ev).decode().strip())
    for height in range(1050000,tip+1,210000):
        block_hash=req(base+'block-height/'+str(height),ev).decode().strip()
        block=json.loads(req(base+'block/'+block_hash,ev))
        if block['height']!=height or block['id']!=block_hash: raise ValueError('halving block identity mismatch')
        if int(block['timestamp'])<=slot:
            last=dt.datetime.fromtimestamp(int(block['timestamp']),UTC).date()
    return last
def arm_cycle(rows,slot,ev=None):
    today=slot//D*D; last=today-D
    arm_last=last if slot>=today+H else last-D
    closes=[(t+D,r[3]) for t,r in sorted(rows.items()) if t<=last]
    prices=[p for t,p in closes if t<=arm_last+D]
    active=False; m=sma=None
    for i in range(89,len(prices)):
        p=prices[i]; rets=[math.log(b/a) for a,b in zip(prices[i-30:i],prices[i-29:i+1])]
        sd=statistics.pstdev(rets)
        if sd==0: raise ValueError('zero ARM variance')
        m=sum(rets)/(sd*math.sqrt(30)); sma=statistics.fmean(prices[i-89:i+1])
        if m>.5 and p>sma: active=True
        elif m<0 or p<=sma: active=False
    if m is None: raise ValueError('ARM warmup missing')
    peak=max(p for t,p in closes); peak_t=next(t for t,p in closes if p==peak)
    date=dt.datetime.fromtimestamp(today,UTC).date()
    halving=known_halving(slot,ev if ev is not None else [])
    # Do not project an unobserved future halving.
    age=(date-halving).days
    dd=closes[-1][1]/peak-1; pkage=(today-peak_t)//D
    cycle=date.year%4!=2 and not 540<=age<905 and not(age>=540 and dd<=-.2 and pkage<364)
    return {'arm':active,'arm_close':prices[-1],'momentum':m,'sma90':sma,'arm_update_utc':utc(arm_last+D+H),'cycle':cycle,'halving_age_days':age,'daily_close':closes[-1][1],'daily_peak':peak,'daily_drawdown':dd,'peak_age_days':pkage}
def add_futures(rows,items):
    for r in items:
        if not r or not str(r[0]).isdigit(): continue
        ms=int(r[0]); t=ms//1000
        assert ms%3600000==0 and int(r[6])==ms+3599999 and len(r)>=11
        c,v,b=map(float,(r[4],r[7],r[10]))
        assert all(math.isfinite(x) for x in (c,v,b)) and c>0 and 0<=b<=v
        x=[c,v,b]
        if t in rows and rows[t]!=x: raise ValueError('futures candle revision')
        rows[t]=x
def live_futures(slot,ev,rows):
    url='https://fapi.binance.com/fapi/v1/klines?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',interval='1h',endTime=slot*1000-1,limit=200))
    raw=req(url,ev); tmp={}; add_futures(tmp,json.loads(raw))
    if not set(range(slot-168*H,slot,H))<=set(tmp): raise ValueError('incomplete current USD-M hourly window')
    for t,v in tmp.items():
        if t in rows and rows[t]!=v: raise ValueError('live/archive candle conflict')
        rows[t]=v
    return True
def stream_futures(slot,ev,rows):
    """Read only actual final public-stream observations recorded before this decision."""
    base=P/'cao50-feed'; received_now=now(); count=0
    for t in range(slot-168*H,slot,H):
        path=base/(str(t)+'.json')
        if not path.exists(): continue
        item=json.loads(path.read_text()); raw=item['raw_message']; z=json.loads(raw); k=z['k']
        received=float(item['received_ts']); event=int(z['E'])
        if item['source']!='wss://fstream.binance.com/market/ws/btcusdt@kline_1h' or sha(raw.encode())!=item['raw_sha256']: raise ValueError('stream provenance mismatch')
        if z['e']!='kline' or z['s']!='BTCUSDT' or k['s']!='BTCUSDT' or k['i']!='1h' or k['x'] is not True: raise ValueError('unclosed or wrong stream candle')
        if item['open_ts']!=t or int(k['t'])!=t*1000 or int(k['T'])!=(t+H)*1000-1 or not int(k['T'])<=event<=received*1000+5000 or received*1000-event>120000 or received>received_now: raise ValueError('invalid observed stream timestamps')
        v=[float(k['c']),float(k['q']),float(k['Q'])]
        if not all(math.isfinite(x) for x in v) or not v[0]>0 or not 0<=v[2]<=v[1]: raise ValueError('invalid stream data')
        if t in rows and rows[t]!=v: raise ValueError('REST/stream candle conflict')
        rows[t]=v; count+=1
        ev.append({'url':item['source'],'transport':'final public websocket','candle_open_utc':utc(t),'exchange_event_utc':utc(event/1000),'request_utc':item['request_utc'],'received_utc':item['received_utc'],'sha256':item['raw_sha256']})
    if slot-H not in rows: raise ValueError('latest completed hourly futures candle not observed on public stream')
    if count==0: raise ValueError('no final stream evidence')
    return True
def archive(day,ev,rows):
    stamp=dt.datetime.fromtimestamp(day,UTC).date().isoformat()
    u='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-'+stamp+'.zip'
    raw=req(u,ev); digest=req(u+'.CHECKSUM',ev).decode().split()[0].lower()
    if sha(raw)!=digest: raise ValueError('archive checksum mismatch')
    tmp={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.namelist())!=1: raise ValueError('archive structure')
        add_futures(tmp,csv.reader(io.StringIO(z.read(z.namelist()[0]).decode('utf-8-sig'))))
    if set(tmp)!=set(range(day,day+D,H)): raise ValueError('incomplete archive')
    for t,v in tmp.items():
        if t in rows and rows[t]!=v: raise ValueError('futures candle conflict')
        rows[t]=v
def ofac(rows,t):
    needed=set(range(t-73*H,t-H,H))
    if not needed<=set(rows): raise ValueError('missing exact OFAC window')
    f=lambda n:sum(2*rows[k][2]-rows[k][1] for k in range(t-n*H,t-H,H))
    a,b=f(24),f(72); c,d=rows[t-2*H][0],rows[t-73*H][0]
    return {'decision_utc':utc(t),'flow24':a,'flow72':b,'close_minus2h':c,'close_minus73h':d,'entry':a>0 and b>0 and c<d}
def replay_ofac(slot,rows,ev,prior):
    today=slot//D*D
    last=prior.get('last_day',START-D); until=prior.get('until',0); latest=prior.get('last_condition')
    for t in range(last+D,today+D,D):
        if t>=until:
            need=set(range(t-73*H,t-H,H))
            for day in sorted({k//D*D for k in need-set(rows)}):
                archive(day,ev,rows)
            latest=ofac(rows,t)
            until=t+7*D if latest['entry'] else 0
        last=t
    return {'last_day':last,'until':until,'last_condition':latest,'active':today<until,'reconstructed':True}
def quote(ev):
    raw=req('https://www.bitstamp.net/api/v2/order_book/btcusd/',ev); got=now(); z=json.loads(raw)
    ts=float(z['microtimestamp'])/1e6 if 'microtimestamp' in z else float(z['timestamp'])
    bid,bsize=map(float,z['bids'][0]); ask,asize=map(float,z['asks'][0]); mid=(bid+ask)/2
    if not(0<bid<=ask and bsize>0 and asize>0 and all(map(math.isfinite,[bid,ask,bsize,asize,ts])) and -5<=got-ts<=120 and (ask-bid)/mid<=.008):
        raise ValueError('stale/invalid executable quote or spread exceeds 40bp half-side budget')
    return {'quote_utc':utc(ts),'quote_ts':ts,'receipt_utc':utc(got),'bid':bid,'ask':ask,'bid_size':bsize,'ask_size':asize,'mid':mid,'spread_bps':(ask-bid)/mid*10000,'quote_age_s':got-ts}
def initial():
    return {n:{'cash':10000.,'btc':0.,'target':0.,'fills':0,'entries':0,'closed_trades':0,'cost':0.,'turnover_usd':0.,'peak':10000.,'max_dd':0.} for n in MODELS}
def trade(accounts,targets,q):
    a=copy.deepcopy(accounts); fills=[]; mid=q['mid']
    for name,(model,cost) in MODELS.items():
        x=a[name]; w=targets[model]; q0=x['btc']; eq=x['cash']+q0*mid
        if eq<=0 or not 0<=w<=1: raise ValueError('invalid account')
        if x['target']!=w or abs(q0*mid/eq-w)>=.15:
            buying=w*eq/mid>q0
            q1=w*(eq+cost*mid*q0)/(mid*(1+w*cost)) if buying else w*(eq-cost*mid*q0)/(mid*(1-w*cost))
            q1=max(0.,q1); delta=q1-q0
            if abs(delta)*mid>1e-8:
                px=q['ask'] if delta>0 else q['bid']; size=q['ask_size'] if delta>0 else q['bid_size']
                if abs(delta)>size: raise ValueError('insufficient observed top-of-book size')
                spread_cost=abs(delta)*abs(px-mid); all_in=abs(delta)*mid*cost
                fee=max(0.,all_in-spread_cost)
                x['cash']-=delta*px+fee; x['btc']=q1
                if x['cash'] < -1e-6: raise ValueError('negative cash')
                x['cash']=max(0.,x['cash']); x['fills']+=1; x['cost']+=all_in; x['turnover_usd']+=abs(delta)*mid
                x['entries']+=int(q0==0 and q1>0); x['closed_trades']+=int(q0>0 and q1==0)
                fills.append({'account':name,'quote_utc':q['quote_utc'],'units_delta':delta,'price':px,'spread_cost_usd':spread_cost,'residual_cost_usd':fee,'all_in_cost_usd':all_in})
            x['target']=w
        eq=x['cash']+x['btc']*mid; x['peak']=max(x['peak'],eq); x['max_dd']=max(x['max_dd'],1-eq/x['peak'])
    return a,fills
def history():
    if not LEDGER.exists(): return []
    rows=[]; prev=None
    for line in LEDGER.read_text().splitlines():
        if not line: continue
        r=json.loads(line); h=r.pop('record_sha256')
        if r['prev_sha256']!=prev or sha(canonical(r))!=h: raise ValueError('ledger chain verification failed')
        if rows:
            p=rows[-1]
            if r['slot']<p['slot']: raise ValueError('nonmonotonic slot')
            if r['slot']==p['slot']:
                if not (r.get('same_hour_recovery_attempt') is True and p['status']=='DATA_GAP_NO_FILL' and
                        p.get('strict_required_sources') is True and r.get('strict_required_sources') is True and
                        r.get('registered_protocol_sha256')==p.get('registered_protocol_sha256') and
                        dt.datetime.fromisoformat(p['attempt_utc'])<dt.datetime.fromisoformat(r['attempt_utc']) and
                        int(dt.datetime.fromisoformat(r['attempt_utc']).timestamp())//H*H==r['slot'] and
                        r.get('coverage_credit') is False):
                    raise ValueError('invalid duplicate hour; only a new same-hour attempt after a gap is allowed')
        r['record_sha256']=h; rows.append(r); prev=h
    return rows
def verified_coverage(records,spec_sha):
    # A missed scheduled observation never earns retroactive coverage credit.
    return len({x['slot'] for x in records if x.get('registered_protocol_sha256')==spec_sha and
                x.get('strict_required_sources') is True and x.get('coverage_credit',True) is True and
                x['status'] in ('VERIFIED_OBSERVATION','RESUMED_AFTER_GAP')})
def same_hour_retry(prior,slot,spec_sha):
    return bool(prior and prior['slot']==slot and prior['status']=='DATA_GAP_NO_FILL' and
                prior.get('strict_required_sources') is True and prior.get('registered_protocol_sha256')==spec_sha)
def main():
    spec_path=P/'frozen/cao50/forward_protocol.json'
    spec_raw=spec_path.read_bytes()
    spec=json.loads(spec_raw)
    if spec['protocol_id']!=VERSION or spec['registered_utc_date']!='2026-12-08' or spec['first_eligible_utc']!='2026-12-09T00:00:00Z': raise ValueError('registered protocol mismatch')
    spec_sha=sha(spec_raw)
    if spec_sha!='17dfa53dd2b5fe96620db5875ef1447dffde0133eb28fc2ad6a8ae1f50fe3089': raise ValueError('frozen registered protocol hash changed')
    if os.getenv('TRADING_MODE','paper')!='paper': raise ValueError('paper only')
    t=now(); slot=int(t)//H*H; old=history()
    if slot<START: raise ValueError('before registration')
    prior=old[-1] if old else {}
    strict_rows=[x for x in old if x.get('registered_protocol_sha256')==spec_sha and x.get('strict_required_sources') is True]
    anchor=next((x for x in reversed(strict_rows) if x['status'] in ('VERIFIED_OBSERVATION','RESUMED_AFTER_GAP')), {})
    accounts=copy.deepcopy(anchor.get('accounts',initial()))
    retry_current=same_hour_retry(prior,slot,spec_sha)
    if old and prior['slot']>=slot and not retry_current:
        # No second fill in an already verified hour, and no historical retry.
        if prior.get('registered_protocol_sha256')!=spec_sha or prior.get('strict_required_sources') is not True:
            display=copy.deepcopy(prior)
            display['status']='PRIOR_ADAPTER_RECORD_EXCLUDED'
            display['accounts']=accounts
            display['fills']=[]
            display.pop('observed_equity',None)
            display['audit_only']=True
            verified=verified_coverage(strict_rows,spec_sha)
            eligible=(prior['slot']-START)//H+1
            s={'protocol':VERSION,'latest':display,'eligible_slots':eligible,'ledger_records':len(old),'verified_slots':verified,'unverified_slots':eligible-verified,'coverage':verified/eligible,'ledger_chain_verified':True,'registered_protocol_sha256':spec_sha,'prior_nonconforming_adapter_records':len(old)-len(strict_rows),'audit_note':'Earlier adapter records are immutable and excluded from verification; nonconforming comparator fills are not carried forward. Display is an audit, not a new observation. Original standalone OFAC-7 not authenticated.','performance':'Inconclusive. Full risk and bootstrap reporting not implemented. OFREV remains external unchanged.','pre_migration_continuity_verified':False,'initial_capital_usd_per_account':10000}
            SUMMARY.write_text(json.dumps(s,indent=2,allow_nan=False)+'\n')
        print('Slot already recorded; audit only; no duplicate or backfill'); return
    r={'protocol':VERSION,'registered_protocol_sha256':spec_sha,'strict_required_sources':True,'same_hour_recovery_attempt':retry_current,'coverage_credit':not retry_current,'slot':slot,'slot_utc':utc(slot),'attempt_utc':utc(t),'prev_sha256':prior.get('record_sha256'),'accounts':accounts,'fills':[],'sources':[],'errors':{},'prior_unrecorded_slots':max(0,(slot-prior.get('slot',START-H))//H-1),'status':'DATA_GAP_NO_FILL','code_sha256':sha(pathlib.Path(__file__).read_bytes()),'ofac_replay':(strict_rows[-1].get('ofac_replay',{}) if strict_rows else {})}
    ev=r['sources']; today=slot//D*D; futures={}; live=False
    try:
        rows=daily(today,ev); r['model']=arm_cycle(rows,slot,ev)
    except Exception as e: r['errors']['daily_arm_cycle']=str(e)
    try:
        r['spot_hourly']=bitstamp(H,slot-H,slot-H,ev)[slot-H]
    except Exception as e: r['errors']['spot_hourly']=str(e)
    try:
        live=live_futures(slot,ev,futures); r['binance_live_transport']='official REST'
    except Exception as e:
        r['binance_direct_rest_error']=str(e)
        try:
            live=stream_futures(slot,ev,futures); r['binance_live_transport']='official final websocket'
        except Exception as se: r['errors']['binance_live']=str(se)
    try:
        r['ofac_replay']=replay_ofac(slot,futures,ev,r['ofac_replay'])
        r['binance_signal_inputs_verified']=True
        r['ofac_replay_availability']='reconstructed from exact completed candles available at actual decision time; not certification of an earlier missed midnight decision'
        r['binance_input_mode']='official live final kline plus exact required historical windows' if live else 'checksum-verified official archive / previously verified frozen daily signal'
        r['binance_latest_hour_verified']=live
    except Exception as e: r['errors']['ofac_reconstruction']=str(e)
    r['decision_utc']=utc(now())
    try:
        r['quote']=quote(ev)
    except Exception as e: r['errors']['quote']=str(e)
    if 'quote' in r: r['decision_to_quote_receipt_s']=dt.datetime.fromisoformat(r['quote']['receipt_utc']).timestamp()-dt.datetime.fromisoformat(r['decision_utc']).timestamp()
    if int(now())//H*H!=slot: r['errors']['slot']='observation crossed hourly slot; no fill'
    if not r['errors'] and live and r.get('binance_signal_inputs_verified'):
        # Fail closed on a missing required live source. Archive reconstruction is diagnostic only during gaps.
        try:
            z=r['model']; o=r['ofac_replay']['active']; w=.5 if z['cycle'] and z['arm'] else .125 if o else 0.
            targets={'CAO50':w,'core-only':.5 if z['cycle'] and z['arm'] else 0.,'cycle-only':.5 if z['cycle'] else 0.,'buy-hold':1.,'cash':0.}
            r['targets']=targets; r['accounts'],r['fills']=trade(accounts,targets,r['quote'])
            r['status']='RESUMED_AFTER_GAP' if not strict_rows or not anchor or prior['status']=='DATA_GAP_NO_FILL' or r['prior_unrecorded_slots'] else 'VERIFIED_OBSERVATION'
            r['observed_equity']={n:a['cash']+a['btc']*r['quote']['mid'] for n,a in r['accounts'].items()}
        except Exception as e:
            r['accounts']=accounts; r['fills']=[]; r['status']='DATA_GAP_NO_FILL'; r.pop('observed_equity',None)
            r['errors']['execution']=str(e)
    if r['status']=='DATA_GAP_NO_FILL' and 'quote' in r:
        r['diagnostic_mark_only']={n:a['cash']+a['btc']*r['quote']['mid'] for n,a in accounts.items()}
    r['completed_utc']=utc(now()); r['record_sha256']=sha(canonical(r))
    with LEDGER.open('a') as f: f.write(canonical(r).decode()+'\n'); f.flush(); os.fsync(f.fileno())
    obs=old+[r]; verified=verified_coverage(obs,spec_sha); eligible=(slot-START)//H+1
    summary={'protocol':VERSION,'latest':r,'eligible_slots':eligible,'ledger_records':len(obs),'same_hour_recovery_attempts':sum(bool(x.get('same_hour_recovery_attempt')) for x in obs),'coverage_policy':'Unique eligible hours; previously failed hours receive no retroactive coverage credit. A new same-hour attempt can resume only at its actual observed time and quote.','verified_slots':verified,'unverified_slots':eligible-verified,'coverage':verified/eligible,'ledger_chain_verified':True,'registered_protocol_sha256':spec_sha,'prior_nonconforming_adapter_records':sum(x.get('registered_protocol_sha256')!=spec_sha or x.get('strict_required_sources') is not True for x in obs),'audit_note':'Earlier adapter records remain immutable but are excluded from verified coverage; nonconforming comparator fills are not carried into exact protocol holdings. Original standalone OFAC-7 not authenticated.','hourly_derived_daily_closes':True,'pre_migration_continuity_verified':False,'official_final_live_source_required':True,'performance':'Inconclusive; no certification. Full risk and bootstrap reporting not implemented. OFREV remains external unchanged.','initial_capital_usd_per_account':10000}
    SUMMARY.write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'status':r['status'],'errors':r['errors'],'slot':r['slot_utc'],'records':len(obs),'verified':verified,'model':r.get('model'),'ofac':r.get('ofac_replay'),'hash':r['record_sha256']},indent=2))
if __name__=='__main__': main()
