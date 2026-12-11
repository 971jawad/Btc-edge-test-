"""Intermediate-horizon state transitions: research only, no frozen edits or orders.
Fixed hypotheses with causal labels, matched scheduled/early/learned controls.
"""
import numpy as np, json, math, pathlib
from scipy.stats import norm
import interrupted_replay as ir
from intraday_funding_audit import funding
from positive_component_hybrid_v1 import build
from mechanism_discovery_v1 import stats,stamp
from allweather_components_v1 import features,ci_delta
ROOT=pathlib.Path(__file__).resolve().parent
def roll(x,k):
    z=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (z[i+1]-z[np.maximum(0,i+1-k)])/k
def clock_state(b,clock,trend_days,asym_days):
    # UTC clocks, completed bars only. At midpoint substitute prior completed hourly close
    # for the still-open clock bar; compute the same state as at the scheduled close.
    t=b[:,0].astype(int);c=b[:,4];n=len(c)
    boundary=np.flatnonzero(t%(clock*3600)==0);boundary=boundary[boundary>0]
    pc=np.r_[c[0],c[:-1]];D=pc[boundary];r=np.r_[0.,np.diff(np.log(D))]
    L=trend_days*24//clock;A=asym_days*24//clock
    ma=roll(D,L);u=roll(np.maximum(r,0.)**2,A);d=roll(np.minimum(r,0.)**2,A)
    def state(price,m,up,dn):
        return np.where((price>m)&(up>1.5*dn),1.,np.where((price<m)&(dn>1.5*up),-1.,0.))
    target=state(D,ma,u,d)*np.where(np.sqrt((u+d)*24/clock)>.04,.5,1.)
    target[:L+1]=0
    j=np.searchsorted(boundary,np.arange(n),side='right')-1
    scheduled=np.where(j>=0,target[np.maximum(j,0)],0.)
    early=np.flatnonzero(t%(clock*3600)==clock//2*3600)
    jj=j[early];early=early[(jj>=L+1)&(early+clock//2<n)];jj=j[early]
    rp=np.log(pc[early]/D[jj])
    U=((roll(np.maximum(r,0.)**2,A-1)[jj]*(A-1) if A>1 else 0.)+np.maximum(rp,0.)**2)/A
    V=((roll(np.minimum(r,0.)**2,A-1)[jj]*(A-1) if A>1 else 0.)+np.minimum(rp,0.)**2)/A
    M=(roll(D,L-1)[jj]*(L-1)+pc[early])/L
    proposed=state(pc[early],M,U,V)*np.where(np.sqrt((U+V)*24/clock)>.04,.5,1.)
    margin=(abs(pc[early]/M-1)>.003)&(abs(U-V*1.5)/np.maximum(U+V,1e-12)>.10)
    # Symmetric margin on bearish asymmetry, not long-only distance.
    margin=(abs(pc[early]/M-1)>.003)&(abs(np.maximum(U,V)-1.5*np.minimum(U,V))/np.maximum(U+V,1e-12)>.10)
    return scheduled,early,proposed,margin
def plans(b,fr,core,clock,days,asym,fee,context,scale):
    o=b[:,1];t=b[:,0].astype(int);n=len(t)
    state,ids,proposal,margin=clock_state(b,clock,days,asym)
    # Independent tactical sleeve or addition to the original daily core.
    # One signed target, capped before net execution. Original core unchanged.
    def cap(x):return np.clip(x,-.375,.625)
    base=cap(core+scale*state) if context=='core' else scale*state
    # Original core can change between midpoint and next clock boundary.
    # For the payoff labels compute incremental tactical path until boundary,
    # including changed core exposures; approximate unit-notional costs for learning only.
    candidate=proposal!=state[ids]
    ids=ids[candidate];proposal=proposal[candidate];margin=margin[candidate]
    old=state[ids];end=ids+clock//2;delta=scale*(proposal-old)
    # Estimate payoff of advance, with no assumed successful next target.
    # Funding after entry through scheduled settlement; actual replay exact.
    f=np.r_[0.,np.cumsum(fr*o)]
    move=(o[end]-o[ids]-(f[end+1]-f[ids+1]))/o[ids]
    future=state[end]
    extra=scale*(abs(proposal-old)+abs(future-proposal)-abs(future-old))
    pay=delta*move-fee*extra
    confirmed=proposal==future
    # Classify addition, reduction, or reversal from the original intermediate target.
    kind=np.where(old*proposal<0,2,np.where(abs(proposal)>abs(old),1,0))
    direction=np.sign(delta)
    pred=np.zeros(len(ids));support=np.zeros(len(ids),int);prob=np.zeros(len(ids))
    for k,i in enumerate(ids):
        matured=(end<i-168)&(ids>=i-730*24)
        group=matured&(kind==kind[k])&(direction==direction[k])
        # Hierarchical pooling: only pool across direction, not change type.
        if group.sum()<20:group=matured&(kind==kind[k])
        if group.sum()<20:continue
        # Shrink conditional net payoff to zero and probability to 50%.
        m=group.sum();support[k]=m;pred[k]=pay[group].sum()/(m+20);prob[k]=(confirmed[group].sum()+10)/(m+20)
    accepted=(support>=20)&(pred>.0005*abs(delta))&(prob>=.60)
    res={'scheduled':base}
    for label,mask in [('margin',margin),('payoff',accepted),('joint',margin&accepted)]:
        z=state.copy()
        for i,p,yes in zip(ids,proposal,mask):
            if yes:z[i:i+clock//2]=p
        res[label]=cap(core+scale*z) if context=='core' else scale*z
    # Unconditional early timing control: no confirmation, shows cost of false changes.
    z=state.copy()
    for i,p in zip(ids,proposal):z[i:i+clock//2]=p
    res['raw']=cap(core+scale*z) if context=='core' else scale*z
    diag={m:{'events':int(mask.sum()),'confirmed':int((mask&confirmed).sum()),'estimated_payoff':float(pred[mask].mean()) if mask.any() else None} for m,mask in [('raw',np.ones(len(ids),bool)),('margin',margin),('payoff',accepted),('joint',accepted&margin)]}
    return res,diag,ids,confirmed,{'raw':np.ones(len(ids),bool),'margin':margin,'payoff':accepted,'joint':accepted&margin}
def replay(b,fr,targets,s,e,fee):
    o,h,l=b[:,1:4].T;N=targets.shape[0];cash=np.ones(N);q=np.zeros(N);last=np.full(N,99.);peak=np.ones(N);dd=np.zeros(N);fees=np.zeros(N);fund=np.zeros(N);gross=np.zeros(N);turn=np.zeros(N);changes=np.zeros(N,int);exposure=np.zeros(N);Y=np.zeros((N,(e-s)//24))
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
        if i%24==0:daypre=pre.copy()
        w=targets[:,i];ch=w!=last;q1=np.where(ch,w*eq/o[i],q);delta=q1-q;cost=abs(delta)*o[i]*fee
        cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre;changes+=abs(delta)>1e-12;q=q1;last=w.copy()
        upper=cash+q*np.where(q>=0,h[i],l[i]);lower=cash+q*np.where(q>=0,l[i],h[i]);peak=np.maximum(peak,np.maximum(pre,upper));dd=np.maximum(dd,1-lower/peak)
        gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1];exposure+=abs(q*o[i]/pre)
        if i==e-1:
            cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost;dd=np.maximum(dd,1-mark/peak)
        if i%24==23:Y[:,(i-s)//24]=mark/daypre-1
    total=np.prod(1+Y,axis=1)-1;assert np.max(abs(total-(gross-fund-fees)))<1e-7
    return Y,[{'total_return':float(total[j]),'fees':float(fees[j]),'funding_paid':float(fund[j]),'gross_price_pnl':float(gross[j]),'turnover':float(turn[j]),'changes':int(changes[j]),'intrahour_dd_upper':float(dd[j]),'mean_abs_exposure':float(exposure[j]/(e-s))} for j in range(N)]
def metrics(y,x):
    return {**stats(y,x),'total_return':float(np.prod(1+y)-1),'positive_weeks':float(np.mean([np.prod(1+y[i:i+7])>1 for i in range(0,len(y),7)]))}
def main():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==3600) and t[0]%86400==0
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t])
    W={k:tuple(np.searchsorted(t,[stamp(a),stamp(z)])) for k,(a,z) in {'dev':('2020-08-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01'),'november':('2026-11-01','2026-12-01')}.items()}
    w,v,_=build(b);core=w['trend-asym__calendar']*np.where(v>.04,.5,1.)
    # Reconstruct exact prior noon control from original script, not new parameters.
    import inspect,anticipatory_confirmation_v1 as ac
    code=inspect.getsource(ac.main);code=code[:code.index('    from cross_market_intraday_v1')]+ '    return cores,proposed,pc,ma,up,dn,hour\n'
    ns=dict(vars(ac));exec(code.replace('def main():','def setup():'),ns)
    C,P,pc,ma,up,dn,hour=ns['setup']();assert np.array_equal(C['vol'],core)
    noon=core.copy();margin=(abs(pc/ma-1)>.003)&(abs(up-1.5*dn)/np.maximum(up+dn,1e-10)>.10)
    for i in np.flatnonzero((hour==12)&margin&(P['vol']!=core)):
        noon[i:i+12]=P['vol'][i]
    _,reg,_=features(b,fr)
    R={};D={};store={};names=None
    for fee in (.004,.008):
        cost=str(round(fee*10000))+'bp';T={'cash':np.zeros(len(t)),'core':core,'noon':noon};E={}
        for clock in (12,24,48,120):
            for days,asym in ((30,5),(90,15)):
                for context in ('cash','core'):
                    pre=f'{clock}h-{days}d-{context}'
                    p,diag,ids,confirmed,masks=plans(b,fr,noon,clock,days,asym,fee,context,.125)
                    for k,v0 in p.items():T[pre+'-'+k]=v0
                    E[pre]=(ids,confirmed,masks)
        names=list(T);targets=np.stack(list(T.values()));D[cost]={}
        for period,(s,e) in W.items():
            ev=sorted(k for k in rates if t[s]<=k<t[e]);assert ev and ev[0]-t[s]<=86400 and t[e]-ev[-1]<=86400 and max(np.diff(ev))<=86400
            o=b[:,1];x=np.prod((o[s+1:e+1]/o[s:e]).reshape(-1,24),1)-1
            Y,M=replay(b,fr,targets,s,e,fee);D[cost][period]={}
            if fee==.008:store[period]=(Y,x)
            for j,k in enumerate(names):
                context='cash' if '-cash-' in k or k=='cash' else 'core'
                root='cash' if context=='cash' else 'noon' if k not in ('core','noon') else 'core'
                b0=Y[names.index(root)];sched=Y[names.index(k.rsplit('-',1)[0]+'-scheduled')] if k.rsplit('-',1)[-1] in ('raw','margin','payoff','joint') else b0
                m={**metrics(Y[j],x),**M[j],'incremental_vs_anchor':float(np.prod(1+Y[j])-np.prod(1+b0)),'incremental_vs_scheduled':float(np.prod(1+Y[j])-np.prod(1+sched))}
                m['regimes']={str(g):{'days':int((reg[s:e:24]==g).sum()),'mean_daily_return':float(Y[j][reg[s:e:24]==g].mean()) if np.any(reg[s:e:24]==g) else None,'incremental_vs_anchor':float((Y[j]-b0)[reg[s:e:24]==g].mean()) if np.any(reg[s:e:24]==g) else None} for g in (-1,0,1)}
                if k.rsplit('-',1)[-1] in ('raw','margin','payoff','joint'):
                    pre,mode=k.rsplit('-',1);ids,confirmed,masks=E[pre];a=(ids>=s)&(ids<e)&masks[mode];m.update({'early_events':int(a.sum()),'confirmed':int((a&confirmed).sum())})
                D[cost][period][k]=m
            print(cost,period,flush=True)
    periods=('dev','validation','recent')
    # Fixed matched anchor, separately assess acceleration versus scheduled state.
    def anchor(k):return 'cash' if '-cash-' in k else 'noon'
    challengers=[k for k in names if '-' in k]
    paired={};rng=np.random.default_rng(991);rc={}
    for p in periods:
        Y,x=store[p];d=np.array([Y[names.index(k)]-Y[names.index(anchor(k))] for k in challengers]);n=d.shape[1];center=d-d.mean(1)[:,None];actual=d.mean(1).max();hits=0
        for _ in range(999):
            ids=((rng.integers(n,size=(math.ceil(n/30),1))+np.arange(30))%n).ravel()[:n];hits+=center[:,ids].mean(1).max()>=actual
        rc[p]=(hits+1)/1000
    positive=[k for k in challengers if all(D['80bp'][p][k]['incremental_vs_anchor']>0 and D['80bp'][p][k]['changes']>=20 for p in periods)]
    timing_positive=[k for k in challengers if k.rsplit('-',1)[-1]!='scheduled' and all(D['80bp'][p][k]['incremental_vs_scheduled']>0 and D['80bp'][p][k].get('early_events',0)>=10 for p in periods)]
    shortlist=sorted(challengers,key=lambda k:D['80bp']['dev'][k]['incremental_vs_anchor'],reverse=True)[:8]
    for k in sorted(set(positive+timing_positive+shortlist)):
        paired[k]={}
        for p in periods:
            Y,x=store[p];y=Y[names.index(k)];base=Y[names.index(anchor(k))];d=y-base;z=stats(d,x)
            ci=ci_delta(y,base);h=z['hac30'];paired[k][p]={'annual_increment':float(d.mean()*365),'incremental_alpha':z['alpha'],'hac30':h,'p_1404_floor':min(1.,1404*norm.sf(h)) if h is not None else None,'ci':ci}
    passed=[k for k in positive if k in shortlist and all(paired[k][p]['ci']['30'][0]>0 and paired[k][p]['p_1404_floor'] is not None and paired[k][p]['p_1404_floor']<.05 and rc[p]<.05 for p in ('validation','recent'))]
    out={'note':'Fixed library 12/24/48/120h state clocks, 30/5 and 90/15 day trend/asymmetry, symmetric long/short states, 12.5% tactical target, core context uses exact reconstructed noon control; scheduled/raw/margin/payoff/joint modes. Same target persists, one net quantity, funding actual archived with open price proxy, fees 40/80bp, terminal liquidation. Learned payoff labels use matured 730d/7d embargo, min20 pooled by change type and direction; approximate label costs before actual replay; no claim of untouched OOS. Capped combined target [-37.5%,62.5%]; carry not rerun. Regime daily stats are descriptive. Max-test 999 circular 30d blocks by split; global floor 1404 not exhaustive. No deployment.','count':len(names),'positive':positive,'timing_positive':timing_positive,'shortlist':shortlist,'passes':passed,'reality':rc,'paired':paired,'results':D}
    (ROOT/'intermediate_transition_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k!='results'}
    summary['selected']={p:{k:D['80bp'][p][k] for k in sorted(set(['cash','core','noon']+positive+timing_positive+shortlist))} for p in W}
    summary['leaders']={p:sorted(challengers,key=lambda k:D['80bp'][p][k]['incremental_vs_anchor'],reverse=True)[:5] for p in W}
    (ROOT/'intermediate_transition_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
