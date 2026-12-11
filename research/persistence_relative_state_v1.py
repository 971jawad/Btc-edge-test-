"""Independent persistence, nonlinear transitions and relative-value study.
Historical research only. No broker orders. Frozen strategies unchanged.
"""
import numpy as np, math,json,pathlib,datetime as dt
import interrupted_replay as ir
from intraday_funding_audit import funding
from cross_market_intraday_v1 import acquire
from mechanism_discovery_v1 import stats,boot,reality,stamp
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def lag(x,k):
    z=np.zeros_like(x);z[k:]=x[:-k];return z
def roll(x,k):
    z=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (z[i+1]-z[np.maximum(0,i+1-k)])/k
def inputs(b,rate):
    t=b[:,0].astype('int64');o,h,l,c,v,buy=b[:,1:].T
    log=np.log(c);r=np.r_[0.,np.diff(log)]
    vol=np.sqrt(np.maximum(roll(r*r,168),1e-10));f=2*buy-v
    rr=[(log-lag(log,k))/np.maximum(vol*np.sqrt(k),.001) for k in (1,4,12,24,72,168,720)]
    span=np.maximum(h-l,1e-8)
    price=np.column_stack(rr+[(c-o)/span,(c-l)/span,lag((c-o)/span,1),roll(span/c,24)/np.maximum(roll(span/c,720),1e-8)])
    micro=np.column_stack([roll(f,k)/np.maximum(roll(v,k),1) for k in (4,24,72)]+[np.log(np.maximum(roll(v,4),1)/np.maximum(roll(v,168),1)),roll(rate,72)*72])
    trend=(log-roll(log,2160))/np.maximum(vol*np.sqrt(2160),.01)
    reg=np.sign(trend);context=np.column_stack([trend,rr[5],rr[6],vol,np.sqrt(np.maximum(roll(r*r,24),1e-10))/vol,np.sin(2*np.pi*(t%86400)/86400),np.cos(2*np.pi*(t%86400)/86400)])
    # All inputs lagged to the previous completed hour.
    X=np.clip(np.vstack([np.zeros((1,price.shape[1]+micro.shape[1]+context.shape[1])),np.column_stack([price,micro,context])[:-1]]),-10,10)
    return X,price.shape[1]+micro.shape[1],lag(reg,1)
def forecasts(X,split,o,t):
    # Nonlinear conditional transitions in future 4h/24h return, trained on past matured labels.
    # Compare linear vs nonlinear on identical data and decision dates. Two engines use different features.
    out={}
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in t])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,len(t)]
    for horizon in (4,24):
        y=np.zeros(len(t));y[:-horizon]=o[horizon:]/o[:-horizon]-1
        for kind in ('linear','nonlinear'):
            for engine in ('bottom','top'):
                z=X[:,:split] if engine=='bottom' else X[:,split:]
                p=np.zeros(len(t))
                for l,e in zip(cuts,cuts[1:]):
                    if t[l]<stamp('2021-07-01'):continue
                    end=l-168-horizon;start=max(2160,end-8760*2);ids=np.arange(start,end,4)
                    if len(ids)<1000:continue
                    sc=StandardScaler().fit(z[ids]);train=sc.transform(z[ids]);test=sc.transform(z[l:e])
                    model=Ridge(alpha=len(ids)*.05) if kind=='linear' else HistGradientBoostingRegressor(max_iter=45,max_leaf_nodes=7,min_samples_leaf=100,l2_regularization=2.,learning_rate=.07,early_stopping=False,random_state=42)
                    model.fit(train,np.clip(y[ids],-.15,.15));p[l:e]=model.predict(test)
                out[(horizon,kind,engine)]=p
            out[(horizon,kind,'combined')]=(out[(horizon,kind,'bottom')]+out[(horizon,kind,'top')])/2
        print('forecast completed',horizon,flush=True)
    return out
def directional(b,rate,p,reg,s,e,cadence,policy,fee,side):
    t=b[:,0].astype('int64');o,h,l,c=b[:,1:5].T
    cash=1.;q=0.;last=0.;R=[];gross=[];turn=0.;fund=0.;peak=1.;dd=0.;changes=entries=0;active=0;reductions=0
    for i in range(s,e):
        pre=cash+q*o[i];funding=q*o[i]*rate[i];cash-=funding;fund+=funding
        equity=cash+q*o[i];w=q*o[i]/equity
        target=None
        if i==e-1:target=0.
        elif t[i]%(cadence*H)==0:
            pred=p[i];raw_pred=pred;d=np.sign(pred)
            if (side=='long' and d<0) or (side=='short' and d>0):pred=0.
            # Matched naive forecast exposure: same sign, threshold and nominal size in all policies.
            base=.25*np.sign(pred) if abs(pred)>.001 else 0.
            if policy=='roundtrip':
                # Deliberate full close then reopen control (not netted), every review.
                cash+=q*o[i]-abs(q)*o[i]*fee;turn+=abs(q)*o[i]/pre;q=0.;target=base
            elif policy=='netted':target=base if base!=last else None
            elif policy=='hysteresis':
                # Stay in direction through weak/zero forecasts; exit only on opposite evidence.
                target=base if base and base!=last else (0. if last*raw_pred<-.001*abs(last) else None)
            elif policy=='incremental':
                # Target tiers; no adjustment for less than 12.5pp drift; weak signal retains.
                if abs(pred)>.003:desired=.25*np.sign(pred)
                elif abs(pred)>.001:desired=.125*np.sign(pred)
                elif abs(pred)>.00025:desired=.0625*np.sign(pred)
                else:desired=0.
                if abs(desired-w)>=.0625-1e-10 or (desired==0 and q!=0) or desired*w<0:target=desired
            if policy!='roundtrip' and target==last and policy!='incremental':target=None
        if target is not None:
            eq=cash+q*o[i];qnew=target*eq/o[i];delta=qnew-q
            cost=abs(delta)*o[i]*fee;cash-=delta*o[i]+cost;turn+=abs(delta)*o[i]/pre
            if abs(delta)>1e-12:
                changes+=1;entries+=int(qnew!=0 and (q==0 or q*qnew<0));reductions+=int(abs(qnew)<abs(q))
            q=qnew;last=target
        hi=cash+q*(h[i] if q>=0 else l[i]);lo=cash+q*(l[i] if q>=0 else h[i]);peak=max(peak,pre,hi);dd=max(dd,1-lo/peak)
        mark=cash+q*o[i+1];R.append(mark/pre-1);gross.append(q*(o[i+1]-o[i])/pre);active+=q!=0
    y=np.prod(1+np.array(R).reshape(-1,24),1)-1
    return y,{'entries':entries,'changes':changes,'reductions':reductions,'turnover':turn,'funding_paid':fund,'intrahour_dd_upper':dd,'active_fraction':active/(e-s),'gross_pnl_sum':float(sum(gross))}
def pair_features(b,sp,present,rate):
    f=b[:,4];s=sp[:,3];basis=f/s-1
    # No feature use across missing spot hours. Use last 72h of settled rates; exclude current settlement.
    valid=lag(roll(present.astype(float),168),1)>=1-1e-12;valid[:169]=False
    return lag(basis,1),lag(roll(rate,72)*72,1),valid
def pair(b,sp,present,rate,bas,carry,good,s,e,mode,threshold,policy,fee):
    # Equal BTC units long spot / short perpetual, fully collateralized 25% per leg.
    # Intra-day or persistent carry. Missing days excluded retrospectively; pair legs never fabricated.
    t=b[:,0].astype('int64');f=b[:,1];p=sp[:,0];cash=1.;q=0.;R=[];turn=0.;fund=0.;basis_pnl=0.;entries=changes=0;peak=1.;bound=0.;active=0
    # Restrict analysis to known complete contiguous days, independently flatten on their final hourly open.
    dayok=present[:len(present)//24*24].reshape(-1,24).all(1)
    for i in range(s,e):
        if not dayok[i//24]:
            assert q==0
            R.append(0.);continue
        pre=cash+q*(p[i]-f[i]);credit=q*f[i]*rate[i];cash+=credit;fund+=credit
        # End before missing next day, or end of sample. Both marks at actual same-hour open.
        last=i==e-1 or i%24==23 and (i//24+1>=len(dayok) or not dayok[i//24+1])
        forced=last or (policy=='daily' and i%24==23)
        enter=good[i] and bas[i]>threshold and (mode=='basis' or carry[i]>0)
        exit_=not good[i] or bas[i]<0 or (mode=='carry' and carry[i]<0)
        qnew=q
        if forced:qnew=0.
        elif i%4==0:
            if q==0 and enter:qnew=.25*(cash+q*(p[i]-f[i]))/max(p[i],f[i])
            elif q and exit_:qnew=0.
        if qnew!=q:
            delta=qnew-q;cost=abs(delta)*(p[i]+f[i])*fee
            cash-=delta*(p[i]-f[i])+cost;turn+=abs(delta)*(p[i]+f[i])/pre;changes+=1;entries+=int(q==0 and qnew>0);q=qnew
        # Worst unaligned leg extrema bound, intentionally conservative.
        upper=cash+q*(sp[i,1]-b[i,3]);lower=cash+q*(sp[i,2]-b[i,2]);peak=max(peak,pre,upper);bound=max(bound,1-lower/peak)
        if q:
            assert present[i+1];mark=cash+q*(p[i+1]-f[i+1]);basis_pnl+=q*((p[i+1]-p[i])-(f[i+1]-f[i]));active+=1
        else:mark=cash
        R.append(mark/pre-1)
    return np.prod(1+np.array(R).reshape(-1,24),1)-1,{'entries':int(entries),'changes':changes,'turnover':turn,'funding_received':fund,'basis_pnl':basis_pnl,'intrahour_dd_upper':bound,'active_fraction':active/(e-s),'excluded_spot_days':int((~dayok[s//24:e//24]).sum())}
def main():
    b=np.array([r for r in ir.load() if r[0]<stamp('2026-12-01')]);t=b[:,0].astype('int64');assert np.all(np.diff(t)==H)
    rates,_=funding();rate=np.array([rates.get(int(x),0.) for x in t]);ev=sorted(k for k in rates if t[0]<=k<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    W={k:(int(np.searchsorted(t,stamp(l))),int(np.searchsorted(t,stamp(r)))) for k,(l,r) in {'dev':('2022-01-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-11-30')}.items()}
    X,split,reg=inputs(b,rate);pred=forecasts(X,split,b[:,1],t)
    spot=acquire();present=np.array([int(x) in spot for x in t]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in t]);bas,carry,good=pair_features(b,sp,present,rate)
    results={};vectors={}
    for (cadence,kind,engine),p in pred.items():
        for policy in ('roundtrip','netted','hysteresis','incremental'):
            for side in ('long','short','both'):
                k=f'dir-{cadence}h-{kind}-{engine}-{policy}-{side}';results[k]={};vectors[k]={}
                for fee in (0.,.004,.008):
                    cost=str(round(fee*10000))+'bp';results[k][cost]={}
                    for name,(s,e) in W.items():
                        y,m=directional(b,rate,p,reg,s,e,cadence,policy,fee,side);x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
                        results[k][cost][name]={**stats(y,x),**m}
                        if fee==.008:vectors[k][name]=y
        print('replayed',cadence,kind,engine,flush=True)
    for mode in ('basis','carry'):
        for threshold in (.001,.003,.008):
            for policy in ('daily','persistent'):
                k=f'pair-{mode}-{threshold:g}-{policy}';results[k]={};vectors[k]={}
                for fee in (0.,.004,.008):
                    cost=str(round(fee*10000))+'bp';results[k][cost]={}
                    for name,(s,e) in W.items():
                        y,m=pair(b,sp,present,rate,bas,carry,good,s,e,mode,threshold,policy,fee);x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
                        results[k][cost][name]={**stats(y,x),**m}
                        if fee==.008:vectors[k][name]=y
    N=len(results)
    for v in results.values():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k in results if results[k]['80bp']['dev']['entries']>=10 and results[k]['80bp']['dev']['cagr']>0 and (results[k]['80bp']['dev']['hac30'] or 0)>0],key=lambda k:results[k]['80bp']['dev']['hac30'],reverse=True)[:12]
    ci={};rc={}
    for p,(s,e) in W.items():
        x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
        rc[p]=reality(np.array([v[p] for v in vectors.values()]),x)
        for k in shortlist:ci.setdefault(k,{})[p]=boot(vectors[k][p],x)
    passes=[k for k in shortlist if all(results[k]['80bp'][p]['entries']>=20 and results[k]['80bp'][p]['cagr']>0 and results[k]['80bp'][p]['alpha']>0 and results[k]['80bp'][p]['batch_p'] is not None and results[k]['80bp'][p]['batch_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    effects={}
    for label,a,z in [('netting','roundtrip','netted'),('persistence','netted','hysteresis'),('incremental','netted','incremental'),('nonlinearity','linear','nonlinear'),('pair_persistence','daily','persistent')]:
        pairs=[(k,k.replace('-'+a+'-','-'+z+'-',1) if '-'+a+'-' in k else k[:-len(a)]+z) for k in results if '-'+a+'-' in k or k.endswith('-'+a)]
        pairs=[(k,v) for k,v in pairs if v in results]
        effects[label]={p:{'pairs':len(pairs),'alpha_delta':float(np.mean([results[v]['80bp'][p]['alpha']-results[k]['80bp'][p]['alpha'] for k,v in pairs])),'turnover_delta':float(np.mean([results[v]['80bp'][p]['turnover']-results[k]['80bp'][p]['turnover'] for k,v in pairs])),'active_fraction_delta':float(np.mean([results[v]['80bp'][p]['active_fraction']-results[k]['80bp'][p]['active_fraction'] for k,v in pairs])),'gross_alpha_delta':float(np.mean([results[v]['0bp'][p]['alpha']-results[k]['0bp'][p]['alpha'] for k,v in pairs]))} for p in W}
    out={'note':'156 configs. 4/24h linear and nonlinear forecast, separate top/bottom/equal combination; monthly trailing 2y refit, 7d+horizon embargo. Roundtrip control vs netted, hysteresis and incremental exposure; can carry overnight. Fixed entry threshold 10bp, not proof of edge; incremental max 25%, same nominal cap as other policies, tiers 6.25/12.5/25%, 6.25pp adjustment band; realized drift and active exposure differ. Pair uses long spot and equal BTC-unit short perp; 25% max entry leg notional each, charges both legs, realized funding at traded open proxy. Historical missing spot days excluded with pre-gap flatten, uses availability known retrospectively; report missing days. 0/40/80bp per side per instrument. Hourly OHLC not actual simultaneous fills, no liquidation/margin model, not untouched OOS, within-batch multiplicity only. No deployment.','count':N,'hours':len(t),'missing_spot_hours':int((~present).sum()),'effects':effects,'passes':passes,'shortlist':shortlist,'bootstrap':ci,'reality':rc,'results':results}
    (ROOT/'persistence_relative_state_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k!='results'}
    summary['leaders']={family:[{'name':k,'metrics':results[k]['80bp']} for k in sorted([k for k in results if k.startswith(family) and results[k]['80bp']['recent']['entries']>=10],key=lambda k:results[k]['80bp']['recent']['alpha'],reverse=True)[:5]] for family in ('dir-','pair-')}
    summary['positive_all']=[k for k,v in results.items() if all(v['80bp'][p]['entries']>=10 and v['80bp'][p]['cagr']>0 and v['80bp'][p]['alpha']>0 for p in W)]
    summary['pair_controls']={k:{p:{cost:{z:v[cost][p][z] for z in ('cagr','alpha','entries','turnover','funding_received','basis_pnl','max_dd')} for cost in ('0bp','40bp','80bp')} for p in W} for k,v in results.items() if k.startswith('pair-')}
    (ROOT/'persistence_relative_state_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k!='pair_controls'},indent=2,allow_nan=False))
if __name__=='__main__':main()
