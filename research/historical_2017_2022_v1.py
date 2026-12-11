"""Fixed 2017–2022 historical stress check. No tuning, no deployment.
Daily historical proxy, spot intraday proxy, actual archived futures/funding separately.
"""
import numpy as np,math,json,pathlib,datetime as dt,csv,io,zipfile,hashlib,concurrent.futures as cf
import interrupted_replay as ir
from intraday_funding_audit import funding
from cross_market_intraday_v1 import get
from positive_component_hybrid_v1 import build
from allweather_components_v1 import features,replay,ci_delta,regime_stats
from mechanism_discovery_v1 import stats,boot,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
# Lock the recently reported candidates; no search or parameter changes.
CAND=[('base','none','any',0.,8,'full'),('vol','none','any',0.,8,'full'),('trend-short','none','any',0.,8,'full'),('cash','none','any',0.,8,'full'),
('base','pullback','range',.125,24,'full'),('vol','pullback','range',.125,24,'full'),('trend-short','pullback','range',.125,24,'full'),('cash','pullback','range',.125,24,'full'),
('vol','shock-reversal','range',.125,24,'trim'),('trend-short','shock-reversal','any',.125,24,'full')]
NAMES=['|'.join(map(str,s)) for s in CAND]
BI={x[0]:i for i,x in enumerate(CAND[:4])}
def spotdata():
    months=[f'{y}-{m:02d}' for y in range(2017,2023) for m in range(1,13) if (2017,8)<=(y,m)<=(2022,12)]+['2023-01']
    def job(m):
        name=f'BTCUSDT-1h-{m}.zip';p=ROOT/'spot_archive'/name;meta=p.with_suffix('.json')
        url='https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1h/'+name
        if p.exists() and meta.exists():raw=p.read_bytes();sha=json.loads(meta.read_text())['sha256']
        else:raw=get(url);sha=get(url+'.CHECKSUM').decode().split()[0]
        assert hashlib.sha256(raw).hexdigest()==sha
        rows={};invalid=[];duplicates=set()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
                if not r or not r[0].isdigit():continue
                t=int(r[0])//1000;v=tuple(map(float,[r[1],r[2],r[3],r[4],r[7],r[10]]))
                if t in rows or t in duplicates:
                    rows.pop(t,None);duplicates.add(t);invalid.append(t);continue
                if t%H or not all(map(math.isfinite,v)) or not 0<v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] or not 0<=v[5]<=v[4]:
                    invalid.append(t);continue
                rows[t]=v
        return rows,{'month':m,'sha256':sha,'rows':len(rows),'invalid_rows':len(invalid),'invalid_examples':invalid[:5],'url':url}
    with cf.ThreadPoolExecutor(max_workers=8) as pool:parts=list(pool.map(job,months))
    rows={t:v for r,m in parts for t,v in r.items()}
    return rows,[m for r,m in parts]
def core(b):
    w,v,_=build(b)
    return {'base':w['trend-asym__calendar'],'vol':w['trend-asym__calendar']*np.where(v>.04,.5,1.),'trend-short':w['trend-asym__calendar-trend'],'cash':np.zeros(len(b))}
def summarize(Y,X,reg,ms):
    out={}
    for i,k in enumerate(NAMES):
        y=Y[i];base=Y[BI[CAND[i][0]]]
        m=ms[i];z=stats(y,X);d=y-base
        # paired incremental HAC: compare to exact core, no BTC beta adjustment here
        u=d-d.mean();n=len(d);g=u@u/n
        for L in range(1,min(30,n-1)+1):g+=2*(1-L/31)*(u[L:]@u[:-L])/n
        h=float(d.mean()/math.sqrt(g/n)) if g>1e-24 else None
        out[k]={**z,**m,'total_return':float(np.prod(1+y)-1),'baseline_return':float(np.prod(1+base)-1),'incremental_return':float(np.prod(1+y)-np.prod(1+base)),'incremental_hac30':h,'incremental_p_1404_floor':min(1.,1404*.5*math.erfc(h/math.sqrt(2))) if h is not None else None,'incremental_ci':ci_delta(y,base),'alpha_ci':boot(y,X),'regimes':regime_stats(y,X,reg,base),'positive_weeks':float(np.mean([np.prod(1+y[j:j+7])>1 for j in range(0,n,7)]))}
    return out
def future():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==H)
    rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);C=core(b);S,g,v=features(b,fr);S['none']=np.zeros(len(b),int)
    out={}
    for label,l,r in [('2020H2-2022','2020-07-01','2023-01-01'),('2020H2','2020-07-01','2021-01-01'),('2021','2021-01-01','2022-01-01'),('2022','2022-01-01','2023-01-01')]:
        s,e=np.searchsorted(t,[stamp(l),stamp(r)]);ev=sorted(x for x in rates if t[s]<=x<t[e]);assert ev and ev[0]-t[s]<=86400 and t[e]-ev[-1]<=86400 and max(np.diff(ev))<=86400
        X=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
        out[label]={'funding_events':len(ev),'btc_return':float(np.prod(1+X)-1)}
        for fee in (.004,.008):
            Y,M=replay(b,fr,C,S,g,v,s,e,fee,CAND);out[label][str(round(fee*10000))+'bp']=summarize(Y,X,g[s:e:24],M)
    return out
def spot():
    rows,manifest=spotdata()
    # Grid covers whole available days. Gap placeholders only support array alignment:
    # no account holds or trades on a missing day; signal disabled for next 192 complete hours.
    start=stamp('2017-08-18');end=stamp('2023-01-02');t=np.arange(start,end,H)
    present=np.array([int(x) in rows for x in t]);b=np.zeros((len(t),7));b[:,0]=t
    prev=1. # initial alignment placeholder; no eligible trade until after warmup
    for i,k in enumerate(t):
        z=rows.get(int(k))
        if z is not None:b[i,1:]=z;prev=z[3]
        else:b[i,1:5]=prev
    # Daily structure uses independent recorded Bitstamp daily bars, including full warmup.
    # This is a cross-venue historical proxy, not the futures strategy on its original venue.
    db=np.array(json.loads((ROOT.parent/'state.json').read_text())['bars']);dtm=db[:,0].astype(int)
    assert np.all(np.diff(dtm)==86400)
    D=db[:,4];r=np.r_[0.,np.diff(np.log(D))]
    from november_intraday_overlay_v1 import roll,lag
    tr=D>roll(D,180);asym=roll(np.maximum(r,0)**2,30)>1.5*roll(np.minimum(r,0)**2,30)
    bear=(D<roll(D,180))&(D/np.maximum(lag(D,60),1)-1<0)
    regime=np.where((D>roll(D,90))&(D/np.maximum(lag(D,30),1)-1>.03),1,np.where((D<roll(D,90))&(D/np.maximum(lag(D,30),1)-1<-.03),-1,0))
    j=np.searchsorted(dtm,t-t%86400)-1;assert np.all(dtm[j]==t-t%86400-86400)
    cal=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).year%4==2 for x in t])
    w=np.where(cal,-.25,np.where(tr[j]&asym[j],.5,0.));C={'base':w,'vol':w*np.where(np.sqrt(roll(r*r,30))[j]>.04,.5,1.),'trend-short':np.where(cal&bear[j],-.25,np.where(tr[j]&asym[j],.5,0.)),'cash':np.zeros(len(t))}
    # Negative synthetic funding rate charges shorts 3bp/day, credits longs: avoid credit by separate replay modification below.
    fr=np.zeros(len(t));S,g,v=features(b,fr);S['none']=np.zeros(len(t),int)
    ok=lag(roll(present.astype(float),193),1)>=1-1e-12;ok[:193]=False
    for k in S:S[k]=np.where(ok,S[k],0)
    g=regime[j];dayok=present.reshape(-1,24).all(1)
    # At a known historical data gap reset to cash on prior available day; this retrospective
    # exclusion can bias results. Retain zero return on excluded days and report exact counts.
    # Financing is implemented in replay wrapper (adverse shorts only).
    out={}
    for label,l,r in [('2017partial-2019','2017-08-26','2020-01-01'),('2017partial','2017-08-26','2018-01-01'),('2018','2018-01-01','2019-01-01'),('2019','2019-01-01','2020-01-01'),('2020-2022','2020-01-01','2023-01-01'),('2017partial-2022','2017-08-26','2023-01-01')]:
        s,e=np.searchsorted(t,[stamp(l),stamp(r)]);n=(e-s)//24
        good=dayok[s//24:e//24].copy();good &= present[s+24:e+24:24] # terminal mark must be authentic
        cuts=np.flatnonzero(np.diff(np.r_[False,good,False].astype(int)))
        X=np.zeros(n)
        out[label]={'days':n,'excluded_days':int((~good).sum()),'segments':len(cuts)//2,'missing_hours':int((~present[s:e]).sum())}
        for fee in (.004,.008):
            Y=np.zeros((len(CAND),n));ms=[{'overlay_changes':0,'changes':0,'fees':0.,'funding_paid':0.,'segment_dd_max':0.} for _ in CAND]
            for a,z in zip(cuts[::2],cuts[1::2]):
                u,w0=s+24*a,s+24*z
                yy,mm=spot_replay(b,fr,C,S,g,v,u,w0,fee,CAND);Y[:,a:z]=yy
                X[a:z]=np.prod((b[u+1:w0+1,1]/b[u:w0,1]).reshape(-1,24),1)-1
                for i,m in enumerate(mm):
                    for k in ('overlay_changes','changes','fees','funding_paid'):ms[i][k]+=m[k] if k in ('overlay_changes','changes') else m[k]
                    ms[i]['segment_dd_max']=max(ms[i]['segment_dd_max'],m['intrahour_dd_upper'])
            out[label][str(round(fee*10000))+'bp']=summarize(Y,X,g[s:e:24],ms)
        out[label]['btc_return_excluding_gaps']=float(np.prod(1+X)-1)
    return out,manifest
def daily():
    a=np.array(json.loads((ROOT.parent/'state.json').read_text())['bars']);t=a[:,0].astype(int);assert np.all(np.diff(t)==86400)
    from november_intraday_overlay_v1 import roll,lag
    c=a[:,4];r=np.r_[0.,np.diff(np.log(c))];tr=lag(c>roll(c,180),1);asym=lag(roll(np.maximum(r,0)**2,30)>1.5*roll(np.minimum(r,0)**2,30),1)
    bear=lag((c<roll(c,180))&(c/np.maximum(lag(c,60),1)-1<0),1);cal=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).year%4==2 for x in t])
    w=np.where(cal,-.25,np.where(tr&asym,.5,0.));vol=lag(np.sqrt(roll(r*r,30)),1)
    C={'calendar-long-short':np.where(cal,-.25,.5),'base':w,'vol':w*np.where(vol>.04,.5,1.),'trend-short':np.where(cal&bear,-.25,np.where(tr&asym,.5,0.))}
    out={}
    for label,l,r in [('2017-2022','2017-01-01','2023-01-01'),('2017-2019','2017-01-01','2020-01-01')]+[(str(y),f'{y}-01-01',f'{y+1}-01-01') for y in range(2017,2023)]:
        s,e=np.searchsorted(t,[stamp(l),stamp(r)]);x=a[s+1:e+1,1]/a[s:e,1]-1;out[label]={'btc_return':float(np.prod(1+x)-1)}
        for fee in (.004,.008):
            z={}
            for k,w in C.items():
                cash=1.;q=0.;last=99.;Y=[];fees=fund=0.
                for i in range(s,e):
                    o=a[i,1];pre=cash+q*o
                    if w[i]!=last:
                        q1=w[i]*pre/o;f=abs(q1-q)*o*fee;cash-=(q1-q)*o+f;fees+=f;q=q1;last=w[i]
                    f=max(0.,-q)*o*.0003;cash-=f;fund+=f;mark=cash+q*a[i+1,1]
                    if i==e-1:mark-=abs(q)*a[i+1,1]*fee
                    Y.append(mark/pre-1)
                y=np.array(Y);z[k]={**stats(y,x),'total_return':float(np.prod(1+y)-1),'alpha_ci':boot(y,x)}
            out[label][str(round(fee*10000))+'bp']=z
    return out
# Reuse exact factorial code with only financing change: adverse synthetic short cost, no long credit.
# Source is pinned by the checked-in file version in this workflow commit.
src=(ROOT/'allweather_components_v1.py').read_text();body=src[src.index('def replay('):src.index('def ci_delta(')]
body=body.replace('def replay(','def spot_replay(').replace('f=q*o[i]*fr[i]','f=np.maximum(-q,0.)*o[i]*(.0003/24)')
exec(body)
def main():
    a=daily();f=future();print('daily and futures done',flush=True)
    (ROOT/'historical_2017_2022_partial.json').write_text(json.dumps({'daily':a,'futures':f},indent=2,allow_nan=False)+'\n')
    sp,manifest=spot()
    out={'note':'Frozen-for-this-test 10 policies, no tuning. Full 2017–2022 daily Bitstamp recorded price proxies (3bp/day adverse modeled short financing); Binance spot hourly from Aug26 2017 uses Bitstamp prior-day regime/core, modeled adverse short financing, excluded gaps and pre-gap liquidation with separate segment restarts. Excluded days zero benchmark/strategy returns; spot segment fee/funding sums are unscaled across independent restarts, segment DD not full-period intrahour DD. Actual Binance futures and settled funding from July2020 through Dec2022, next-open mark proxy; terminal liquidation. 2017–19 already used by structural research; 2020–22 already used by tactical research. No independent confirmation or actual fills. Carry before futures coverage not tested; no invented funding. 1404 multiplicity floor incomplete. No deployment.','fixed_specs':NAMES,'daily':a,'futures':f,'spot_proxy':sp,'spot_manifest':manifest}
    (ROOT/'historical_2017_2022_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False,default=lambda v:v.item() if isinstance(v,np.generic) else str(v))+'\n')
    print('complete',flush=True)
if __name__=='__main__':main()
