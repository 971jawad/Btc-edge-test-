"""Prospective paper adapters. Frozen source is immutable; observed quotes replace historical opening proxies."""
import csv, datetime as dt, hashlib, io, json, math, time, urllib.request, urllib.parse, zipfile, os
from pathlib import Path
import paper
from frozen.ofrev import baseline
ROOT=Path(__file__).resolve().parent
DAY=86400
HOUR=3600
VERSION='OFREV-BACM-FORWARD-ADAPTER-v1'
INITIAL=10000.
MODELS={'OFREV-40bp':.004,'OFREV-20bp':.002,'OFREV-100bp':.01,
        'BACM-v3-20bp':.002,'BACM-v3-40bp':.004,'BACM-v3-100bp':.01,
        'BACM-cycle':.004,'BACM-cycle-macro':.004,'BACM-halving':.004,'BACM-buy-hold':.004}
def request(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-paper-research/1.0'}),timeout=20) as f:
        return f.read()
def utc(t): return dt.datetime.fromtimestamp(t,dt.timezone.utc)
def day(t): return t//DAY*DAY
def digest(b): return hashlib.sha256(b).hexdigest()
def source_hashes():
    return {p:digest((ROOT/p).read_bytes()) for p in ['frozen/ofrev/baseline.py','frozen/ofrev/spec.json','frozen/bacm/frozen_v3_protocol.json']}
def positive(v):
    v=float(v)
    if not math.isfinite(v) or v<=0: raise ValueError('invalid positive value')
    return v
def futures_signal(t):
    """Exact 167 / 23 bar windows using USD-M BTCUSDT, with checksum-verified archive fallback."""
    start=(t-168*HOUR)*1000; end=(t-2*HOUR)*1000
    need=set(range(start,end+1,baseline.H)); bars={}; provenance=[]
    url='https://fapi.binance.com/fapi/v1/klines?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',interval='1h',startTime=start,endTime=end,limit=200))
    def add(rows):
        for row in rows:
            if not row or not str(row[0]).isdigit(): continue
            k=int(row[0])
            if k not in need: continue
            v,b=float(row[7]),float(row[10])
            if not (math.isfinite(v) and math.isfinite(b) and 0<=b<=v): raise ValueError('invalid volume')
            if k in bars and bars[k]!=(v,b): raise ValueError('conflicting volume')
            bars[k]=(v,b)
    try:
        raw=request(url); add(json.loads(raw)); provenance.append({'url':url,'sha256':digest(raw)})
    except Exception as e:
        provenance.append({'url':url,'error':str(e)[:180]})
    if set(bars)!=need:
        # Transport only: the registered baseline.signal and its 23/167 windows,
        # weekly decision, reference accounting and all BACM functions stay unchanged.
        # Accept exact final official stream records actually received before t.
        import cao50_forward as live_data
        cached={}; evidence=[]
        try:
            live_data.stream_futures(t-HOUR,evidence,cached)
            for z in evidence:
                if dt.datetime.fromisoformat(z['received_utc']).timestamp()>t:
                    raise ValueError('stream candle was not recorded before weekly decision')
            for key,(close,v,b) in cached.items():
                k=key*1000
                if k not in need: continue
                if k in bars and bars[k]!=(v,b): raise ValueError('REST/stream volume mismatch')
                bars[k]=(v,b)
            provenance.extend(evidence)
        except Exception as e:
            provenance.append({'transport':'official final public websocket cache','error':str(e)[:180]})
    if set(bars)!=need:
        for d in sorted({utc(k/1000).date().isoformat() for k in need-set(bars)}):
            url='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-'+d+'.zip'
            raw=request(url); checksum=request(url+'.CHECKSUM').decode().split()[0].lower()
            if digest(raw)!=checksum: raise ValueError('archive checksum mismatch')
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names=z.namelist()
                if len(names)!=1: raise ValueError('unexpected archive')
                add(csv.reader(io.StringIO(z.read(names[0]).decode('utf-8-sig'))))
            provenance.append({'url':url,'sha256':checksum})
    if set(bars)!=need: raise ValueError('missing required hourly futures candles')
    sh,lo,on=baseline.signal(bars,t*1000)
    return {'decision':t,'short':sh,'long':lo,'active':on,'sources':provenance}
def month(d,offset):
    m=d.year*12+d.month-1+offset
    return dt.date(m//12,m%12+1,1)
def fred(series):
    url='https://fred.stlouisfed.org/graph/fredgraph.csv?id='+series+'&cosd=2023-01-01'
    raw=request(url); rows={}
    for r in csv.reader(io.StringIO(raw.decode('utf-8-sig'))):
        try: rows[dt.date.fromisoformat(r[0])]=positive(r[1])
        except (ValueError,IndexError): continue
    if not rows: raise ValueError('no FRED '+series+' observations')
    return rows,{'url':url,'sha256':digest(raw),'observed_utc':int(time.time())}
def macro_snapshot(for_date):
    rate,rs=fred('GS10'); cpi,cs=fred('CPIAUCSL')
    cutoff=month(for_date,-2)
    rd=max(d for d in rate if d<=cutoff and month(d,-3) in rate)
    cd=max(d for d in cpi if d<=cutoff and all(month(d,k) in cpi for k in (-3,-12,-15)))
    if rd<month(for_date,-4) or cd<month(for_date,-4): raise ValueError('stale macro series')
    r0,r3=rate[rd],rate[month(rd,-3)]
    c0=cpi[cd]/cpi[month(cd,-12)]-1; c3=cpi[month(cd,-3)]/cpi[month(cd,-15)]-1
    return {'gate':r0<=r3 or c0<=c3,'rate_date':str(rd),'rate':r0,'rate_3m':r3,'cpi_date':str(cd),'cpi_yoy':c0,'cpi_yoy_3m':c3,'sources':[rs,cs]}
def onchain_snapshot(for_date):
    # Observed publication upper bound, not a claim of provider's original release time.
    end=for_date-dt.timedelta(days=1); start=end-dt.timedelta(days=45)
    url='https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?'+urllib.parse.urlencode(dict(assets='btc',metrics='CapMVRVCur',frequency='1d',start_time=str(start),end_time=str(end),page_size=100))
    rows={}; sources=[]
    try:
        raw=request(url)
        for r in json.loads(raw)['data']:
            try: rows[dt.date.fromisoformat(r['time'][:10])]=positive(r['CapMVRVCur'])
            except (KeyError,ValueError,TypeError): continue
        sources.append({'url':url,'sha256':digest(raw),'observed_utc':int(time.time())})
    except Exception as e:
        sources.append({'url':url,'error':str(e)[:180]})
    if not rows or max(rows)<end-dt.timedelta(days=2) or max(rows)-dt.timedelta(days=30) not in rows:
        url='https://raw.githubusercontent.com/coinmetrics/data/master/csv/btc.csv'
        raw=request(url); rows={}
        for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
            try:
                d=dt.date.fromisoformat(r['time'][:10])
                if start<=d<=end: rows[d]=positive(r['CapMVRVCur'])
            except (KeyError,ValueError,TypeError): continue
        sources.append({'url':url,'sha256':digest(raw),'observed_utc':int(time.time())})
    d=max(d for d in rows if d<=end)
    if d<end-dt.timedelta(days=2): raise ValueError('stale MVRV')
    m0=rows[d]; m30=rows[d-dt.timedelta(days=30)]
    return {'gate':m0>1 or m0>m30,'date':str(d),'mvrv':m0,'mvrv_30d':m30,'sources':sources}
def snapshot(t):
    # Collect during UTC day t, eligible for following UTC day's execution only.
    d=utc(day(t)+DAY).date(); out={'for_day':day(t)+DAY,'errors':{}}
    for key,fn in [('macro',macro_snapshot),('onchain',onchain_snapshot)]:
        try: out[key]=fn(d)
        except Exception as e: out['errors'][key]=str(e)[:250]
    out['observed_utc']=int(time.time())
    return out
def clocks(bars,t):
    b=[r for r in bars if r[0]<t]
    if not b or b[-1][0]!=t-DAY: raise ValueError('missing prior daily close')
    peak=max(x[4] for x in b); pk=next(x[0] for x in b if x[4]==peak)
    d=utc(t).date(); halves=[dt.date(2012,11,28),dt.date(2016,7,9),dt.date(2020,5,11),dt.date(2024,4,20)]
    age=(d-max(x for x in halves if x<=d)).days
    half=age<540 or age>=905
    cycle=d.year%4!=2 and half and not(age>=540 and b[-1][4]/peak-1<=-.2 and (t-pk)/DAY<364)
    return cycle,half
def new():
    return {'version':VERSION,'frozen_sha256':source_hashes(),'accounts':{n:{'cash':INITIAL,'units':0.,'target':0.,'fees':0.,'fills':0,'peak':INITIAL,'dd':0.} for n in MODELS},'marks':[],'events':[],'snapshots':{},'last_ts':None,'last_mid':None,'ofrev_decision':None,'bacm_decision':None,'status':{}}
def trade(s,n,w,ts,bid,ask,decision):
    a=s['accounts'][n]; fee=MODELS[n]; mid=(bid+ask)/2; eq=a['cash']+a['units']*mid
    # Self-financing target; if buying use ask and include fees, if selling use bid.
    if not 0<=w<=1 or eq<=0: raise ValueError('invalid allocation')
    px=ask if w*eq/mid>a['units'] else bid
    q0=a['units']; e=a['cash']+q0*px
    q=(w*e+w*fee*q0*px)/(px*(1+w*fee)) if w*e/px>=q0 else (w*e-w*fee*q0*px)/(px*(1-w*fee))
    # OFREV original frozen rule uses equity/(price*(1+fee)), including weekly rebalance.
    if n.startswith('OFREV'): q=e/(px*(1+fee)) if w else 0.
    q=max(0.,min(q,q0+max(0.,a['cash'])/(px*(1+fee))))
    delta=q-q0; cost=abs(delta)*px*fee
    if abs(delta)*px>1e-8:
        a['cash']-=delta*px+cost; a['units']=q; a['fees']+=cost; a['fills']+=1
        s['events'].append({'ts':ts,'decision':decision,'latency_seconds':ts-decision,'account':n,'kind':'simulated_fill','units':delta,'price':px,'fee':cost,'bid':bid,'ask':ask})
    a['target']=w
def observe(s,ts,bid,ask,bars,now=None):
    if s['last_ts'] is not None and ts<=s['last_ts']: return False
    now=int(time.time()) if now is None else now
    today=day(ts); monday=today-utc(today).weekday()*DAY
    # Initial evaluation can occur midweek; use current Monday decision only, record latency.
    # A delayed weekly observation is a live-quote adapter, never a historical open fill.
    if s['ofrev_decision']!=monday and ts-monday<=3*DAY:
        try:
            z=futures_signal(monday)
            for n in MODELS:
                if n.startswith('OFREV'): trade(s,n,float(z['active']),ts,bid,ask,monday)
            s['ofrev_decision']=monday; s['events'].append({'ts':ts,'kind':'ofrev_signal',**z})
            s['status']['OFREV']='observed weekly decision; '+('long' if z['active'] else 'cash')
        except Exception as e:
            s['status']['OFREV']='data unavailable; holdings retained: '+str(e)[:250]
    elif s['ofrev_decision']!=monday:
        s['status']['OFREV']='awaiting next eligible weekly observation; holdings retained'
    # Daily execution: first actual quote in 00:00–02:00 UTC; otherwise no retrospective fill.
    if s['bacm_decision']!=today and ts-today<2*HOUR:
        snap=s['snapshots'].get(str(today),{})
        verified=snap.get('observed_utc',today)>=0 and snap.get('observed_utc',today)<today and not snap.get('errors') and 'macro' in snap and 'onchain' in snap
        try:
            c,h=clocks(bars,today); m=bool(snap.get('macro',{}).get('gate')) if verified else False; o=bool(snap.get('onchain',{}).get('gate')) if verified else False
            w=float(c)*(.5+.25*m+.25*o) if verified else 0.
            for n in MODELS:
                if n.startswith('BACM-v3'): trade(s,n,w,ts,bid,ask,today)
            for n,v in [('BACM-cycle',float(c)),('BACM-cycle-macro',float(c)*(.5+.5*m) if verified else 0.),('BACM-halving',float(h)),('BACM-buy-hold',1.)]:
                trade(s,n,v,ts,bid,ask,today)
            s['bacm_decision']=today; s['events'].append({'ts':ts,'decision':today,'kind':'bacm_signal','cycle':c,'halving':h,'verified_snapshot':verified,'target':w,'macro':m,'onchain':o,'snapshot':snap if verified else None})
            s['status']['BACM']='verified prior snapshot; target '+str(w) if verified else 'missing prior snapshot; primary cash'
        except Exception as e: s['status']['BACM']='missing price data; no fill: '+str(e)[:200]
    elif s['bacm_decision']!=today:
        s['status']['BACM']='daily mark missed or not yet eligible; next UTC day'
    # Collect real provider responses before tomorrow's mark, retry missing sources hourly.
    key=str(today+DAY); old=s['snapshots'].get(key)
    if not old or old.get('errors'):
        z=snapshot(now)
        if z['for_day']==today+DAY and z['observed_utc']<today+DAY: s['snapshots'][key]=z
    snap=s['snapshots'].get(key,{})
    s['status']['BACM inputs']='captured before next mark' if snap and not snap.get('errors') else 'missing: '+str(snap.get('errors',{}))[:500]
    mid=(bid+ask)/2; eq={}
    for n,a in s['accounts'].items():
        e=a['cash']+a['units']*mid; a['peak']=max(a['peak'],e); a['dd']=max(a['dd'],1-e/a['peak']); eq[n]=e
    s['last_ts']=ts; s['last_mid']=mid
    s['marks'].append({'ts':ts,'bid':bid,'ask':ask,'equity':eq})
    return True
def report(s):
    out=['# Recovered frozen strategies — prospective paper adapters','', 'Observed quote fills only. OFREV uses exact frozen signal and weekly allocation, with explicitly delayed observed-quote execution. BACM uses snapshots captured before the next UTC mark. No broker orders.','', 'Last quote: '+utc(s['last_ts']).isoformat(), '', '| Strategy | Equity | Return | Max observed DD | Fills | Fees | Target |','|---|---:|---:|---:|---:|---:|---:|']
    for n,a in s['accounts'].items():
        e=a['cash']+a['units']*s['last_mid']; out.append(f'| {n} | ${e:.2f} | {e/INITIAL-1:.2%} | {a["dd"]:.2%} | {a["fills"]} | ${a["fees"]:.2f} | {a["target"]:.1%} |')
    out+=['','## Data and execution status','']+[f'- **{k}:** {v}' for k,v in s['status'].items()]
    out+=['','Source timestamps and hashes, actual simulated fills and marks: frozen_state.json. Exact UDS-LS25 and OFAC-7 not recovered.','']
    return '\n'.join(out)
def main():
    if os.environ.get('TRADING_MODE','paper')!='paper': raise SystemExit('paper only')
    p=ROOT/'frozen_state.json'; s=json.loads(p.read_text()) if p.exists() else new()
    if s['version']!=VERSION or s['frozen_sha256']!=source_hashes() or set(s['accounts'])!=set(MODELS): raise ValueError('frozen source or lineup changed')
    base=json.loads((ROOT/'state.json').read_text())
    ts,bid,ask=paper.quote(int(time.time()))
    if day(ts)!=day(base['last_ts']): raise ValueError('base candle day mismatch')
    if observe(s,ts,bid,ask,base['bars']):
        paper.atomic(p,json.dumps(s,allow_nan=False,separators=(',',':'))+'\n')
        paper.atomic(ROOT/'FROZEN_REPORT.md',report(s))
    print(report(s))
if __name__=='__main__': main()
