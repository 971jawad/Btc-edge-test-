"""Cost-aware intraday discovery v1; separate new hypothesis, no frozen edits.
Hourly futures, causal ridge return estimates, rolling training, regime interactions,
independent long/short books, realized funding, no overlapping trades.
"""
import datetime as dt,json,math,pathlib
import numpy as np
import interrupted_replay as ir
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def lag(x,n):
    y=np.zeros_like(x);y[n:]=x[:-n];return y
def roll(x,n):
    s=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x))
    return (s[i+1]-s[np.maximum(0,i+1-n)])/n
def features(a,rates):
    t=a[:,0].astype('int64');c=a[:,4];v=a[:,5];f=2*a[:,6]-v;log=np.log(c)
    r=np.r_[0.,np.diff(log)]
    rr={k:log-lag(log,k) for k in (1,4,12,24,72,168,720)}
    vol={k:np.sqrt(np.maximum(roll(r*r,k),1e-10)) for k in (24,168,720)}
    for k in rr:rr[k][:k]=0
    trend=np.clip((log-roll(log,2160))/np.maximum(vol[720]*np.sqrt(2160),.02),-5,5)
    regime=np.where((trend>0)&(rr[168]>0),1,np.where((trend<0)&(rr[168]<0),-1,0))
    flow={k:roll(f,k)/np.maximum(roll(v,k),1) for k in (4,24,72)}
    relvol=np.log(np.maximum(roll(v,4),1)/np.maximum(roll(v,168),1))
    range_=np.log(a[:,2]/a[:,3])
    fr=np.array([rates.get(int(x),0.) for x in t])
    settle=roll(fr,72)*72
    # Current row i refers to last fully closed hour i-1 at decision open i.
    price=np.column_stack([rr[k]/np.maximum(vol[168]*np.sqrt(k),.001) for k in rr]+[trend,vol[24]/vol[720],relvol,roll(range_,4)/np.maximum(roll(range_,168),1e-5)])
    flowx=np.column_stack([flow[k] for k in flow]+[flow[24]-flow[72],flow[24]*rr[24],settle])
    X=np.column_stack([price,flowx])
    X=np.clip(X,-12,12);X=np.vstack([np.zeros((1,X.shape[1])),X[:-1]])
    reg=np.r_[0,regime[:-1]]
    return X,reg,fr,price.shape[1]
def predict(X,reg,o,t,h,group):
    n=len(t);y=np.zeros(n);y[:-h]=o[h:]/o[:-h]-1
    pred=np.full(n,np.nan);sigma=np.full(n,np.nan)
    P=X.shape[1]
    if group=='price':X=X[:,:11]
    if group=='flow':X=X[:,11:]
    # Regime interaction: top-down context and bottom-up inputs.
    if group=='hybrid':X=np.column_stack([X,X*(reg==1)[:,None],X*(reg==-1)[:,None]])
    dates=np.array([int(dt.datetime.fromtimestamp(int(z),dt.timezone.utc).strftime('%Y%m')) for z in t])
    cuts=np.r_[0,np.flatnonzero(np.diff(dates))+1,n]
    for l,e in zip(cuts,cuts[1:]):
        if t[l]<stamp('2022-01-01'):continue
        stop=l-168-h;start=max(2160,stop-365*24*2)
        ids=np.arange(start,stop,4)
        if len(ids)<1000:continue
        xx=X[ids];m=xx.mean(0);sd=np.maximum(xx.std(0),1e-6)
        z=np.clip((xx-m)/sd,-6,6);test=np.clip((X[l:e]-m)/sd,-6,6)
        yy=np.clip(y[ids],-.15,.15);ym=yy.mean()
        # Fixed ridge penalty 5% of sample count, no OOS tuning.
        coef=np.linalg.solve(z.T@z+np.eye(z.shape[1])*len(ids)*.05,z.T@(yy-ym))
        pred[l:e]=ym+test@coef
        sigma[l:e]=np.std(yy-ym-z@coef)
    return pred,sigma
def replay(a,fr,reg,pred,h,side,gate,fee,extra,s,e):
    t=a[:,0].astype('int64');o=a[:,1];hi=a[:,2];lo=a[:,3]
    cash=1.;q=0.;expire=0;entries=0;peak=1.;dd=0.;turn=0.;fund=0.;ret=[];bench=[];tr=[];entry_eq=1.
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f
        if q and (i>=expire or i==e-1):
            cost=abs(q)*o[i]*fee;cash+=q*o[i]-cost;turn+=cost;q=0.;tr.append(cash/entry_eq-1)
        # One-hour delayed input; entry at historical next open. No immediate re-entry on exit bar.
        if q==0 and i>expire and i+h<e-1 and t[i]%(4*H)==0 and np.isfinite(pred[i]):
            p=pred[i];direction=1 if p>0 else -1
            # Minimum predicted price return pays modeled round-trip fees plus a fixed buffer.
            if abs(p)>2*fee+extra and (side=='both' or (side=='long' and direction==1) or (side=='short' and direction==-1)) and (not gate or direction==reg[i]):
                entry_eq=cash;w=.25*direction;q=w*cash/o[i];cost=abs(q)*o[i]*fee;cash-=q*o[i]+cost;turn+=cost;expire=i+h;entries+=1
        high=cash+q*(hi[i] if q>=0 else lo[i]);low=cash+q*(lo[i] if q>=0 else hi[i]);peak=max(peak,pre,high);dd=max(dd,1-low/peak)
        eq=cash+q*o[i+1];ret.append(eq/pre-1);bench.append(o[i+1]/o[i]-1)
    y=np.prod(1+np.asarray(ret).reshape(-1,24),1)-1;x=np.prod(1+np.asarray(bench).reshape(-1,24),1)-1
    return y,x,{**stats(y,x),'entries':entries,'intrahour_dd_upper':dd,'fees':turn,'funding_paid':fund,'mean_closed_trade':float(np.mean(tr)) if tr else None,'win_rate':float(np.mean(np.asarray(tr)>0)) if tr else None}
def main():
    b=ir.load();rates,months=funding();a=np.asarray(b);t=a[:,0].astype('int64');assert np.all(np.diff(t)==H)
    X,reg,fr,np_=features(a,rates)
    # Full 2022–26 walk-forward, disjoint reporting periods, embargo before each fit.
    windows={'development':('2022-01-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}
    W={k:(np.searchsorted(t,stamp(l)),np.searchsorted(t,stamp(e))) for k,(l,e) in windows.items()}
    for s,e in W.values():
        ev=sorted(k for k in rates if t[s]<=k<t[e])
        assert ev and ev[0]-t[s]<=24*H and t[e]-ev[-1]<=24*H and max(np.diff(ev))<=24*H
    results={};vectors={};diagnostics={}
    for h in (4,12,24):
        for group in ('price','flow','hybrid'):
            p,sigma=predict(X,reg,a[:,1],t,h,group)
            diagnostics[f'{group}-{h}h']={k:{'max_abs_prediction':float(np.nanmax(abs(p[s:e]))),'fraction_over_1p6pct':float(np.mean(abs(p[s:e])>.016))} for k,(s,e) in W.items()}
            for side in ('long','short','both'):
                for gate in (False,True):
                    for extra in (0.,.004):
                        name=f'{group}-{h}h-{side}'+('-regime' if gate else '')+f'-buffer{extra:g}'
                        results[name]={};vectors[name]={}
                        for fee in (.004,.008):
                            cs=str(int(fee*10000))+'bp';results[name][cs]={}
                            for k,(s,e) in W.items():
                                y,x,m=replay(a,fr,reg,p,h,side,gate,fee,extra,s,e);results[name][cs][k]=m
                                if fee==.008:vectors[name][k]=y
            print('finished',group,h,flush=True)
    count=len(results)
    for v in results.values():
        for m in v['80bp'].values():
            z=m['hac30'];m['batch_bonferroni_p']=min(1.,count*.5*math.erfc(z/math.sqrt(2))) if z is not None else None
    shortlist=sorted([k for k in results if results[k]['80bp']['development']['entries']>=15 and results[k]['80bp']['development']['cagr']>0 and (results[k]['80bp']['development']['hac30'] or 0)>0],key=lambda k:results[k]['80bp']['development']['hac30'],reverse=True)[:8]
    ci={};rc={}
    for k,(s,e) in W.items():
        x=np.prod((a[s+1:e+1,1]/a[s:e,1]).reshape(-1,24),1)-1
        rc[k]=reality(np.array([v[k] for v in vectors.values()]),x)
        for name in shortlist:ci.setdefault(name,{})[k]=boot(vectors[name][k],x)
    passes=[k for k in shortlist if all(results[k]['80bp'][p]['entries']>=20 and results[k]['80bp'][p]['alpha']>0 and results[k]['80bp'][p]['cagr']>0 and results[k]['80bp'][p]['batch_bonferroni_p'] is not None and results[k]['80bp'][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    out={'note':'108 fixed configurations, monthly ridge refit on prior 2 years, 7-day embargo plus label horizon, 4-hour decision grid, 4/12/24h holds, separate long and short, 25% notional, historical next-open proxies, actual funding with open mark proxy, 40/80bp per side. Historical periods reused in project; no untouched holdout, actual execution slippage or global multiplicity claim. Family block test and 999 bootstrap draws. No automatic trading deployment.','count':count,'windows':windows,'diagnostics':diagnostics,'shortlist':shortlist,'within_batch_reality':rc,'bootstrap':ci,'passes':passes,'results':results}
    (ROOT/'intraday_magnitude_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in out.items() if k!='results'},indent=2,allow_nan=False))
if __name__=='__main__':main()
