"""All-weather component factorial research. Independent of frozen strategies.
Core and tactical quantities netted, actual settled funding, hourly execution proxies.
"""
import numpy as np, math, json, pathlib, datetime as dt
import interrupted_replay as ir
from intraday_funding_audit import funding
from positive_component_hybrid_v1 import build
from november_intraday_overlay_v1 import roll,lag
from cross_market_intraday_v1 import acquire
from cross_asset_transition_v1 import carry
from mechanism_discovery_v1 import stats,boot,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def features(b,fr):
    t=b[:,0].astype(int);o,h,l,c,v,buy=b[:,1:].T
    log=np.log(c);r=np.r_[0.,np.diff(log)]
    vol=np.sqrt(np.maximum(roll(r*r,168),1e-10));r4=log-lag(log,4);r24=log-lag(log,24)
    span=np.maximum(h-l,1e-8);loc=(c-l)/span;flow=roll(2*buy-v,4)/np.maximum(roll(v,4),1)
    hi=np.zeros(len(c));lo=hi.copy()
    hi[24:]=np.lib.stride_tricks.sliding_window_view(h,24)[:-1].max(1)
    lo[24:]=np.lib.stride_tricks.sliding_window_view(l,24)[:-1].min(1)
    def dual(a,b):return np.where(a&~b,1,np.where(b&~a,-1,0))
    signals={
      'sweep':dual((l<lo)&(c>lo)&(loc>.65),(h>hi)&(c<hi)&(loc<.35)),
      'compression':dual((lag(roll(span/c,6),1)<.65*lag(roll(span/c,168),1))&(c>hi)&(flow>.05),(lag(roll(span/c,6),1)<.65*lag(roll(span/c,168),1))&(c<lo)&(flow<-.05)),
      'absorption':dual(((np.minimum(o,c)-l)/span>.35)&(loc>.65)&(flow<-.05)&(v>1.4*roll(v,72)),((h-np.maximum(o,c))/span>.35)&(loc<.35)&(flow>.05)&(v>1.4*roll(v,72))),
      'shock-reversal':dual((r4<-.04)&(r>0)&(loc>.65),(r4>.04)&(r<0)&(loc<.35)),
      'pullback':dual((r24<-.02)&(r4>0)&(flow>.05),(r24>.02)&(r4<0)&(flow<-.05)),
      'displacement':dual((r4>2*vol*2)&(flow>.05)&(loc>.65),(r4< -2*vol*2)&(flow<-.05)&(loc<.35))}
    # Latest completed event within last 4 hours, not the current hour.
    for k,z in signals.items():
        a=np.zeros_like(z)
        for d in (4,3,2,1):
            x=lag(z,d);a=np.where(x!=0,x,a)
        signals[k]=a
    D=c[23::24];m=roll(D,90);ret=D/np.maximum(lag(D,30),1)-1
    state=np.where((D>m)&(ret>.03),1,np.where((D<m)&(ret<-.03),-1,0))
    reg=np.repeat(np.r_[0,state[:-1]],24)
    vv=np.sqrt(np.maximum(roll(r*r,24),1e-10))/vol
    return signals,reg,lag(vv,1)
def replay(b,fr,cores,events,reg,vr,s,e,fee,specs):
    # Vectorized independent accounts. No rebalance except explicit core or tactical change.
    n=len(specs);o,h,l=b[:,1:4].T
    cash=np.ones(n);q=np.zeros(n);core=np.zeros(n);tact=np.zeros(n);last=np.full(n,99.);expire=np.zeros(n,int)
    peak=np.ones(n);dd=np.zeros(n);fees=np.zeros(n);fund=np.zeros(n);gross=np.zeros(n);turn=np.zeros(n);changes=np.zeros(n,int);overlay=np.zeros(n,int);active=np.zeros(n);exposure=np.zeros(n)
    cs=np.array([x[0] for x in specs]);names=np.array([x[1] for x in specs]);gates=np.array([x[2] for x in specs]);sizes=np.array([x[3] for x in specs]);holds=np.array([x[4] for x in specs]);modes=np.array([x[5] for x in specs])
    C=np.stack([cores[k] for k in cs]);S=np.stack([events[k] for k in names])
    Y=np.zeros((n,(e-s)//24));daypre=np.ones(n)
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
        if i%24==0:daypre=pre.copy()
        desired=C[:,i]
        if i==s or i%24==0:
            changed=desired!=last
            core=np.where(changed,desired*eq/o[i],core);last=desired.copy()
            tact=np.where(changed,0.,tact);expire=np.where(changed,0,expire)
        if i%4==0:
            sig=S[:,i]
            allowed=(gates=='any')|((gates=='trend')&(sig==reg[i]))|((gates=='range')&(reg[i]==0))
            # Trim only existing exposure, or add/offset tactical exposure including flat periods.
            allowed &= ((modes=='full')|((modes=='trim')&(desired*sig<0)))
            allowed &= (sig!=0)
            # Expiry restores baseline, renewal same direction preserves original units.
            expired=i>=expire
            new=np.where(allowed,sig*sizes*eq/o[i],0.)
            new=np.where(modes=='trim',np.sign(new)*np.minimum(abs(new),abs(core)),new)
            start=expired & (new!=0)
            renew=start & (np.sign(tact)==np.sign(new)) & (tact!=0)
            target=np.where(expired,np.where(renew,tact,new),tact)
            # No re-entry before holding interval expiry, no extra trade to rebalance a renewed signal.
            overlay+=np.abs(target-tact)>1e-13
            tact=target;expire=np.where(start,i+holds,expire)
        # Clamp incremental exposure at entry to 50% long / 37.5% short of sleeve equity;
        # drift retained unless a component changes.
        target=core+tact
        ch=np.abs(target-q)>1e-13
        bounded=np.minimum(np.maximum(target,np.minimum(core,-.375*eq/o[i])),np.maximum(core,.5*eq/o[i]))
        # Do not clip the original unmodified core on drift; only clip if adding risk.
        riskadd=ch&(abs(target)>abs(core))&(tact!=0)
        target=np.where(riskadd,bounded,target)
        tact=np.where(riskadd,target-core,tact)
        delta=target-q;cost=abs(delta)*o[i]*fee;cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre;changes+=abs(delta)>1e-13;q=target
        upper=cash+q*np.where(q>=0,h[i],l[i]);lower=cash+q*np.where(q>=0,l[i],h[i]);peak=np.maximum(peak,np.maximum(pre,upper));dd=np.maximum(dd,1-lower/peak)
        gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1];active+=q!=0;exposure+=abs(q*o[i]/pre)
        if i==e-1:
            cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost
            dd=np.maximum(dd,1-mark/peak)
        if i%24==23:Y[:,(i-s)//24]=mark/daypre-1
    total=np.prod(1+Y,axis=1)-1
    assert np.max(abs(total-(gross-fund-fees)))<1e-7
    M=[{'total_return':float(total[j]),'intrahour_dd_upper':float(dd[j]),'fees':float(fees[j]),'funding_paid':float(fund[j]),'gross_price_pnl':float(gross[j]),'turnover':float(turn[j]),'changes':int(changes[j]),'overlay_changes':int(overlay[j]),'mean_abs_exposure':float(exposure[j]/(e-s)),'positive_weeks':float(np.mean([np.prod(1+Y[j,k:k+7])>1 for k in range(0,Y.shape[1],7)]))} for j in range(n)]
    return Y,M
def ci_delta(y,base,B=999):
    d=y-base;n=len(d);rng=np.random.default_rng(913);out={}
    for L in (7,30):
        ids=(rng.integers(n,size=(B,math.ceil(n/L),1))+np.arange(L))%n
        z=d[ids.reshape(B,-1)[:,:n]].mean(1)*365
        out[str(L)]=list(map(float,np.quantile(z,[.025,.975])))
    return out
def regime_stats(y,x,r,baseline):
    out={}
    for g,label in ((1,'bull'),(-1,'bear'),(0,'sideways')):
        mask=r==g
        out[label]={'days':int(mask.sum()),'mean_daily_return':float(y[mask].mean()) if mask.any() else None,'mean_daily_increment':float((y[mask]-baseline[mask]).mean()) if mask.any() else None,'positive_days':float(np.mean(y[mask]>0)) if mask.any() else None}
    return out
def main():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==H) and t[0]%86400==0
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t])
    stop=stamp('2026-12-01');ev=sorted(k for k in rates if t[0]<=k<stop);assert ev and ev[0]-t[0]<=86400 and stop-ev[-1]<=86400 and max(np.diff(ev))<=86400
    w,v,_=build(b);C={'base':w['trend-asym__calendar'],'vol':w['trend-asym__calendar']*np.where(v>.04,.5,1.),'trend-short':w['trend-asym__calendar-trend'],'cash':np.zeros(len(t))}
    S,reg,vr=features(b,fr);S['none']=np.zeros(len(t),int)
    specs=[(c,'none','any',0.,8,'full') for c in C]
    # Exhaustive within this finite library; full independent direction or trim-only, two sizes/holds.
    specs += [(c,z,g,a,h,m) for c in C for z in S if z!='none' for g in ('any','trend','range') for a in (.0625,.125) for h in (8,24) for m in ('full','trim') if not(c=='cash' and m=='trim')]
    names=['|'.join(map(str,x)) for x in specs];N=len(names);baseidx={c:i for i,c in enumerate(C)}
    W={k:(int(np.searchsorted(t,stamp(l))),int(np.searchsorted(t,stamp(r)))) for k,(l,r) in {'dev':('2020-08-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01'),'november':('2026-11-01','2026-12-01')}.items()}
    R={k:{} for k in names};Y={};X={};baseY={}
    for p,(s,e) in W.items():
        X[p]=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
        for fee in (.004,.008):
            z=str(round(fee*10000))+'bp';y,ms=replay(b,fr,C,S,reg,vr,s,e,fee,specs);Y[p,z]=y
            for j,k in enumerate(names):
                base=y[baseidx[specs[j][0]]];d=y[j]-base
                R[k].setdefault(z,{})[p]={**stats(y[j],X[p]),**ms[j],'incremental_total_return':float(np.prod(1+y[j])-np.prod(1+base)),'incremental_annual_mean':float(d.mean()*365),'regimes':regime_stats(y[j],X[p],reg[s:e:24],base)}
            print(p,z,N,flush=True)
    # Fixed development ranking; do not select November winners for confirmation.
    shortlist=[]
    for c in C:
        ii=[j for j,k in enumerate(names) if specs[j][0]==c and specs[j][1]!='none' and R[k]['80bp']['dev']['overlay_changes']>=20]
        ii=sorted(ii,key=lambda j:R[names[j]]['80bp']['dev']['incremental_annual_mean'],reverse=True)[:3];shortlist+=ii
    ci={};rc={}
    for p in ('dev','validation','recent'):
        y=Y[p,'80bp'];D=y-np.stack([y[baseidx[x[0]]] for x in specs]);n=D.shape[1];rng=np.random.default_rng(735)
        actual=float(D.mean(1).max());center=D-D.mean(1)[:,None];hits=0
        for k in range(499):
            ids=((rng.integers(n,size=(math.ceil(n/30),1))+np.arange(30))%n).ravel()[:n]
            hits+=float(center[:,ids].mean(1).max())>=actual
        rc[p]=(hits+1)/500
        for j in shortlist:ci.setdefault(names[j],{})[p]=ci_delta(y[j],y[baseidx[specs[j][0]]])
    stable=[j for j,k in enumerate(names) if specs[j][1]!='none' and all(R[k]['80bp'][p]['incremental_total_return']>0 and R[k]['80bp'][p]['cagr']>0 and R[k]['80bp'][p]['overlay_changes']>=20 for p in ('dev','validation','recent'))]
    passed=[names[j] for j in shortlist if j in stable and all(ci[names[j]][p]['30'][0]>0 and rc[p]<.05 for p in ('validation','recent'))]
    # Include carry on each shortlisted strategy and its exact baseline: equal initial sleeve capital.
    bb=b[:np.searchsorted(t,stop)];spot=acquire();present=np.array([int(x) in spot for x in bb[:,0]]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in bb[:,0]])
    # Carry helper flattens at last hourly open, needs a terminal mark for any still-held position; end-1 forced.
    hybrid={}
    for p,(s,e) in W.items():
        for fee in (.004,.008):
            z=str(round(fee*10000))+'bp';cy,cm=carry(bb,sp,present,fr[:len(bb)],s,e,fee,'always')
            for j in list(dict.fromkeys(list(baseidx.values())+shortlist)):
                k=names[j];dy=Y[p,z][j];base=Y[p,z][baseidx[specs[j][0]]]
                def combine(a,c):
                    A=np.r_[1.,np.cumprod(1+a)];B=np.r_[1.,np.cumprod(1+c)];v=(A+B)/2;return v[1:]/v[:-1]-1
                yy=combine(dy,cy);control=combine(base,cy)
                hybrid.setdefault(k,{}).setdefault(z,{})[p]={**stats(yy,X[p]),'total_return':float(np.prod(1+yy)-1),'incremental_vs_core_carry':float(np.prod(1+yy)-np.prod(1+control)),'carry_total_return':float(np.prod(1+cy)-1),'positive_weeks':float(np.mean([np.prod(1+yy[i:i+7])>1 for i in range(0,len(yy),7)]))}
    # Descriptive matched component comparisons, distinguish gross/fee attribution.
    effects={}
    for field,idx,a,z in [('trend_gate',2,'any','trend'),('range_gate',2,'any','range'),('longer_hold',4,8,24),('size',3,.0625,.125),('trim_only',5,'full','trim')]:
        pairs=[]
        lookup={x:j for j,x in enumerate(specs)}
        for j,x in enumerate(specs):
            if x[1]=='none' or x[idx]!=a:continue
            u=list(x);u[idx]=z;k=lookup.get(tuple(u))
            if k is not None:pairs.append((j,k))
        effects[field]={p:{'pairs':len(pairs),**{m:float(np.mean([R[names[k]]['80bp'][p][m]-R[names[j]]['80bp'][p][m] for j,k in pairs])) for m in ('incremental_annual_mean','gross_price_pnl','fees','turnover','mean_abs_exposure')}} for p in W}
    out={'note':'Finite exhaustive factorial: four structural contexts including cash, six bottom-up event families, three top-down regime gates, two tactical sizes, two persistence horizons, full or trim-only netting. Hourly signals and fills, 4h review, actual settled funding (traded open mark proxy), 40/80bp per side. Existing core and tactical quantities netted, no actual queue fills. Overlay changes count tactical state transitions, not necessarily distinct executed fills; total changes counts net quantity changes. 499 joint centered circular block incremental reality-check resamples, 999 paired block intervals for development shortlist. All historical windows reused; November nested in recent. Carry independently uses archived spot and funding, retrospective gap exclusions and last-hour-open flatten, while directional terminal exit is next boundary open. No complete global correction, prospective holdout, DSR/PBO or Kelly. No deployment.','count':N,'windows':W,'shortlist':[names[j] for j in shortlist],'stable':[names[j] for j in stable],'passes':passed,'incremental_reality_30d':rc,'incremental_ci':ci,'effects':effects,'hybrid':hybrid,'results':R}
    (ROOT/'allweather_components_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k not in ('results','hybrid')}
    summary['baseline']={names[j]:R[names[j]] for j in baseidx.values()}
    summary['shortlist_metrics']={names[j]:R[names[j]] for j in shortlist}
    summary['november_leaders']=[{'name':names[j],'metrics':R[names[j]]['80bp']} for j in sorted(range(N),key=lambda j:R[names[j]]['80bp']['november']['incremental_total_return'],reverse=True)[:5]]
    summary['hybrid']={k:v['80bp'] for k,v in hybrid.items()}
    (ROOT/'allweather_components_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('shortlist_metrics','hybrid','baseline','effects','incremental_ci','november_leaders')},indent=2))
if __name__=='__main__':main()
