"""Cross-venue intraday discovery: Binance spot vs USD-M perp, distinct research hypotheses.
Public checksum-verified archives. No order API. No frozen strategy modification.
"""
import csv,datetime as dt,hashlib,io,json,math,pathlib,urllib.request,zipfile,concurrent.futures as cf,time
import numpy as np
import interrupted_replay as ir
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def get(url):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-public-research/1.0'}),timeout=30) as f:return f.read()
        except Exception:
            if k==2:raise
            time.sleep(2**k)
def acquire():
    root=ROOT/'spot_archive';root.mkdir(exist_ok=True)
    months=[f'{y}-{m:02d}' for y in range(2020,2027) for m in range(1,13) if (y,m)<(2026,12)]
    def job(month):
        name=f'BTCUSDT-1h-{month}.zip';p=root/name;meta=p.with_suffix('.json')
        url='https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1h/'+name
        if p.exists() and meta.exists():
            raw=p.read_bytes();digest=json.loads(meta.read_text())['sha256']
        else:
            digest=get(url+'.CHECKSUM').decode().split()[0];raw=get(url)
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('spot checksum mismatch '+month)
        rows={}
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
                if not r or not r[0].isdigit():continue
                ts=int(r[0]);ts=ts//(1000000 if ts>=10**15 else 1000)
                b=tuple(map(float,[r[1],r[2],r[3],r[4],r[7],r[10]]))
                if ts%H or ts in rows or not 0<b[2]<=min(b[0],b[3])<=max(b[0],b[3])<=b[1] or not 0<=b[5]<=b[4]:raise ValueError('bad spot bar '+month)
                rows[ts]=b
        d=dt.date.fromisoformat(month+'-01');e=(d.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
        start=stamp(d.isoformat());end=stamp(e.isoformat())
        expected=set(range(start,end,H))
        if not set(rows)<=expected:raise ValueError('out-of-window spot bar '+month)
        missing=len(expected-set(rows))
        if missing:print('spot gap',month,missing,flush=True)
        if not p.exists():p.write_bytes(raw)
        if not meta.exists():meta.write_text(json.dumps({'url':url,'sha256':digest,'rows':len(rows),'missing_hours':missing})+'\n')
        return rows
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        allrows=list(pool.map(job,months))
    return {t:r for z in allrows for t,r in z.items()}
def roll(x,n):
    s=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (s[i+1]-s[np.maximum(0,i+1-n)])/n
def lag(x,k):
    y=np.zeros_like(x);y[k:]=x[:-k];return y
def main():
    spot=acquire();fut=ir.load();rates,_=funding();b=np.array([r for r in fut if stamp('2020-01-01')<=r[0]<stamp('2026-12-01')]);t=b[:,0].astype('int64');assert np.all(np.diff(t)==H)
    present=np.array([int(x) in spot for x in t]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in t]);p=sp[:,3];f=b[:,4];basis=np.log(f/p)
    # Placeholders are never eligible signal inputs. Require every hour in 90-day feature window.
    valid=lag(roll(present.astype(float),2161),1)>=1.-1e-12;valid[:2162]=False
    z=(basis-roll(basis,168))/np.maximum(np.sqrt(np.maximum(roll(basis*basis,168)-roll(basis,168)**2,0)),.00015)
    ss=2*sp[:,5]-sp[:,4];fs=2*b[:,6]-b[:,5]
    def flow(x,v,k):return roll(x,k)/np.maximum(roll(v,k),1)
    sf=flow(ss,sp[:,4],4);ff=flow(fs,b[:,5],4);sf24=flow(ss,sp[:,4],24)
    r4=np.log(p)-lag(np.log(p),4);r24=np.log(p)-lag(np.log(p),24)
    mom=np.log(p)-lag(np.log(p),168);trend=np.sign(p-roll(p,2160));reg=np.where((trend==np.sign(mom)),trend,0)
    # Prior completed candle only. 6 economically distinct hypotheses.
    raw={
    'spot-leads':np.where((abs(sf)>.08)&(np.sign(sf)!=np.sign(ff))&(np.sign(r4)==np.sign(sf)),np.sign(sf),0),
    'spot-absorption':np.where((abs(sf24)>.04)&(np.sign(sf24)==-np.sign(r24)),np.sign(sf24),0),
    'basis-extreme':np.where(abs(z)>2,-np.sign(z),0),
    'basis-flow-agree':np.where((abs(z)>1.5)&(np.sign(sf)==-np.sign(z)),-np.sign(z),0),
    'dual-market-impulse':np.where((abs(sf)>.08)&(abs(ff)>.08)&(np.sign(sf)==np.sign(ff))&(np.sign(r4)==np.sign(sf)),np.sign(sf),0),
    'perp-crowd-reversal':np.where((abs(ff)>.08)&(np.sign(ff)==np.sign(r4))&(np.sign(sf)!=np.sign(ff)),-np.sign(ff),0)}
    raw={k:np.where(valid,lag(v,1),0).astype(int) for k,v in raw.items()};reg=np.where(valid,lag(reg,1),0)
    fr=np.array([rates.get(int(x),0.) for x in t]);o=b[:,1]
    windows={'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-11-30')}
    W={k:(np.searchsorted(t,stamp(l)),np.searchsorted(t,stamp(e))) for k,(l,e) in windows.items()}
    for s,e in W.values():
        ev=sorted(k for k in rates if t[s]<=k<t[e]);assert ev and ev[0]-t[s]<=24*H and t[e]-ev[-1]<=24*H and max(np.diff(ev))<=24*H
    def sim(signal,hold,gate,fee,s,e):
        cash=1.;q=0.;expiry=-1;entries=0;peak=1.;dd=0.;R=[];X=[];gross=[];net=[];ent=0.;ent_eq=1.;costs=0.;funds=0.;trfund=0.
        for i in range(s,e):
            pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;funds+=f;trfund+=f
            if q and (i>=expiry or i==e-1):
                z=abs(q)*o[i]*fee;cash+=q*o[i]-z;costs+=z
                gross.append(np.sign(q)*(o[i]/ent-1));net.append(cash/ent_eq-1);q=0.
            if not q and i>expiry and i+hold<e-1 and t[i]%(4*H)==0 and signal[i] and (not gate or signal[i]==reg[i]):
                ent=o[i];ent_eq=cash;q=signal[i]*.25*cash/o[i];z=abs(q)*o[i]*fee;cash-=q*o[i]+z;costs+=z;expiry=i+hold;entries+=1;trfund=0.
            high=cash+q*(b[i,2] if q>=0 else b[i,3]);low=cash+q*(b[i,3] if q>=0 else b[i,2]);peak=max(peak,pre,high);dd=max(dd,1-low/peak)
            R.append((cash+q*o[i+1])/pre-1);X.append(o[i+1]/o[i]-1)
        y=np.prod(1+np.array(R).reshape(-1,24),1)-1;x=np.prod(1+np.array(X).reshape(-1,24),1)-1
        return y,x,{**stats(y,x),'entries':entries,'intrahour_dd_upper':dd,'fees':costs,'funding_paid':funds,'mean_gross_notional_trade':float(np.mean(gross)) if gross else None,'mean_net_account_trade':float(np.mean(net)) if net else None,'win_rate':float(np.mean(np.array(net)>0)) if net else None}
    results={};vectors={}
    for name,signal in raw.items():
        for hold in (4,12,24):
            for gate in (False,True):
                key=f'{name}-{hold}h'+('-regime' if gate else '');results[key]={};vectors[key]={}
                for fee in (0.,.004,.008):
                    cost=str(int(fee*10000))+'bp';results[key][cost]={}
                    for p,(s,e) in W.items():
                        y,x,m=sim(signal,hold,gate,fee,s,e);results[key][cost][p]=m
                        if fee==.008:vectors[key][p]=y
        print('completed',name,flush=True)
    n=len(results)
    for v in results.values():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_bonferroni_p']=min(1.,n*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k,v in results.items() if v['80bp']['dev']['entries']>=20 and v['80bp']['dev']['alpha']>0 and v['80bp']['dev']['cagr']>0],key=lambda k:results[k]['80bp']['dev']['hac30'] or -999,reverse=True)[:5]
    rc={};ci={}
    for p,(s,e) in W.items():
        x=np.prod((o[s+1:e+1]/o[s:e]).reshape(-1,24),1)-1
        rc[p]=reality(np.array([v[p] for v in vectors.values()]),x)
        for k in shortlist:ci.setdefault(k,{})[p]=boot(vectors[k][p],x)
    passes=[k for k in shortlist if all(results[k]['80bp'][p]['entries']>=20 and results[k]['80bp'][p]['alpha']>0 and results[k]['80bp'][p]['cagr']>0 and results[k]['80bp'][p]['batch_bonferroni_p'] is not None and results[k]['80bp'][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    out={'note':'36 cross-market hypotheses, checksum-verified Binance spot/futures hourly aligned by UTC. 4h entry grid, 4/12/24h holds, 25% long or short, independent windows, 0/40/80bp per side plus archived funding. No fees on informational spot feed; trades hypothetical perpetual next opens. No real fills or untouched holdout. Batch-only multiplicity.','source_hours':len(t),'missing_spot_hours':int((~present).sum()),'excluded_feature_hours':int((~valid).sum()),'spot_archives':83,'count':n,'windows':windows,'shortlist':shortlist,'within_batch_reality':rc,'bootstrap':ci,'passes':passes,'results':results}
    (ROOT/'cross_market_intraday_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n');print(json.dumps({k:v for k,v in out.items() if k!='results'},indent=2))
if __name__=='__main__':main()
