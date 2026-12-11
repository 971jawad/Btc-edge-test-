"""Anticipatory structural transitions, not a new frozen trading rule.
Test whether completing the daily decision intraday improves the existing core.
All signals use completed hours; no actual orders.
"""
import numpy as np, math, json, pathlib, datetime as dt
import interrupted_replay as ir
from intraday_funding_audit import funding
from positive_component_hybrid_v1 import build
from mechanism_discovery_v1 import stats,boot,stamp
from allweather_components_v1 import ci_delta
ROOT=pathlib.Path(__file__).resolve().parent
def roll(x,k):
    z=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (z[i+1]-z[np.maximum(0,i+1-k)])/k
def main():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==3600) and t[0]%86400==0
    o,h,l,c,v,buy=b[:,1:].T;D=c[23::24];r=np.r_[0.,np.diff(np.log(D))]
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t]);ev=sorted(k for k in rates if t[0]<=k<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    W={k:tuple(np.searchsorted(t,[stamp(a),stamp(z)])) for k,(a,z) in {'dev':('2020-08-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01'),'november':('2026-11-01','2026-12-01')}.items()}
    w,vol,_=build(b);cores={'base':w['trend-asym__calendar'],'vol':w['trend-asym__calendar']*np.where(vol>.04,.5,1.),'trend-short':w['trend-asym__calendar-trend']}
    # At hour i, use actual previous close, and simulate the current day ending at that close.
    # Previous 179 closes and 29 daily returns are known; provisional last return only.
    n=len(t);day=np.arange(n)//24;hour=np.arange(n)%24;prev=np.maximum(day-1,0);pc=np.r_[c[0],c[:-1]]
    last=D[prev];rp=np.log(pc/last)
    up=roll(np.maximum(r,0)**2,29)[prev]*29+np.maximum(rp,0)**2
    dn=roll(np.minimum(r,0)**2,29)[prev]*29+np.minimum(rp,0)**2
    ma=(roll(D,179)[prev]*179+pc)/180
    past60=D[np.maximum(day-60,0)]
    trend=pc>ma;asym=up>1.5*dn;bear=(pc<ma)&(pc<past60)
    cal=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).year%4==2 for x in t])
    proposed={'base':np.where(cal,-.25,np.where(trend&asym,.5,0.)),'trend-short':np.where(cal&bear,-.25,np.where(trend&asym,.5,0.))}
    proposed['vol']=proposed['base']*np.where(np.sqrt((up+dn)/30)>.04,.5,1.)
    # Exclude year-boundary special case: core at midnight owns known calendar change.
    # At daily start only the original core is used. Intraday decisions require day >=181.
    for a in proposed.values():a[:181*24]=0
    # Bottom-up evidence: empirical payoff of making the proposed change now vs midnight.
    # Labels end at that day's midnight. Fit monthly using trailing 730 days, with 7-day embargo.
    ret4=np.zeros(n);ret4[5:]=pc[5:]/c[:-5]-1
    flow=roll(2*buy-v,4)/np.maximum(roll(v,4),1);flow=np.r_[0.,flow[:-1]]
    volh=np.sqrt(np.maximum(roll(np.r_[0.,np.diff(np.log(c))]**2,168),1e-10));volh=np.r_[volh[0],volh[:-1]]
    def cat(x,th):return np.where(x>th,2,np.where(x< -th,0,1)).astype(int)
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in t[::24]])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,len(dates)]*24
    pred={};support={};diag={}
    for k,core in cores.items():
        delta=proposed[k]-core;direction=np.sign(delta)
        z=cat(direction*ret4/np.maximum(2*volh,.001),.5)*9+cat(direction*flow,.035)*3+cat(direction*rp,.015)
        p=np.zeros(n);cnt=np.zeros(n);prob=np.zeros(n)
        for start,end in zip(cuts,cuts[1:]):
            stop=start-168;lo=max(181*24,stop-730*24)
            if stop<=lo:continue
            for hr in (12,18,20):
                ids=np.arange(lo+(hr-lo%24)%24,stop,24);ids=ids[(delta[ids]!=0)&(ids+24-hr<n)]
                if len(ids)<20:continue
                # Isolate increase/reduction direction and use prior completed intraday features.
                future=ids+24-hr
                # Benefit per incremental notional before fees, incl earlier actual funding.
                fsum=np.r_[0.,np.cumsum(fr*o)]
                payoff=direction[ids]*((o[future]-o[ids])-(fsum[future+1]-fsum[ids+1]))/o[ids]
                # Future core value is a training label only, not available for current decisions.
                correct=(cores[k][future]==proposed[k][ids]).astype(float)
                test=np.arange(start+hr,min(end,n),24);test=test[delta[test]!=0]
                for d in (-1,1):
                    tr=direction[ids]==d;te=test[direction[test]==d]
                    if not tr.any():continue
                    counts=np.bincount(z[ids][tr],minlength=27);sums=np.bincount(z[ids][tr],weights=payoff[tr],minlength=27);succ=np.bincount(z[ids][tr],weights=correct[tr],minlength=27)
                    # Hierarchical shrinkage to zero payoff and 50% confirmation, 20 pseudo-observations.
                    p[te]=sums[z[te]]/(counts[z[te]]+20);cnt[te]=counts[z[te]];prob[te]=(succ[z[te]]+10)/(counts[z[te]]+20)
        pred[k]=p;support[k]=cnt;diag[k]={'candidate_hours':int(np.sum((delta!=0)&np.isin(hour,[12,18,20]))),'supported':int(np.sum(cnt>=15)),'max_abs_payoff':float(np.max(abs(p)))}
        pred[k+'-prob']=prob
    # Compare immediate core, fixed intraday schedule, conditional early transition,
    # conservative reduction-only, and blended confirmation/payoff gates.
    policies=[('baseline',0,'none')]+[(mode,hr,scope) for hr in (12,18,20) for mode in ('provisional','margin','payoff','blend') for scope in ('all','trim')]
    specs=[(k,*p) for k in cores for p in policies]
    N=len(specs)
    def replay(s,e,fee):
        cash=np.ones(N);q=np.zeros(N);last=np.full(N,99.);peak=np.ones(N);dd=np.zeros(N);fund=np.zeros(N);fees=np.zeros(N);gross=np.zeros(N);turn=np.zeros(N);changes=np.zeros(N,int);early=np.zeros(N,int);exp=np.zeros(N);Y=np.zeros((N,(e-s)//24));daypre=np.ones(N)
        for i in range(s,e):
            pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
            if hour[i]==0:daypre=pre.copy()
            target=last.copy()
            for j,(k,mode,hr,scope) in enumerate(specs):
                if hour[i]==0:target[j]=cores[k][i]
                elif hour[i]==hr and mode!='baseline':
                    a=proposed[k][i];old=last[j];delta=a-old
                    if not delta:continue
                    # Trim-only never increases absolute risk or reverses.
                    if scope=='trim' and (abs(a)>=abs(old) or a*old<0):continue
                    # Margin: require provisional trend/asymmetry evidence to be separated
                    # from decision boundaries. For exits, require decisive failure of at least one.
                    margin=(abs(pc[i]/ma[i]-1)>.003 and abs(up[i]-1.5*dn[i])/max(up[i]+dn[i],1e-10)>.10)
                    if mode=='margin' and not margin:continue
                    # Expected value accounts for risk of a false transition requiring reversal.
                    # One round trip worst case, with no assumption that the final state agrees.
                    if mode in ('payoff','blend') and not(support[k][i]>=15 and pred[k][i]>2*fee*(1-pred[k+'-prob'][i])+.0005):continue
                    if mode=='blend' and (pred[k+'-prob'][i]<.65 or not margin):continue
                    target[j]=a;early[j]+=1
            change=target!=last;q1=np.where(change,target*eq/o[i],q);delta=q1-q;cost=abs(delta)*o[i]*fee;cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre;changes+=change&(abs(delta)>1e-12);q=q1;last=target
            upper=cash+q*np.where(q>=0,h[i],l[i]);lower=cash+q*np.where(q>=0,l[i],h[i]);peak=np.maximum(peak,np.maximum(pre,upper));dd=np.maximum(dd,1-lower/peak);gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1];exp+=abs(q*o[i]/pre)
            if i==e-1:
                cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost;dd=np.maximum(dd,1-mark/peak)
            if hour[i]==23:Y[:,(i-s)//24]=mark/daypre-1
        total=np.prod(1+Y,axis=1)-1;assert np.max(abs(total-(gross-fund-fees)))<1e-7
        return Y,[{'total_return':float(total[j]),'early_changes':int(early[j]),'changes':int(changes[j]),'turnover':float(turn[j]),'fees':float(fees[j]),'funding_paid':float(fund[j]),'gross_price_pnl':float(gross[j]),'intrahour_dd_upper':float(dd[j]),'mean_abs_exposure':float(exp[j]/(e-s))} for j in range(N)]
    names=['|'.join(map(str,z)) for z in specs];bi={k:names.index(k+'|baseline|0|none') for k in cores};R={k:{} for k in names};V={}
    for period,(s,e) in W.items():
        x=np.prod((o[s+1:e+1]/o[s:e]).reshape(-1,24),1)-1
        for fee in (0.,.004,.008):
            cost=str(round(fee*10000))+'bp';Y,M=replay(s,e,fee)
            if fee==.008:V[period]=Y
            for j,k in enumerate(names):
                base=Y[bi[specs[j][0]]];d=Y[j]-base
                R[k].setdefault(cost,{})[period]={**stats(Y[j],x),**M[j],'incremental_total_return':float(np.prod(1+Y[j])-np.prod(1+base)),'incremental_annual_mean':float(d.mean()*365),'positive_weeks':float(np.mean([np.prod(1+Y[j,i:i+7])>1 for i in range(0,len(d),7)]))}
        print('completed',period,flush=True)
    P=('dev','validation','recent');shortlist=sorted([k for k in names if '|baseline|' not in k and R[k]['80bp']['dev']['early_changes']>=10 and R[k]['80bp']['dev']['incremental_total_return']>0],key=lambda k:R[k]['80bp']['dev']['incremental_annual_mean'],reverse=True)[:8]
    ci={};rc={}
    for p in P:
        Y=V[p];D0=Y-np.stack([Y[bi[k[0]]] for k in specs]);n0=D0.shape[1];rng=np.random.default_rng(42);actual=D0.mean(1).max();center=D0-D0.mean(1)[:,None];hits=0
        for z in range(999):
            ids=((rng.integers(n0,size=(math.ceil(n0/30),1))+np.arange(30))%n0).ravel()[:n0];hits+=center[:,ids].mean(1).max()>=actual
        rc[p]=(hits+1)/1000
        for k in shortlist:
            j=names.index(k);ci.setdefault(k,{})[p]=ci_delta(Y[j],Y[bi[specs[j][0]]])
    stable=[k for k in names if '|baseline|' not in k and all(R[k]['80bp'][p]['early_changes']>=10 and R[k]['80bp'][p]['incremental_total_return']>0 and R[k]['80bp'][p]['cagr']>0 for p in P)]
    passes=[k for k in shortlist if k in stable and all(ci[k][p]['30'][0]>0 and rc[p]<.05 for p in ('validation','recent'))]
    out={'note':'75 fixed policies. Original structural targets at midnight, provisional daily close at 12/18/20 UTC. Top-down raw/margin and bottom-up conditional realized payoff, blended confirmation. 730d trailing monthly fit, seven-day embargo, labels end same day at midnight, empirical shrinkage and minimum support. Matched immediate baseline, trim-only or all transitions. No new trade when target unchanged; costs 0/40/80bp per side and settled funding using traded open proxy. Terminal next-open liquidation (not earlier last-hour close). Historical reuse, not untouched. 999 centered 30d incremental max-statistic resamples; global correction and execution unverified. No deployment.','count':N,'diagnostics':diag,'stable':stable,'shortlist':shortlist,'passes':passes,'reality':rc,'ci':ci,'results':R}
    (ROOT/'anticipatory_transition_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k!='results'}
    summary['leaders']={p:[{'name':k,'metrics':R[k]['80bp']} for k in sorted([k for k in names if R[k]['80bp'][p]['early_changes']>0],key=lambda k:R[k]['80bp'][p]['incremental_total_return'],reverse=True)[:5]] for p in W}
    summary['baselines']={k:R[k]['80bp'] for k in names if '|baseline|' in k}
    (ROOT/'anticipatory_transition_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
