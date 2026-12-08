"""Independent recovered candidates; never an authenticated original or broker order."""
import csv, io, json, math, os, statistics, time, urllib.parse, zipfile
from pathlib import Path
import paper
import frozen_forward as ff
ROOT=Path(__file__).resolve().parent
DAY=86400
H=3600
INITIAL=10000.
VERSION='UDS-LS25-OFAC7-RECOVERED-v1'
MODELS={'UDS-LS25-Recovered-v1-40bp':('uds',.004),'UDS-LS25-Recovered-v1-80bp':('uds',.008),
        'OFAC-7-Recovered-v1-40bp':('ofac',.004),'OFAC-7-Recovered-v1-80bp':('ofac',.008)}
def pin(): return ff.digest(Path(__file__).read_bytes())
def new():
    return {'version':VERSION,'code_sha256':pin(),'accounts':{n:paper.new_account() for n in MODELS},
            'events':[],'marks':[],'last_ts':None,'last_mid':None,'last_flow_day':None,'ofac_until':None,
            'weekly':None,'weekly_on':False,'status':{},'flow_evidence':None}

def fetch_flow(t):
    start=t-73*H; end=t-2*H; need=set(range(start,end+1,H)); bars={}; sources=[]
    def add(rows):
        for row in rows:
            if not row or not str(row[0]).isdigit(): continue
            ms=int(row[0])
            if ms%1000: raise ValueError('fractional timestamp')
            k=ms//1000
            if k not in need: continue
            close,v,b=float(row[4]),float(row[7]),float(row[10])
            if not(all(math.isfinite(x) for x in (close,v,b)) and close>0 and 0<=b<=v): raise ValueError('invalid futures candle')
            item=(close,v,b)
            if k in bars and bars[k]!=item: raise ValueError('conflicting candle')
            bars[k]=item
    url='https://fapi.binance.com/fapi/v1/klines?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',interval='1h',startTime=start*1000,endTime=end*1000,limit=100))
    try:
        raw=ff.request(url); add(json.loads(raw)); sources.append({'url':url,'sha256':ff.digest(raw)})
    except Exception as e: sources.append({'url':url,'error':str(e)[:160]})
    for d in sorted({ff.utc(k).date().isoformat() for k in need-set(bars)}):
        url='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-'+d+'.zip'
        raw=ff.request(url); sha=ff.request(url+'.CHECKSUM').decode().split()[0].lower()
        if ff.digest(raw)!=sha: raise ValueError('archive checksum mismatch')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names=z.namelist()
            if len(names)!=1: raise ValueError('archive contents')
            add(csv.reader(io.StringIO(z.read(names[0]).decode('utf-8-sig'))))
        sources.append({'url':url,'sha256':sha})
    if set(bars)!=need: raise ValueError('incomplete flow window')
    return signal(bars,t),sources

def signal(bars,t):
    # 23 and 71 completed flow observations, plus one preceding reference close.
    short=sum(2*bars[k][2]-bars[k][1] for k in range(t-24*H,t-H,H))
    long=sum(2*bars[k][2]-bars[k][1] for k in range(t-72*H,t-H,H))
    price=bars[t-2*H][0]/bars[t-73*H][0]-1
    return {'decision':t,'short_flow':short,'long_flow':long,'price_change':price,'active':short>0 and long>0 and price<0}

def trend(bars,t):
    # Causal daily price proxy: latest completed UTC Bitstamp close, hysteresis replay.
    closes=[b[4] for b in bars if b[0]<t]
    if len(closes)<181: raise ValueError('insufficient completed closes')
    core=arm=False
    for i in range(179,len(closes)):
        p=closes[i]; r=p/closes[i-60]-1; dev=p/statistics.fmean(closes[i-179:i+1])-1
        if r>.03 and dev>.03: core=True
        elif r<-.03 or dev<-.03: core=False
        a=closes[i-30:i+1]; lr=[math.log(a[k]/a[k-1]) for k in range(1,len(a))]
        sd=statistics.pstdev(lr); mom=sum(lr)/(sd*math.sqrt(30)) if sd else 0.
        ma=statistics.fmean(closes[i-89:i+1])
        if mom>.5 and p>ma: arm=True
        elif mom<0 or p<=ma: arm=False
    cycle,_=ff.clocks(bars,t)
    return {'core':core,'arm':arm,'cycle':cycle,'bear':ff.utc(t).year%4==2}
def targets(z,ofac,weekly):
    # Calendar short is a reconstruction decision, not a recovered exact bearish trigger.
    return {'uds':-.25 if z['bear'] else .5 if z['cycle'] and (z['core'] or z['arm'] or ofac or weekly) else 0.,
            'ofac':1. if ofac else 0.}
def collect(s,now):
    today=ff.day(now); monday=today-ff.utc(today).weekday()*DAY
    if s['weekly']!=monday:
        try:
            z=ff.futures_signal(monday); s['weekly']=monday; s['weekly_on']=z['active']
            s['events'].append({'ts':int(time.time()),'kind':'weekly_signal',**z})
        except Exception as e: s['status']['weekly']='unavailable: '+str(e)[:180]
    if s['weekly']==monday: s['status']['weekly']='verified '+('active' if s['weekly_on'] else 'cash')
    # While a seven-day hold is active, no new entry evaluation is required.
    if s['ofac_until'] is not None and now<s['ofac_until']:
        s['status']['flow']='holding until '+ff.utc(s['ofac_until']).isoformat(); return
    if s['last_flow_day']==today:
        s['status']['flow']='latest daily signal evaluated; cash'; return
    # Use today's scheduled inputs; if exchange archive is delayed, retry hourly.
    # On initialization only, yesterday's observed data may seed a distinct late-entry experiment.
    decisions=[today]
    if s['last_flow_day'] is None: decisions.append(today-DAY)
    errors=[]
    for t in decisions:
        if s['last_flow_day'] is not None and t<=s['last_flow_day']: continue
        try:
            z,sources=fetch_flow(t); observed=int(time.time())
            s['last_flow_day']=t; s['flow_evidence']={**z,'sources':sources,'observed_utc':observed}
            s['events'].append({'ts':observed,'kind':'flow_signal',**s['flow_evidence']})
            if z['active']: s['ofac_until']=observed+7*DAY
            else: s['ofac_until']=None
            s['status']['flow']='verified '+('active seven-day hold' if z['active'] else 'cash')+'; decision '+ff.utc(t).isoformat()
            return
        except Exception as e: errors.append(str(e)[:160])
    s['status']['flow']='awaiting source; '+('; '.join(errors) or 'no newer decision')
def apply(s,ts,bid,ask,z):
    if s['last_ts'] is not None and ts<=s['last_ts']: return False
    mid=(bid+ask)/2; active=s['ofac_until'] is not None and ts<s['ofac_until']
    week=ff.day(ts)-ff.utc(ff.day(ts)).weekday()*DAY
    weekly=s['weekly']==week and s['weekly_on']
    tar=targets(z,active,weekly); elapsed=0 if s['last_ts'] is None else ts-s['last_ts']
    if elapsed>3*H:s['events'].append({'ts':ts,'kind':'observation_gap','seconds':elapsed})
    for n,(model,fee) in MODELS.items():
        a=s['accounts'][n]; w=tar[model]
        if a['units']<0 and elapsed:
            carry=abs(a['units'])*(mid+s['last_mid'])/2*.0003*elapsed/DAY
            a['cash']-=carry; a['funding']+=carry
        e=paper.equity(a,mid)
        if e<=0: a['halted']=True
        if a['halted']: continue
        old=a['target']; drift=abs(a['units']*mid/e-w)
        if old!=w or (model=='uds' and drift>=.05):
            q0=a['units']; px=ask if w*e/mid>q0 else bid; ep=a['cash']+q0*px
            q=(w*ep+w*fee*q0*px)/(px*(1+w*fee)) if w*ep/px>=q0 else (w*ep-w*fee*q0*px)/(px*(1-w*fee))
            # Prevent negative cash for fully invested long-only spot accounts.
            q=min(q,q0+max(0.,a['cash'])/(px*(1+fee))) if w>=0 else q
            paper.fill(a,q,bid,ask,fee,ts,'target_change' if old!=w else 'drift_5pp',s['events'],n)
            a['target']=w
        e=paper.equity(a,mid); a['peak']=max(a['peak'],e); a['dd']=max(a['dd'],1-e/a['peak'])
    s['last_ts']=ts; s['last_mid']=mid
    s['status']['direction']=str(z); s['status']['targets']=str(tar)
    s['marks'].append({'ts':ts,'bid':bid,'ask':ask,'targets':tar,'equity':{n:paper.equity(a,mid) for n,a in s['accounts'].items()}})
    return True
def report(s):
    lines=['# Recovered candidates — independent forward accounts','', 'Not original authenticated strategies. Spot-price proxy for UDS shorts; adverse funding estimate, no actual derivatives fills. OFAC uses observed quote entry and seven-day hold from observation, not historical opening mark.','', 'Last quote: '+ff.utc(s['last_ts']).isoformat(),'','| Account | Equity | Return | Max observed DD | Target | Fills | Fees | Funding |','|---|---:|---:|---:|---:|---:|---:|---:|']
    for n,a in s['accounts'].items():
        e=paper.equity(a,s['last_mid'])
        lines.append(f'| {n} | ${e:.2f} | {e/INITIAL-1:.2%} | {a["dd"]:.2%} | {a["target"]:.1%} | {a["fills"]} | ${a["fees"]:.2f} | ${a["funding"]:.2f} |')
    lines+=['','## Data status','']+[f'- {k}: {v}' for k,v in s['status'].items()]
    return '\n'.join(lines)+'\n'
def main():
    if os.environ.get('TRADING_MODE','paper')!='paper': raise SystemExit('paper only')
    p=ROOT/'recovered_state.json'; s=json.loads(p.read_text()) if p.exists() else new()
    if s['version']!=VERSION or s['code_sha256']!=pin() or set(s['accounts'])!=set(MODELS): raise ValueError('candidate drift')
    base=json.loads((ROOT/'state.json').read_text())
    now=int(time.time()); collect(s,now)
    ts,bid,ask=paper.quote(int(time.time()))
    if ff.day(ts)!=ff.day(base['last_ts']): raise ValueError('UTC day changed; retry on next run')
    z=trend(base['bars'],ff.day(ts))
    if apply(s,ts,bid,ask,z):
        paper.atomic(p,json.dumps(s,allow_nan=False,separators=(',',':'))+'\n')
        paper.atomic(ROOT/'RECOVERED_REPORT.md',report(s))
    print(report(s))
if __name__=='__main__':main()
