"""Targeted friction audit of the 12h/90d conditional payoff lead.
Independent research, no frozen modifications. Preserve the original signals; vary position control only.
"""
import numpy as np,json,pathlib,math,inspect
from scipy.stats import norm
import intermediate_transition_v1 as it
import interrupted_replay as ir
import anticipatory_confirmation_v1 as ac
from intraday_funding_audit import funding
from positive_component_hybrid_v1 import build
from mechanism_discovery_v1 import stats,stamp
from allweather_components_v1 import ci_delta,features
ROOT=pathlib.Path(__file__).resolve().parent
def persist(w,t,mode,hold):
    # Review completed target at each 6h boundary. All targets known at review.
    # Equal-sign renewals can preserve original exposure rather than rebalance on vol fluctuations.
    z=np.zeros(len(w));live=0.;last_change=-100000;prev_sign=0;count=0
    for i in np.flatnonzero(t%(6*3600)==0):
        want=w[i];sg=np.sign(want)
        count=count+1 if sg==prev_sign else 1;prev_sign=sg
        old=live
        if mode=='sticky' and sg==np.sign(live):want=live
        if mode=='confirm' and sg!=np.sign(live) and count<2:want=live
        if i-last_change<hold:want=live
        if want!=live:live=want;last_change=i
        z[i:min(i+6,len(z))]=live
    return z
def main():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==3600) and t[0]%86400==0
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t]);w,v,_=build(b);core=w['trend-asym__calendar']*np.where(v>.04,.5,1.)
    code=inspect.getsource(ac.main);code=code[:code.index('    from cross_market_intraday_v1')]+ '    return cores,proposed,pc,ma,up,dn,hour\n'
    ns=dict(vars(ac));exec(code.replace('def main():','def setup():'),ns)
    C,P,pc,ma,up,dn,hour=ns['setup']();assert np.array_equal(C['vol'],core)
    noon=core.copy();margin=(abs(pc/ma-1)>.003)&(abs(up-1.5*dn)/np.maximum(up+dn,1e-10)>.10)
    for i in np.flatnonzero((hour==12)&margin&(P['vol']!=core)):noon[i:i+12]=P['vol'][i]
    W={k:tuple(np.searchsorted(t,[stamp(a),stamp(z)])) for k,(a,z) in {'dev':('2020-08-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01'),'november':('2026-11-01','2026-12-01')}.items()}
    _,reg,_=features(b,fr)
    R={};stored={};N=0
    for fee in (.004,.008,.012):
        cost=str(round(fee*10000))+'bp';T={'cash':np.zeros(len(t)),'noon':noon}
        # Fixed discovery lead; no search of other lengths. Fee-aware payoff estimator
        # trained exactly as v1. Preserve its signals and separately modify execution.
        p,diag,ids,confirmed,masks=it.plans(b,fr,noon,12,90,15,fee,'cash',.125)
        modes=[('original',0),('sticky',0),('confirm',0),('original',24),('original',48),('sticky',24),('sticky',48),('confirm',24),('confirm',48)]
        for source in ('scheduled','payoff'):
            for mode,hold in modes:
                z=p[source] if mode=='original' and hold==0 else persist(p[source],t,mode,hold)
                for ctx in ('cash','core'):
                    k=f'{ctx}|{source}|{mode}|{hold}';T[k]=z if ctx=='cash' else np.clip(noon+z,-.375,.625)
        names=list(T);N=len(names);targets=np.stack(list(T.values()));R[cost]={}
        for period,(s,e) in W.items():
            ev=sorted(k for k in rates if t[s]<=k<t[e]);assert ev and ev[0]-t[s]<=86400 and t[e]-ev[-1]<=86400 and max(np.diff(ev))<=86400
            o=b[:,1];x=np.prod((o[s+1:e+1]/o[s:e]).reshape(-1,24),1)-1
            Y,M=it.replay(b,fr,targets,s,e,fee);R[cost][period]={}
            if fee==.008:stored[period]=(Y,x)
            for j,k in enumerate(names):
                y=Y[j];base=Y[names.index('cash' if k.startswith('cash') else 'noon')]
                sched=Y[names.index(k.replace('|payoff|','|scheduled|'))] if '|payoff|' in k else base
                m={**it.metrics(y,x),**M[j],'incremental_vs_anchor':float(np.prod(1+y)-np.prod(1+base)),'incremental_vs_scheduled':float(np.prod(1+y)-np.prod(1+sched))}
                m['regimes']={str(g):{'days':int((reg[s:e:24]==g).sum()),'mean_daily_return':float(y[reg[s:e:24]==g].mean()) if np.any(reg[s:e:24]==g) else None,'incremental_vs_anchor':float((y-base)[reg[s:e:24]==g].mean()) if np.any(reg[s:e:24]==g) else None} for g in (-1,0,1)}
                R[cost][period][k]=m
            print(cost,period,flush=True)
    P=('dev','validation','recent');challengers=[k for k in names if '|' in k]
    pos=[k for k in challengers if all(R['80bp'][p][k]['incremental_vs_anchor']>0 for p in P)]
    timing=[k for k in challengers if '|payoff|' in k and all(R['80bp'][p][k]['incremental_vs_scheduled']>0 for p in P)]
    shortlist=sorted(challengers,key=lambda k:R['80bp']['dev'][k]['incremental_vs_anchor'],reverse=True)[:6]
    ci={};rc={};rng=np.random.default_rng(8123)
    for p in P:
        Y,x=stored[p];D=np.array([Y[names.index(k)]-Y[names.index('cash' if k.startswith('cash') else 'noon')] for k in challengers]);n=D.shape[1];center=D-D.mean(1)[:,None];actual=D.mean(1).max();hits=0
        for _ in range(999):
            idx=((rng.integers(n,size=(math.ceil(n/30),1))+np.arange(30))%n).ravel()[:n];hits+=center[:,idx].mean(1).max()>=actual
        rc[p]=(hits+1)/1000
        for k in set(shortlist+pos+timing):
            y=Y[names.index(k)];base=Y[names.index('cash' if k.startswith('cash') else 'noon')];z=stats(y-base,x);h=z['hac30']
            ci.setdefault(k,{})[p]={'ci':ci_delta(y,base),'alpha':z['alpha'],'hac30':h,'p_floor_1404':min(1.,1404*norm.sf(h)) if h is not None else None}
    out={'note':'38 policies incl two anchors. Fixed prior normal-cost 12h clock/90d trend/15d asymmetry with 12.5% tactical allocation. Scheduled and fee-aware learned payoff signals unchanged; target persistence controls sticky same-sign size, two 6h sign observations, 24/48h minimum time between changes. Full actual modeled fees and funding on net account. 40/80/120bp per side. Same historical samples reused for discovery, not independent. No actual fills, full multiplicity or prospective validation. No deployment.','count':N,'positive':pos,'timing_positive':timing,'shortlist':shortlist,'reality':rc,'paired':ci,'results':R}
    (ROOT/'intermediate_friction_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
