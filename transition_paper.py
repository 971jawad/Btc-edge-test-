"""Prospective public-market paper tournament. No authenticated exchange/order APIs.
Independent virtual accounts; separate research rules and execution adapter.
Missing data is never a historical fill. Actual funding reconciled when published.
"""
import concurrent.futures as cf, datetime as dt, hashlib, html, json, math, os, pathlib, sys, time, urllib.request, urllib.parse, csv, io, zipfile
import numpy as np
import websocket
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'research'))
import interrupted_replay as ir
from intraday_funding_audit import funding
from intermediate_friction_v1 import persist
from mechanism_discovery_v1 import stats
H=3600;DAY=86400;UTC=dt.timezone.utc
OUT=ROOT/'live-transition';DATA=OUT/'accounts';LOG=OUT/'observations'
VERSION='transition-paper-v1'
def iso(t):return dt.datetime.fromtimestamp(t,UTC).isoformat()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def write(p,z):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(z,separators=(',',':'),allow_nan=False)+'\n');tmp.replace(p)
def get(url,timeout=12):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'public-paper-research/1'}),timeout=timeout) as r:return r.read()
def request_json(url):return json.loads(get(url))
def parse_bar(r):
    t=int(r[0])//1000;v=tuple(map(float,[r[1],r[2],r[3],r[4],r[7],r[10]]))
    if t%H or int(r[6])!=t*1000+3599999 or not all(map(math.isfinite,v)) or not 0<v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] or not 0<=v[5]<=v[4]:raise ValueError('invalid finalized USD-M bar')
    return t,v
def merge(rows,t,v):
    if t in rows and not np.allclose(rows[t],v,rtol=1e-12,atol=1e-9):raise ValueError('conflicting finalized candle '+iso(t))
    rows[t]=v
def archive_day(day):
    d=iso(day)[:10];u='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-'+d+'.zip'
    cache=OUT/'source-cache'/('futures-'+d+'.json')
    shared=ROOT/'transition-coverage'/'source-cache'/cache.name
    source=cache if cache.exists() else shared
    old=json.loads(source.read_text()) if source.exists() else None
    if old:
        import base64
        raw=base64.b64decode(old['zip']);sha=old['sha256']
    else:
        raw=get(u);sha=get(u+'.CHECKSUM').decode().split()[0].lower()
    if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('archive checksum')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        a=dict(parse_bar(r) for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')) if r and r[0].isdigit())
    if set(a)!=set(range(day,day+DAY,H)):raise ValueError('daily archive gap')
    if not old:
        import base64
        write(cache,{'url':u,'sha256':sha,'zip':base64.b64encode(raw).decode()})
    return a,sha
def recover_rest_evidence(record,rows,slot):
    """Revalidate archived official REST response; never count it as live execution."""
    import base64
    raw=base64.b64decode(record['raw_b64'],validate=True)
    if hashlib.sha256(raw).hexdigest()!=record['sha256']:raise ValueError('REST cache checksum mismatch')
    cutoff=int(record['closed_before'])
    if cutoff%H or cutoff>slot or float(record['received_ts'])<cutoff:raise ValueError('REST cache cutoff')
    u='https://fapi.binance.com/fapi/v1/klines?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',interval='1h',endTime=cutoff*1000-1,limit=1000))
    if record['url']!=u:raise ValueError('REST cache source mismatch')
    staged={}
    payload=json.loads(raw)
    if not isinstance(payload,list) or not payload:raise ValueError('empty REST cache')
    for r in payload:
        t,v=parse_bar(r)
        if t>=cutoff:raise ValueError('unfinalized REST row')
        merge(staged,t,v)
    for t,v in staged.items():
        if t in rows and not np.allclose(rows[t],v,rtol=1e-12,atol=1e-9):raise ValueError('conflicting finalized REST candle '+iso(t))
    added=sum(t not in rows for t in staged)
    rows.update(staged)
    return added
def quarter_archive_rows(raw,day,known):
    """Aggregate complete official 15m archive into exact 1h inputs.
    Require agreement with at least one independent existing hourly row.
    No interpolation, no use of unfinished days, no prospective coverage credit.
    """
    from decimal import Decimal
    q=H//4;quarters={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
            if not r or not r[0].isdigit():continue
            t=int(r[0])//1000
            if int(r[0])!=t*1000 or t%q or int(r[6])!=(t+q)*1000-1 or t in quarters:raise ValueError('bad 15m timestamp')
            v=tuple(Decimal(r[i]) for i in (1,2,3,4,7,10))
            if not all(x.is_finite() for x in v) or not 0<v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] or not 0<=v[5]<=v[4]:raise ValueError('bad 15m values')
            quarters[t]=v
    if set(quarters)!=set(range(day,day+DAY,q)):raise ValueError('15m archive not complete')
    hourly={}
    for t in range(day,day+DAY,H):
        x=[quarters[t+i*q] for i in range(4)]
        hourly[t]=tuple(map(float,(x[0][0],max(v[1] for v in x),min(v[2] for v in x),x[-1][3],sum(v[4] for v in x),sum(v[5] for v in x))))
    overlap=set(hourly)&set(known)
    if not overlap:raise ValueError('no independent hourly overlap for aggregation verification')
    for t in overlap:
        if tuple(known[t])!=hourly[t]:raise ValueError('15m aggregate disagrees with hourly record '+iso(t))
    return hourly,len(overlap)

def archive_quarter_day(day,known):
    import base64
    d=iso(day)[:10]
    u='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/15m/BTCUSDT-15m-'+d+'.zip'
    name='futures-15m-'+d+'.json'
    cache=OUT/'source-cache'/name
    candidates=[cache,ROOT/'transition-coverage'/'source-cache'/name,ROOT/'live-transition'/'source-cache'/name]
    source=next((p for p in candidates if p.exists()),None)
    if source:
        old=json.loads(source.read_text())
        if old['url']!=u:raise ValueError('15m archive source mismatch')
        raw=base64.b64decode(old['zip'],validate=True);sha=old['sha256']
    else:
        raw=get(u);sha=get(u+'.CHECKSUM').decode().split()[0].lower()
    if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('15m archive checksum')
    a,overlap=quarter_archive_rows(raw,day,known)
    if not source:write(cache,{'url':u,'sha256':sha,'zip':base64.b64encode(raw).decode()})
    return a,sha,overlap

def candles(slot,ev):
    rows={int(r[0]):tuple(r[1:]) for r in ir.load() if r[0]<slot}
    if not rows:raise ValueError('no verified historical warmup')
    last=max(rows);today=slot//DAY*DAY
    for day in range(last//DAY*DAY,today,DAY):
        if all(t in rows for t in range(day,day+DAY,H)):continue
        try:
            a,h=archive_day(day)
            for t,v in a.items():merge(rows,t,v)
            ev.append({'archive_day':iso(day),'sha256':h})
        except Exception as e:ev.append({'archive_day':iso(day),'error':str(e)[:200]})
    # Reuse verified official final kline collector. No replacement venue.
    from cao50_reliable_feed import validate_record
    for p in sorted((ROOT/'cao50-feed').glob('*.json')):
        try:
            r=json.loads(p.read_text());t=int(r['open_ts'])
            if not min(rows)<=t<slot:continue
            if t in rows:continue
            k=validate_record(r);v=tuple(map(float,[k['o'],k['h'],k['l'],k['c'],k['q'],k['Q']]))
            merge(rows,t,v);ev.append({'final_stream_hour':iso(t),'sha256':r['raw_sha256']})
        except Exception as e:ev.append({'stream_file':p.name,'error':str(e)[:200]})
    # Retain authenticated-source response bytes across transient access failures.
    # These are historical inputs only, never evidence of a timely paper observation.
    cache_dirs={OUT/'source-cache',ROOT/'transition-coverage'/'source-cache',ROOT/'live-transition'/'source-cache'}
    for p in sorted({p for d in cache_dirs for p in d.glob('rest-final-*.json')}):
        try:
            r=json.loads(p.read_text());added=recover_rest_evidence(r,rows,slot)
            if added:ev.append({'rest_cache_file':p.name,'sha256':r['sha256'],'restored_hours':added})
        except Exception as e:ev.append({'rest_cache_file':p.name,'error':str(e)[:200]})
    # Public REST if legally reachable. HTTP 451 is recorded, not bypassed.
    if any(t not in rows for t in range(max(last+H,slot-168*H),slot,H)):
        try:
            u='https://fapi.binance.com/fapi/v1/klines?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',interval='1h',endTime=slot*1000-1,limit=1000))
            import base64
            raw=get(u);received=time.time();sha=hashlib.sha256(raw).hexdigest()
            record={'url':u,'closed_before':slot,'received_ts':received,'sha256':sha,'raw_b64':base64.b64encode(raw).decode()}
            added=recover_rest_evidence(record,rows,slot)
            write(OUT/'source-cache'/('rest-final-'+str(slot)+'-'+sha+'.json'),record)
            ev.append({'futures_rest_sha256':sha,'restored_hours':added,'received_utc':iso(received)})
        except Exception as e:ev.append({'futures_rest_error':str(e)[:200]})
    # Same exchange, independent official interval: only complete prior UTC days.
    # Verify every overlapping hourly row before accepting any reconstructed inputs.
    for day in range(last//DAY*DAY,today,DAY):
        if all(t in rows for t in range(day,day+DAY,H)):continue
        try:
            a,h,n=archive_quarter_day(day,rows)
            added=sum(t not in rows for t in a)
            for t,v in a.items():
                if t not in rows:merge(rows,t,v)
            ev.append({'official_15m_archive_day':iso(day),'sha256':h,'verified_hourly_overlaps':n,'restored_hours':added})
        except Exception as e:ev.append({'official_15m_archive_day':iso(day),'error':str(e)[:200]})
    start=min(rows);assert start%DAY==0
    ts=np.arange(start,slot+H,H,dtype=np.int64);b=np.full((len(ts),7),np.nan);b[:,0]=ts
    for t,v in rows.items():
        if start<=t<slot:b[(t-start)//H,1:]=v
    # Current decision row has no candle yet. NaN never becomes a price input.
    missing=ts[:-1][~np.isfinite(b[:-1,4])]
    ev.append({'warmup_start':iso(start),'last_finalized':iso(max(rows)),'expected_closed_hours':len(ts)-1,'missing_closed_hours':int(len(missing)),'missing_hours_utc':[iso(int(x)) for x in missing],'last_hour_available':bool(np.isfinite(b[-2,4]))})
    return b
def funding_history(ev,slot):
    rates,months=funding();last=max(rates);cursor=last//H*H+H
    # Official monthly settlements for newly published months, with checksum.
    month=dt.datetime.fromtimestamp(last,UTC).date().replace(day=1)
    while True:
        month=(month.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
        if month>=dt.datetime.fromtimestamp(slot,UTC).date().replace(day=1):break
        key=month.isoformat()[:7];u='https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-'+key+'.zip'
        try:
            raw=get(u);sha=get(u+'.CHECKSUM').decode().split()[0].lower()
            if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('funding checksum mismatch')
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
                    t=int(r['calc_time'])//1000;v=float(r['last_funding_rate'])
                    if not math.isfinite(v) or t%H:raise ValueError('bad funding row')
                    rates[t]=v
            ev.append({'funding_archive':key,'sha256':sha})
        except Exception as e:ev.append({'funding_archive':key,'error':str(e)[:200]});break
    try:
        u='https://fapi.binance.com/fapi/v1/fundingRate?'+urllib.parse.urlencode(dict(symbol='BTCUSDT',startTime=(max(rates)+1)*1000,endTime=slot*1000,limit=1000))
        raw=get(u)
        for r in json.loads(raw):
            t=int(r['fundingTime'])//1000;v=float(r['fundingRate'])
            if t<=slot and math.isfinite(v):rates[t]=v
        ev.append({'funding_rest_sha256':hashlib.sha256(raw).hexdigest()})
    except Exception as e:ev.append({'funding_rest_error':str(e)[:200]})
    ev.append({'last_actual_settled_funding':iso(max(rates))})
    return rates
def stream(url,kind):
    began=time.time();ws=websocket.create_connection(url,timeout=12)
    try:
        for _ in range(40):
            raw=ws.recv();received=time.time();z=json.loads(raw);z=z.get('data',z)
            if kind=='mark':
                if z.get('s')!='BTCUSDT' or z.get('e')!='markPriceUpdate':continue
                t=int(z['E'])/1000
                if abs(received-t)>60:continue
                p,r,nt=float(z['p']),float(z['r']),int(z['T'])//1000
                if p>0 and math.isfinite(r):return {'mark':p,'rate_indicative':r,'next_funding':nt,'ts':t,'received':received,'source':url,'sha256':hashlib.sha256(raw.encode()).hexdigest()}
            else:
                if z.get('s')!='BTCUSDT' or not all(k in z for k in ('b','a','B','A')):continue
                bid,ask,bs,as_=map(float,[z['b'],z['a'],z['B'],z['A']]);t=float(z.get('E',received*1000))/1000
                if not all(map(math.isfinite,[bid,ask,bs,as_])) or not 0<bid<=ask or min(bs,as_)<=0 or abs(received-t)>60:continue
                mid=(bid+ask)/2
                return {'bid':bid,'ask':ask,'bid_size':bs,'ask_size':as_,'mid':mid,'ts':t,'received':received,'exchange_timestamp_present':'E' in z,'source':url,'sha256':hashlib.sha256(raw.encode()).hexdigest()}
        raise ValueError('no fresh '+kind+' message')
    finally:ws.close()
def quote(kind):
    urls={'futures':['wss://fstream.binance.com/public/ws/btcusdt@bookTicker','wss://fstream.binance.com/ws/btcusdt@bookTicker'],'spot':['wss://data-stream.binance.vision/ws/btcusdt@bookTicker'],'mark':['wss://fstream.binance.com/market/ws/btcusdt@markPrice@1s','wss://fstream.binance.com/ws/btcusdt@markPrice@1s']}[kind]
    errors=[]
    for url in urls:
        try:return stream(url,kind)
        except Exception as e:errors.append(str(e))
    raise RuntimeError('; '.join(errors))
def roll(x,k):
    if k==0:return np.zeros(len(x))
    ok=np.isfinite(x);v=np.r_[0.,np.cumsum(np.where(ok,x,0.))];cnt=np.r_[0,np.cumsum(ok)];i=np.arange(len(x));j=np.maximum(0,i+1-k)
    # Original warmup denominator; after warmup require every requested observation.
    return np.where(cnt[i+1]-cnt[j]==i+1-j,(v[i+1]-v[j])/k,np.nan)
def daily_core(b):
    t=b[:,0].astype(np.int64);c=b[:,4];n=len(t);day=np.arange(n)//24;hr=np.arange(n)%24
    D=c[23::24];r=np.r_[0.,np.diff(np.log(D))];j=np.maximum(day-1,0);pc=np.r_[np.nan,c[:-1]]
    U=roll(np.maximum(r,0)**2,30)[j];V=roll(np.minimum(r,0)**2,30)[j];M=roll(D,180)[j];p=D[j];cal=np.array([dt.datetime.fromtimestamp(int(x),UTC).year%4==2 for x in t])
    valid=np.isfinite(U+V+M+p);base=np.where(valid,np.where(cal,-.25,np.where((p>M)&(U>1.5*V),.5,0.)),np.nan)
    vol=base*np.where(np.sqrt(U+V)>.04,.5,1.)
    rp=np.log(pc/p);u=roll(np.maximum(r,0)**2,29)[j]*29+np.maximum(rp,0)**2;d=roll(np.minimum(r,0)**2,29)[j]*29+np.minimum(rp,0)**2;m=(roll(D,179)[j]*179+pc)/180
    a=np.where(np.isfinite(u+d+m+pc),np.where(cal,-.25,np.where((pc>m)&(u>1.5*d),.5,0.)),np.nan)
    av=a*np.where(np.sqrt((u+d)/30)>.04,.5,1.)
    margin=(abs(pc/m-1)>.003)&(abs(u-1.5*d)/np.maximum(u+d,1e-10)>.10)
    base[:181*24]=0;vol[:181*24]=0;a[:181*24]=0;av[:181*24]=0
    result={'base':base,'vol':vol}
    for k,z,p0 in [('base',base,a),('vol',vol,av)]:
        for delay,frac in ((0,1.),(0,.5),(1,1.),(2,1.),(4,1.)):
            x=z.copy()
            for i in np.flatnonzero(hr==12):
                end=min(i+12,n);start=i+delay
                if start>=end:continue
                if not np.isfinite(p0[i]+z[i]):x[start:end]=np.nan
                elif margin[i] and p0[i]!=z[i]:x[start:end]=z[i]+frac*(p0[i]-z[i])
            result[f'{k}-noon-d{delay}-f{int(frac*100)}']=x
    return result
def intermediate(b,rates,clock,days,asym,fee):
    # Exact v1 state/label equations on available inputs. Unknown clocks propagate NaN.
    t=b[:,0].astype(np.int64);c=b[:,4];o=b[:,1];n=len(c);pc=np.r_[np.nan,c[:-1]]
    boundary=np.flatnonzero(t%(clock*H)==0);boundary=boundary[boundary>0]
    D=pc[boundary];r=np.r_[0.,np.diff(np.log(D))];L=days*24//clock;A=asym*24//clock
    def state(p,m,u,d):
        return np.where(np.isfinite(p+m+u+d),np.where((p>m)&(u>1.5*d),1.,np.where((p<m)&(d>1.5*u),-1.,0.)),np.nan)
    U=roll(np.maximum(r,0)**2,A);V=roll(np.minimum(r,0)**2,A);M=roll(D,L)
    x=state(D,M,U,V)*np.where(np.sqrt((U+V)*24/clock)>.04,.5,1.);x[:L+1]=0
    j=np.searchsorted(boundary,np.arange(n),side='right')-1;scheduled=np.where(j>=0,x[np.maximum(j,0)],0.)
    ids=np.flatnonzero(t%(clock*H)==clock//2*H);ids=ids[j[ids]>=L+1];jj=j[ids]
    rp=np.log(pc[ids]/D[jj]);u=(roll(np.maximum(r,0)**2,A-1)[jj]*(A-1)+np.maximum(rp,0)**2)/A;v=(roll(np.minimum(r,0)**2,A-1)[jj]*(A-1)+np.minimum(rp,0)**2)/A;m=(roll(D,L-1)[jj]*(L-1)+pc[ids])/L
    if A==1:u=np.maximum(rp,0)**2;v=np.minimum(rp,0)**2
    proposed=state(pc[ids],m,u,v)*np.where(np.sqrt((u+v)*24/clock)>.04,.5,1.)
    margin=(abs(pc[ids]/m-1)>.003)&(abs(np.maximum(u,v)-1.5*np.minimum(u,v))/np.maximum(u+v,1e-12)>.10)
    unknown=~np.isfinite(proposed+scheduled[ids]);missing=ids[unknown]
    a=(~unknown)&(proposed!=scheduled[ids]);ids=ids[a];proposed=proposed[a];margin=margin[a]
    old=scheduled[ids];end=ids+clock//2;safe=np.minimum(end,n-1);delta=.125*(proposed-old);future=scheduled[safe]
    fr=np.array([rates.get(int(z),0.) for z in t]);fund=np.r_[0.,np.cumsum(np.where(np.isfinite(o),o*fr,0.))]
    # All label endpoints and funding must be historically observed; exclude incomplete recent labels.
    last=max(rates);valid=(end<n)&(t[safe]<=last)&np.isfinite(o[ids]+o[safe]+future)
    # No price placeholder at the decision row and no current/future label in training.
    move=(o[safe]-o[ids]-(fund[safe+1]-fund[ids+1]))/o[ids]
    extra=.125*(abs(proposed-old)+abs(future-proposed)-abs(future-old));pay=delta*move-fee*extra
    valid &= np.isfinite(pay);confirmed=proposed==future;kind=np.where(old*proposed<0,2,np.where(abs(proposed)>abs(old),1,0));direction=np.sign(delta)
    accept=np.zeros(len(ids),bool)
    for k,i in enumerate(ids):
        mature=valid&(end<i-168)&(ids>=i-730*24)
        g=mature&(kind==kind[k])&(direction==direction[k])
        if g.sum()<20:g=mature&(kind==kind[k])
        q=int(g.sum())
        if q>=20:accept[k]=pay[g].sum()/(q+20)>.0005*abs(delta[k]) and (confirmed[g].sum()+10)/(q+20)>=.60
    res={'scheduled':scheduled*.125}
    for label,mask in [('raw',np.ones(len(ids),bool)),('margin',margin),('payoff',accept),('joint',margin&accept)]:
        z=scheduled.copy()
        for i,p,yes in zip(ids,proposed,mask):
            if yes:z[i:min(i+clock//2,n)]=p
        for i in missing:z[i:min(i+clock//2,n)]=np.nan
        res[label]=z*.125
    return res
def strategies(b,rates):
    t=b[:,0].astype(np.int64);C=daily_core(b);noon=C['vol-noon-d0-f100'];models={}
    def add(name,fee,w,carry=False):
        models[f'{name}-{round(fee*10000)}bp']={'target':float(w[-1]) if np.isfinite(w[-1]) else None,'fee':fee,'carry':carry,'rule':name}
    for fee in (.004,.008,.012,.016):
        for k,z in C.items():
            add(k,fee,z)
            if fee in (.004,.008):add(k+'-carry',fee,z,True)
    for fee in (.004,.008,.012):
        add('cash',fee,np.zeros(len(t)));add('noon-control',fee,noon)
        for clock in (12,24,48,120):
            if fee==.012 and clock!=12:continue
            for days,asym in ((30,5),(90,15)):
                if fee==.012 and days!=90:continue
                P=intermediate(b,rates,clock,days,asym,fee)
                if fee!=.012:
                    for mode,z in P.items():
                        for ctx in ('cash','core'):
                            add(f'it-{clock}h-{days}d-{ctx}-{mode}',fee,z if ctx=='cash' else np.clip(noon+z,-.375,.625))
                if clock==12 and days==90:
                    for source in ('scheduled','payoff'):
                        for mode,hold in [('original',0),('sticky',0),('confirm',0),('original',24),('original',48),('sticky',24),('sticky',48),('confirm',24),('confirm',48)]:
                            w=P[source]
                            # Unknown source state can never become a filled zero or stale target.
                            if mode=='original' and hold==0:z=w
                            elif np.isfinite(w).all():z=persist(w,t,mode,hold)
                            else:z=np.full(len(t),np.nan)
                            for ctx in ('cash','core'):
                                add(f'friction-{ctx}-{source}-{mode}-{hold}h',fee,z if ctx=='cash' else np.clip(noon+z,-.375,.625))
        if fee in (.004,.008):
            add('funding-carry',fee,np.zeros(len(t)),True)
    return models
def initial(spec,ts):
    # Independent paper capital. Carry hybrids use fixed 50/50 initial capital.
    only=spec['rule']=='funding-carry';a=10000. if only or not spec['carry'] else 5000.
    return {'version':VERSION,'spec':{k:v for k,v in spec.items() if k!='target'},'started':ts,'cash':0. if only else a,'q':0.,'target':None,'carry_cash':a if spec['carry'] else 0.,'carry_q':0.,'carry_day':None,'fees':0.,'funding_actual':0.,'funding_estimate':0.,'funding_events':{},'funding_pending':{},'peak':10000.,'max_dd':0.,'fills':[],'observations':[],'last_slot':None,'last_ts':None}
def fill_leg(delta,book,fee):
    if abs(delta)<1e-12:return {'delta':0.,'px':book['mid'],'cost':0.,'cash_delta':0.}
    px=book['ask'] if delta>0 else book['bid'];size=book['ask_size'] if delta>0 else book['bid_size'];mid=book['mid']
    if abs(delta)>size:raise ValueError('insufficient observed top-of-book depth')
    spread=abs(delta)*abs(px-mid);cost=max(spread,abs(delta)*mid*fee)
    return {'delta':delta,'px':px,'cost':cost,'cash_delta':-delta*px-max(0.,cost-spread)}
def equity(a,f,s):
    return a['cash']+a['q']*f['mid']+a['carry_cash']+a['carry_q']*((s['mid'] if s else 0.)-f['mid'])
def apply_funding(a,rates,snapshots,slot,b):
    # Charge only position held before settlement; no retroactive trades. Estimate
    # a known 8h settlement only from a pre-event public mark snapshot, then reconcile.
    last=a['last_ts']
    if last is None:return
    known=set(t for t in rates if a['started']<t<=slot and str(t) not in a['funding_events'])
    expected=set(range((int(last)//(8*H)+1)*8*H,slot+1,8*H))|{int(k) for k in snapshots if last<int(k)<=slot}
    for t in sorted(known|expected):
        k=str(t)
        if k in a['funding_events'] or k in a['funding_pending']:continue
        dq,cq=a['q'],a['carry_q']
        if t<=last:
            dq=cq=0.
            for z in a['fills']:
                if dt.datetime.fromisoformat(z['utc']).timestamp()>=t:continue
                if z['leg']=='perpetual':dq+=z['delta']
                elif z['leg']=='carry-spot':cq+=z['delta']
        a['funding_pending'][k]={'direction_q':dq,'carry_q':cq,'price':None,'estimate':None}
        if dq==cq==0:
            a['funding_events'][k]={'rate':None,'amount':0.,'status':'flat_no_funding'};del a['funding_pending'][k]
    for k,p in list(a['funding_pending'].items()):
        t=int(k);i=int((t-int(b[0,0]))//H);px=float(b[i,1]) if 0<=i<len(b) and np.isfinite(b[i,1]) else p['price']
        snap=snapshots.get(k)
        if px is None and snap:px=snap['mark']
        if px is None:continue
        p['price']=px
        if t not in rates and t<max(rates) and t>=min(rates):
            # Complete published history resolves a provisional expected event that did not settle.
            old=p['estimate'] or 0.;oldrate=p.get('estimate_rate',0.);oldpx=p.get('estimate_price',px)
            a['cash']+=p['direction_q']*oldpx*oldrate;a['carry_cash']-=p['carry_q']*oldpx*oldrate;a['funding_estimate']-=old
            a['funding_events'][k]={'rate':None,'amount':0.,'status':'no_event_in_published_history'};del a['funding_pending'][k];continue
        if t in rates:
            rate=rates[t];z=(p['carry_q']-p['direction_q'])*px*rate
            # Separate sleeve balances, remove any previously booked provisional estimate.
            old=p['estimate'] or 0.;oldrate=p.get('estimate_rate',0.);oldpx=p.get('estimate_price',px)
            a['cash']-=p['direction_q']*(px*rate-oldpx*oldrate);a['carry_cash']+=p['carry_q']*(px*rate-oldpx*oldrate)
            a['funding_estimate']-=old;a['funding_actual']+=z;a['funding_events'][k]={'rate':rate,'amount':z,'price':px,'status':'actual_rate_mark_proxy'};del a['funding_pending'][k]
        elif snap and p['estimate'] is None and 0<t-snap['ts']<=3600:
            rate=snap['rate_indicative'];z=(p['carry_q']-p['direction_q'])*px*rate
            a['cash']-=p['direction_q']*px*rate;a['carry_cash']+=p['carry_q']*px*rate;a['funding_estimate']+=z;p['estimate']=z;p['estimate_rate']=rate;p['estimate_price']=px
def observe(a,spec,slot,f,s,mark,rates,snapshots,b,now):
    if a['last_slot']==slot and not (a['observations'] and a['observations'][-1]['errors']):return False
    if not f or (spec['carry'] and not s):return False
    if spec['carry'] and abs(f['received']-s['received'])>30:return False
    apply_funding(a,rates,snapshots,slot,b)
    w=spec['target'];errors=[];fills=[];fee=spec['fee']
    if w is None:errors.append('SIGNAL_INPUT_GAP')
    # Independent directional balance, same target-change sizing as historical replay.
    if w is not None and spec['rule']!='funding-carry' and a['target']!=w:
        e=a['cash']+a['q']*f['mid']
        if e<=0:errors.append('NONPOSITIVE_DIRECTIONAL_EQUITY')
        else:
            try:
                q=w*e/f['mid'];z=fill_leg(q-a['q'],f,fee)
                a['cash']+=z['cash_delta'];a['q']=q;a['target']=w;a['fees']+=z['cost']
                if z['delta']:fills.append({'leg':'perpetual','target':w,**z})
            except ValueError as e:errors.append(str(e))
    if spec['carry']:
        # Exact equal-unit hedge; all-or-none virtual two-leg fill.
        day=slot//DAY;eq=a['carry_cash']+a['carry_q']*(s['mid']-f['mid'])
        if eq>0 and a['carry_day']!=day:
            q=a['carry_q']
            if q==0 or q*max(s['mid'],f['mid'])/eq>.35:q=.25*eq/max(s['mid'],f['mid'])
            try:
                d=q-a['carry_q'];x=fill_leg(d,s,fee);y=fill_leg(-d,f,fee)
                a['carry_cash']+=x['cash_delta']+y['cash_delta'];a['carry_q']=q;a['fees']+=x['cost']+y['cost'];a['carry_day']=day
                if d:fills.extend([{'leg':'carry-spot',**x},{'leg':'carry-perpetual',**y}])
            except ValueError as e:errors.append('carry: '+str(e))
    eq=equity(a,f,s);a['peak']=max(a['peak'],eq);a['max_dd']=max(a['max_dd'],1-eq/a['peak'])
    a['fills'].extend({'slot':slot,'utc':iso(now),**x} for x in fills)
    a['last_ts']=now;a['last_slot']=slot
    a['observations'].append({'slot':slot,'utc':iso(now),'equity':eq,'target':w,'held_target':a['target'],'q':a['q'],'carry_q':a['carry_q'],'mark':f['mid'],'fees':a['fees'],'funding_actual':a['funding_actual'],'funding_estimate':a['funding_estimate'],'pending_funding':len(a['funding_pending']),'fills':len(fills),'errors':errors})
    return True
def dashboard():
    return """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>BTC prospective paper lab</title><style>body{font:15px system-ui;background:#101827;color:#e5edf6;margin:24px;max-width:1200px}a{color:#7cd9ff}table{border-collapse:collapse;width:100%}td,th{padding:7px;border-bottom:1px solid #344155;text-align:left}input{padding:8px;width:320px}pre{white-space:pre-wrap}small{color:#afbdd0}</style><h1>BTC prospective paper lab</h1><p>Research only. Independent $10,000 accounts. Actual observed public quotes, hypothetical fills; funding may be provisional or unpriced. No historical fills or actual orders.</p><div id="status">Loading...</div><input id="filter" placeholder="Filter accounts"><table><thead><tr><th>Account</th><th>Equity</th><th>Return</th><th>Fills</th><th>Observed DD</th><th>Data status</th></tr></thead><tbody id="rows"></tbody></table><script>const statusEl=document.getElementById('status'),rows=document.getElementById('rows'),filter=document.getElementById('filter');let data;const f=x=>x==null?'—':Number(x).toFixed(2);function draw(){rows.innerHTML='';for(const a of data.accounts){if(!a.id.includes(filter.value))continue;let r=document.createElement('tr');for(const v of [a.id,f(a.equity),a.equity==null?'—':f((a.equity/10000-1)*100)+'%',a.fills,f(a.dd*100)+'%',a.status]){let c=document.createElement('td');c.textContent=v;r.append(c)}let l=document.createElement('a');l.href='accounts/'+a.id+'.html';l.textContent=a.id;r.cells[0].replaceChildren(l);rows.append(r)}}fetch('summary.json?'+Date.now()).then(r=>r.json()).then(j=>{data=j;statusEl.textContent='Last attempt: '+j.utc+' | '+j.status+' | '+j.accounts.length+' accounts | '+j.observed+' observed this slot | '+j.errors.join('; ');draw();filter.oninput=draw}).catch(e=>statusEl.textContent='Summary unavailable: '+e)</script>"""
def account_page(id):
    return """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Paper account</title><style>body{font:15px system-ui;background:#101827;color:#e5edf6;margin:24px;max-width:1050px}a{color:#7cd9ff}pre{white-space:pre-wrap}table{border-collapse:collapse;width:100%}td,th{padding:6px;border-bottom:1px solid #344155;text-align:left}svg{width:100%;height:200px;background:#192435}</style><a href="../">All accounts</a><h1 id="name"></h1><p>Paper only. Funding may remain provisional. Marked equity is not executable liquidation value.</p><div id="stats"></div><svg id="chart" viewBox="0 0 800 200"></svg><h2>Paper fills</h2><pre id="fills"></pre><h2>Latest observations</h2><pre id="obs"></pre><script>const id="""+json.dumps(id)+""";document.getElementById('name').textContent=id;const stats=document.getElementById('stats'),chart=document.getElementById('chart'),fills=document.getElementById('fills'),obs=document.getElementById('obs');fetch(id+'.json?'+Date.now()).then(r=>r.json()).then(a=>{let o=a.observations,e=o.map(x=>x.equity),last=o.at(-1);stats.textContent=last?'Equity $'+last.equity.toFixed(2)+' | Return '+((last.equity/10000-1)*100).toFixed(3)+'% | Observed max DD '+(100*a.max_dd).toFixed(2)+'% | Fills '+a.fills.length+' | Pending funding '+last.pending_funding+' | Last '+last.utc:'No verified quote observation yet';if(e.length){let lo=Math.min(10000,...e),hi=Math.max(10000,...e),p=e.map((v,i)=>(10+780*i/Math.max(e.length-1,1))+','+(190-180*(v-lo)/Math.max(hi-lo,1))).join(' ');chart.innerHTML='<polyline fill="none" stroke="#6ee7b7" stroke-width="2" points="'+p+'"/>'}fills.textContent=JSON.stringify(a.fills.slice(-100),null,2);obs.textContent=JSON.stringify(o.slice(-30),null,2)}).catch(e=>stats.textContent=String(e))</script>"""
def main():
    if os.environ.get('TRADING_MODE')!='paper':raise RuntimeError('paper only')
    OUT.mkdir(exist_ok=True);DATA.mkdir(exist_ok=True);LOG.mkdir(exist_ok=True)
    now=time.time();slot=int(now)//H*H;ev=[];errors=[]
    cache=OUT/'funding_snapshots.json';snap=json.loads(cache.read_text()) if cache.exists() else {}
    with cf.ThreadPoolExecutor(max_workers=5) as pool:
        jobs={k:pool.submit(quote,k) for k in ('futures','spot','mark')}
        bars=pool.submit(candles,slot,ev);fund=pool.submit(funding_history,ev,slot)
        b=bars.result();rates=fund.result();models=strategies(b,rates)
        # Obtain fresh quotes again after model computation, rather than use aged quotes.
        q={}
        for k,j in jobs.items():
            try:q[k]=j.result()
            except Exception as e:q[k]=None;errors.append(k+': '+str(e)[:200])
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        jobs={k:pool.submit(quote,k) for k in q if q[k] is None or time.time()-q[k]['received']>30}
        for k,j in jobs.items():
            try:q[k]=j.result()
            except Exception as e:q[k]=None;errors.append(k+' retry: '+str(e)[:160])
    now=time.time()
    if int(now)//H*H!=slot:errors.append('hour changed during input acquisition');q['futures']=None
    for k in ('futures','spot','mark'):
        if q[k] and now-q[k]['received']>45:q[k]=None;errors.append(k+' stale')
    if q['mark']:
        z=q['mark'];k=str(z['next_funding'])
        if k not in snap or z['ts']>snap[k]['ts']:snap[k]=z
    write(cache,snap)
    summary=[];observed=0;fills=0;new=0
    for id,spec in sorted(models.items()):
        p=DATA/(id+'.json');a=json.loads(p.read_text()) if p.exists() else initial(spec,now)
        assert a['spec']=={k:v for k,v in spec.items() if k!='target'}
        if not p.exists():new+=1
        n0=len(a['fills']);ok=observe(a,spec,slot,q['futures'],q['spot'],q['mark'],rates,snap,b,now);observed+=int(ok);fills+=len(a['fills'])-n0
        write(p,a);page=DATA/(id+'.html')
        page.write_text(account_page(id))
        last=a['observations'][-1] if a['observations'] else None
        status=('; '.join(last['errors']) or ('OBSERVED_FUNDING_PROVISIONAL' if a['funding_pending'] else 'OBSERVED')) if last and last['slot']==slot else 'NO_CURRENT_OBSERVATION'
        summary.append({'id':id,'equity':last['equity'] if last else None,'fills':len(a['fills']),'dd':a['max_dd'],'status':status,'last_slot':last['slot'] if last else None,'pending_funding':len(a['funding_pending'])})
    rec={'code_sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),'version':VERSION,'slot':slot,'utc':iso(now),'status':'OBSERVATION' if observed else 'NO_NEW_OBSERVATION','observed':observed,'new_accounts':new,'new_fills':fills,'errors':errors,'sources':ev,'quotes':q,'accounts':summary}
    log=LOG/(iso(slot)[:10]+'.jsonl');prev=None
    if log.exists():
        lines=log.read_text().splitlines()
        if lines:
            for line in lines:
                old=json.loads(line);h=old.pop('sha256')
                if old['previous_daily_record_sha256']!=prev or digest(old)!=h:raise ValueError('observation ledger hash mismatch')
                prev=h
    rec['previous_daily_record_sha256']=prev;rec['sha256']=digest(rec)
    with log.open('a') as f:f.write(json.dumps(rec,separators=(',',':'),allow_nan=False)+'\n')
    write(OUT/'summary.json',rec);(OUT/'index.html').write_text(dashboard())
    print(json.dumps({k:rec[k] for k in ('slot','utc','status','observed','new_accounts','new_fills','errors')},indent=2))
if __name__=='__main__':main()
