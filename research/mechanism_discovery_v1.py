"""New mechanism discovery v1. Paper/research only; independent from all frozen protocols.
Fixed hypotheses, separate chronological windows, two fee scenarios, historical funding.
No order-book replay, no untouched holdout claim.
"""
import datetime as dt, hashlib, json, math, pathlib
import numpy as np
import interrupted_replay as ir
from intraday_funding_audit import funding
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def stamp(s):return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())
def rolling(x,n):
    z=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x))
    y=(z[i+1]-z[np.maximum(0,i+1-n)])/n;y[:n-1]=np.nan
    return y
def lag(x,n):
    y=np.full(len(x),np.nan);y[n:]=x[:-n];return y
def build(a,fr):
    t=a[:,0].astype(np.int64);c=a[:,4];v=a[:,5];flow=2*a[:,6]-v
    log=np.log(c);r1=log-lag(log,1);r24=log-lag(log,24);r72=log-lag(log,72);r168=log-lag(log,168)
    vol=np.sqrt(rolling(np.nan_to_num(r1)**2,24));vslow=rolling(np.nan_to_num(vol,nan=0.),720);vslow[:743]=np.nan
    trend=np.sign(c-rolling(c,2160));moment=np.sign(r168);reg=np.where((trend>0)&(moment>0),1,np.where((trend<0)&(moment<0),-1,0))
    f24=rolling(flow,24)/np.maximum(rolling(v,24),1);f72=rolling(flow,72)/np.maximum(rolling(v,72),1)
    shock=rolling(v,6)/np.maximum(rolling(v,720),1)
    # Funding events at time t are NOT known before t. Only earlier settled rates used.
    # fr[i] is sum of settled rates over previous 72h at open i; aligned separately below.
    funding_signal=np.where(fr>.0015,-1,np.where(fr<-.0015,1,0))
    # Feature timestamps: all price/flow conditions evaluated at prior completed hourly close.
    raw={
      'funding-contrarian':funding_signal,
      'funding-trend-divergence':np.where(funding_signal==np.sign(r24),funding_signal,0),
      'volume-capitulation':np.where((shock>2)&(abs(r24)>.04)&(np.sign(r1)==-np.sign(r24)),-np.sign(r24),0),
      'flow-price-divergence':np.where((abs(f72)>.035)&(np.sign(f72)==-np.sign(r72))&(np.sign(f24)==np.sign(f72)),np.sign(f72),0),
      'compression-release':np.where((lag(vol,6)<.65*lag(vslow,6))&(abs(r24)>.015)&(np.sign(r24)==np.sign(f24)),np.sign(r24),0),
      'structural-short':np.where((reg==-1)&(r24>.02)&(r1<0),-1,0),
      'structural-long':np.where((reg==1)&(r24<-.02)&(r1>0),1,0),
      'slow-trend-control':np.where((reg!=0)&(np.sign(r72)==reg),reg,0),
    }
    return {k:np.nan_to_num(lag(x,1),nan=0.).astype(int) for k,x in raw.items()},np.nan_to_num(lag(reg,1),nan=0.).astype(int)
def simulate(a,rate,signal,reg,start,end,cadence,hold,gate,fee):
    # Independent cash start and terminal close at next available opening price.
    # Fixed holding window, no overlapping entries, same-direction renewal without turnover.
    t=a[:,0].astype(np.int64);o=a[:,1];hi=a[:,2];lo=a[:,3]
    cash=1.;q=0.;expires=0;side=0;entries=0;fund=0.;fees=0.;peak=1.;bound=0.
    rets=[];xs=[];turn=[];trades=[];trade_start=None;trade_equity=1.
    for i in range(start,end):
        pre=cash+q*o[i]
        charge=q*o[i]*rate[i];cash-=charge;fund+=charge
        target=side
        if i==end-1:target=0
        elif i>=expires:
            target=int(signal[i]) if t[i]%(cadence*H)==0 and (not gate or signal[i]==reg[i]) else 0
            if target:expires=i+hold
        cost=0.
        if target!=side:
            if side and trade_start is not None:trades.append((cash+q*o[i]-abs(q)*o[i]*fee)/trade_equity-1)
            e=cash+q*o[i];new=(.5 if target>0 else -.25 if target<0 else 0)*e/o[i]
            cost=abs(new-q)*o[i]*fee;cash-=(new-q)*o[i]+cost;q=new;fees+=cost
            if target:entries+=1;trade_start=i;trade_equity=e
            else:trade_start=None
            side=target
        upper=cash+q*(hi[i] if q>=0 else lo[i]);lower=cash+q*(lo[i] if q>=0 else hi[i]);peak=max(peak,pre,upper)
        bound=max(bound,1-lower/peak)
        eq=cash+q*o[i+1];rets.append(eq/pre-1);xs.append(o[i+1]/o[i]-1);turn.append(cost)
    # Hourly marks -> daily paired returns, no overlapping labels. All windows start/end UTC midnight.
    R=np.array(rets).reshape(-1,24);X=np.array(xs).reshape(-1,24)
    d=np.prod(1+R,axis=1)-1;x=np.prod(1+X,axis=1)-1
    return d,x,{'entries':entries,'intrahour_dd_upper':bound,'funding_paid':fund,'fees':fees,'mean_closed_trade_proxy':float(np.mean(trades)) if trades else None,'win_rate_proxy':float(np.mean(np.array(trades)>0)) if trades else None}
def stats(y,x):
    n=len(y);mu=float(y.mean());v=float(x.var());beta=float(np.mean((y-mu)*(x-x.mean()))/v) if v else 0.
    z=y-beta*x;alpha=float(z.mean());u=z-alpha
    def hac(L):
        g=float(u@u/n)
        for k in range(1,min(L,n-1)+1):g+=2*(1-k/(L+1))*float(u[k:]@u[:-k]/n)
        return alpha/math.sqrt(g/n) if g>1e-24 else None
    eq=np.r_[1.,np.cumprod(1+y)];dd=float(np.max(1-eq/np.maximum.accumulate(eq)));cagr=float(eq[-1]**(365/n)-1)
    sd=float(y.std());down=float(np.sqrt(np.mean(np.minimum(y,0)**2)))
    return {'days':n,'cagr':cagr,'alpha':alpha*365,'beta':beta,'max_dd':dd,'sharpe':mu/sd*math.sqrt(365) if sd else None,'sortino':mu/down*math.sqrt(365) if down else None,'calmar':cagr/dd if dd else None,'dd_aware_cagr':cagr*(1-dd),'hac7':hac(7),'hac30':hac(30),'positive_days':float(np.mean(y>0)),'annual_return':mu*365,'treynor':mu*365/beta if abs(beta)>1e-8 else None}
def boot(y,x,seed=8123,B=999):
    n=len(y);rng=np.random.default_rng(seed);result={}
    for L in (7,30):
        idx=(rng.integers(n,size=(B,math.ceil(n/L),1))+np.arange(L))%n;idx=idx.reshape(B,-1)[:,:n]
        X=x[idx];Y=y[idx];xm=X.mean(axis=1);ym=Y.mean(axis=1);v=((X-xm[:,None])**2).mean(axis=1)
        beta=np.divide(((X-xm[:,None])*(Y-ym[:,None])).mean(axis=1),v,out=np.zeros(B),where=v>0)
        al=(ym-beta*xm)*365
        result[str(L)]=[float(z) for z in np.quantile(al,[.025,.975])]
    return result
def reality(Y,x,seed=834,B=999):
    # Center all candidates' daily benchmark-residual means; joint circular blocks maintain cross-model dependence.
    X=x-x.mean();den=X@X;betas=(Y@X)/den;Z=Y-betas[:,None]*x
    m=Z.mean(axis=1);center=Z-m[:,None];n=len(x);actual=float(m.max());rng=np.random.default_rng(seed);out={}
    for L in (7,30):
        idx=(rng.integers(n,size=(B,math.ceil(n/L),1))+np.arange(L))%n;idx=idx.reshape(B,-1)[:,:n]
        hits=0
        for ids in idx:hits+=float(center[:,ids].mean(axis=1).max())>=actual
        out[str(L)]=(hits+1)/(B+1)
    return out
def main():
    b=ir.load();rates,months=funding();a=np.array(b,dtype=float);t=a[:,0].astype(np.int64)
    assert np.all(np.diff(t)==H)
    rate=np.array([rates.get(int(k),0.) for k in t]);fr=rolling(rate,72)
    # Convert rolling mean to sum. build shifts one hour: no funding observation at current decision.
    fr*=72
    raw,reg=build(a,fr)
    splits={'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}
    windows={k:(np.searchsorted(t,stamp(l)),np.searchsorted(t,stamp(r))) for k,(l,r) in splits.items()}
    for s,e in windows.values():
        assert (e-s)%24==0 and e<len(t)
        ev=sorted(k for k in rates if t[s]<=k<t[e])
        if not ev or ev[0]-t[s]>24*H or t[e]-ev[-1]>24*H or any(v-u>24*H for u,v in zip(ev,ev[1:])):raise ValueError('funding gap')
    # 8 mechanisms x 2 entry frequencies x 3 holds x 2 context gates = 96.
    # Development ranking fixed before inspecting validation / recent output.
    configs=[(name,c,h,g) for name in raw for c in (4,24) for h in (24,72,168) for g in (False,True)]
    results={};series={}
    for name,c,h,g in configs:
        key=f'{name}-{c}h-entry-{h}h-hold'+('-regime' if g else '')
        results[key]={};series[key]={}
        for fee in (.004,.008):
            cost=str(int(fee*10000))+'bp';results[key][cost]={}
            for p,(s,e) in windows.items():
                y,x,extra=simulate(a,rate,raw[name],reg,s,e,c,h,g,fee)
                results[key][cost][p]={**stats(y,x),**extra}
                if fee==.008:series[key][p]=y
        print('tested',key,flush=True)
    def score(k):
        z=results[k]['80bp']['dev'];return (z['hac30'] or -1e6) if z['entries']>=20 and z['cagr']>0 else -1e6
    order=sorted(results,key=score,reverse=True);shortlist=[k for k in order[:10] if score(k)>0]
    details={}
    for k in shortlist:
        details[k]={}
        for p,(s,e) in windows.items():
            x=np.prod((a[s+1:e+1,1]/a[s:e,1]).reshape(-1,24),axis=1)-1
            details[k][p]=boot(series[k][p],x)
    checks={}
    for p,(s,e) in windows.items():
        x=np.prod((a[s+1:e+1,1]/a[s:e,1]).reshape(-1,24),axis=1)-1
        checks[p]=reality(np.array([series[k][p] for k in results]),x)
    # One-sided family Bonferroni using HAC normal approximation. Prior project trial inventory missing.
    for k in results:
        for p,z in results[k]['80bp'].items():
            h=z['hac30'];z['within_batch_bonferroni']=min(1.,len(configs)*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    passes=[]
    for k in shortlist:
        v=results[k]['80bp']['validation'];r=results[k]['80bp']['recent']
        if all(z['cagr']>0 and z['alpha']>0 and z['entries']>=20 and z['within_batch_bonferroni'] is not None and z['within_batch_bonferroni']<.05 for z in (v,r)) and all(details[k][p]['30'][0]>0 for p in ('validation','recent')):passes.append(k)
    out={'note':'New fixed mechanism research, no untouched holdout. 96 rules, actual settled funding rates (traded open as funding mark), 40/80bp per side, 50% long/25% short notional, independent cash starts and terminal flatten, 7-day split gap. 999 paired circular bootstrap draws; centered residual max statistic within batch only. Mark-to-market daily DD and conservative intrahour upper bound. No order-book slippage verification or global trial correction. No deployment from this historical screen.','windows':splits,'source_bars':len(b),'config_count':len(configs),'shortlist':shortlist,'within_batch_reality_check':checks,'bootstrap':details,'historical_screen_passes':passes,'results':results}
    (ROOT/'mechanism_discovery_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in out.items() if k!='results'},indent=2,allow_nan=False))
if __name__=='__main__':main()
