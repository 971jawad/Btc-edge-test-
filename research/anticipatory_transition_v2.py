"""Second generation transition study: causal path distribution and staged execution.
Exact original core and noon margin controls; historical research only.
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
    # Estimate the probability of a future daily state using non-event days too.
    # Same-hour historical remaining-day returns normalized by known volatility.
    ret=np.r_[0.,np.diff(np.log(c))]
    vh=np.sqrt(np.maximum(roll(ret*ret,168),1e-10));vh=np.r_[vh[0],vh[:-1]]
    sigma=vh*np.sqrt(np.maximum(24-hour,1))
    fsum=np.r_[0.,np.cumsum(fr*o)]
    pred={};prob={};support={}
    for k,core in cores.items():
        pred[k]=np.zeros(n);prob[k]=np.zeros(n);support[k]=np.zeros(n)
        # Per unit equity expected gross price/funding benefit; predicted extra fee turnover.
        pred[k+'-extra']=np.zeros(n)
        ids=np.flatnonzero((proposed[k]!=core)&np.isin(hour,[8,12,16,18,20]))
        for i in ids:
            if i<365*24:continue
            hr=hour[i];a=proposed[k][i];old=core[i];delta=a-old
            # Strictly matured prior 730 days, seven-day embargo, one observation per day.
            lo=max(181*24,i-730*24)
            train=np.arange(lo+(hr-lo%24)%24,i-7*24,24)
            end=train+24-hr
            if len(train)<120:continue
            # Match intraday direction of move from prior close, not final future direction.
            match=np.sign(rp[train])==np.sign(rp[i])
            if match.sum()>=120:train=train[match];end=end[match]
            # Actual remaining-day price and funding from historical paths only.
            rr=np.log(c[end-1]/pc[train])/np.maximum(sigma[train],1e-8)
            rr=np.clip(rr,-8,8)*sigma[i]
            final=pc[i]*np.exp(rr)
            final_r=np.log(final/last[i])
            u=up[i]-max(rp[i],0.)**2+np.maximum(final_r,0.)**2
            d=dn[i]-min(rp[i],0.)**2+np.minimum(final_r,0.)**2
            fm=(ma[i]*180-pc[i]+final)/180
            tr=final>fm;asy=u>1.5*d;be=(final<fm)&(final<past60[i])
            nextcal=cal[i+24-hr]
            if k=='trend-short':w0=np.where(nextcal&be,-.25,np.where(tr&asy,.5,0.))
            else:w0=np.where(nextcal,-.25,np.where(tr&asy,.5,0.))
            if k=='vol':w0=w0*np.where(np.sqrt((u+d)/30)>.04,.5,1.)
            # Next-open gap estimated from the same past observations, not current future prices.
            gap=o[end]/c[end-1]-1
            move=np.exp(rr)*(1+gap)-1
            fund=(fsum[end+1]-fsum[train+1])/o[train]
            pred[k][i]=float(delta*np.mean(move-fund))
            pred[k+'-extra'][i]=float(np.mean(abs(delta)+abs(w0-a)-abs(w0-old)))
            prob[k][i]=float(np.mean(w0==a));support[k][i]=len(train)
    # Preserve exact old noon margin and baseline; split additions from reductions.
    policies=[('baseline',(0,), 'all',1.)]
    policies += [('margin',(12,),scope,frac) for scope in ('all','add','trim') for frac in (1.,.5)]
    policies += [(mode,hrs,scope,frac) for mode in ('margin','path','joint') for hrs in ((8,),(16,),(18,),(8,12,16,20)) for scope in ('all','add','trim') for frac in (1.,.5)]
    policies += [(mode,(12,),scope,frac) for mode in ('path','joint') for scope in ('all','add','trim') for frac in (1.,.5)]
    specs=[(k,*p) for k in cores for p in policies]
    N=len(specs)
    names=[k+'|'+m+'|'+','.join(map(str,hrs))+'|'+scope+'|'+str(frac) for k,m,hrs,scope,frac in specs]
    bi={k:names.index(k+'|baseline|0|all|1.0') for k in cores}
    # Precompute causal decision masks once for speed.
    targets=np.stack([proposed[k] for k,_,_,_,_ in specs])
    base_targets=np.stack([cores[k] for k,_,_,_,_ in specs])
    margin=(abs(pc/ma-1)>.003)&(abs(up-1.5*dn)/np.maximum(up+dn,1e-10)>.10)
    def replay(s,e,fee):
        cash=np.ones(N);q=np.zeros(N);lastw=np.full(N,99.);peak=np.ones(N);dd=np.zeros(N);fund=np.zeros(N);fees=np.zeros(N);gross=np.zeros(N);turn=np.zeros(N);changes=np.zeros(N,int);early=np.zeros(N,int);correct=np.zeros(N,int);adds=np.zeros(N,int);trims=np.zeros(N,int);exp=np.zeros(N);Y=np.zeros((N,(e-s)//24));daypre=np.ones(N);done=np.zeros(N,bool)
        # Path gate requires expected benefit above expected extra cost + 5bp per altered notional.
        valid=np.zeros((N,len(t)),bool)
        for j,(k,mode,hrs,scope,frac) in enumerate(specs):
            a=proposed[k];old=cores[k];change=a!=old
            allow=change&np.isin(hour,hrs)&(hour!=0)
            if scope=='trim':allow&=(abs(a)<abs(old))&(a*old>=0)
            if scope=='add':allow&=(abs(a)>abs(old))&(a*old>=0)
            if mode in ('margin','joint'):allow&=margin
            if mode in ('path','joint'):allow&=(support[k]>=120)&(prob[k]>=.65)&(pred[k]>fee*pred[k+'-extra']+.0005*abs(a-old))
            if mode=='baseline':allow[:]=False
            valid[j]=allow
        for i in range(s,e):
            pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
            target=lastw.copy()
            if hour[i]==0:
                daypre=pre.copy();target=base_targets[:,i].copy();done[:]=False
            else:
                go=valid[:,i]&~done
                a=targets[:,i];new=base_targets[:,i]+fractions*(a-base_targets[:,i])
                target=np.where(go,new,target)
                early+=go;adds+=go&(abs(new)>abs(lastw));trims+=go&(abs(new)<abs(lastw))
                # Diagnostic only, NEVER used in the trading decision.
                end=i+24-hour[i];correct+=go&(a==base_targets[:,end]);done|=go
            ch=target!=lastw;q1=np.where(ch,target*eq/o[i],q);delta=q1-q;cost=abs(delta)*o[i]*fee;cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre;changes+=ch&(abs(delta)>1e-12);q=q1;lastw=target
            upper=cash+q*np.where(q>=0,h[i],l[i]);lower=cash+q*np.where(q>=0,l[i],h[i]);peak=np.maximum(peak,np.maximum(pre,upper));dd=np.maximum(dd,1-lower/peak);gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1];exp+=abs(q*o[i]/pre)
            if i==e-1:
                cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost;dd=np.maximum(dd,1-mark/peak)
            if hour[i]==23:Y[:,(i-s)//24]=mark/daypre-1
        total=np.prod(1+Y,axis=1)-1;assert np.max(abs(total-(gross-fund-fees)))<1e-7
        return Y,[{'total_return':float(total[j]),'early_changes':int(early[j]),'confirmed_changes':int(correct[j]),'early_adds':int(adds[j]),'early_trims':int(trims[j]),'changes':int(changes[j]),'turnover':float(turn[j]),'fees':float(fees[j]),'funding_paid':float(fund[j]),'gross_price_pnl':float(gross[j]),'intrahour_dd_upper':float(dd[j]),'mean_abs_exposure':float(exp[j]/(e-s))} for j in range(N)]
    fractions=np.array([z[-1] for z in specs]);R={k:{} for k in names};V={}
    for period,(s,e) in W.items():
        x=np.prod((o[s+1:e+1]/o[s:e]).reshape(-1,24),1)-1
        for fee in (0.,.004,.008):
            cost=str(round(fee*10000))+'bp';Y,M=replay(s,e,fee)
            if fee==.008:V[period]=Y
            for j,k in enumerate(names):
                base=Y[bi[specs[j][0]]];d=Y[j]-base
                R[k].setdefault(cost,{})[period]={**stats(Y[j],x),**M[j],'incremental_total_return':float(np.prod(1+Y[j])-np.prod(1+base)),'incremental_annual_mean':float(d.mean()*365),'positive_weeks':float(np.mean([np.prod(1+Y[j,i:i+7])>1 for i in range(0,len(d),7)]))}
        print('completed',period,flush=True)
    P=('dev','validation','recent')
    shortlist=sorted([k for k in names if '|baseline|' not in k and R[k]['80bp']['dev']['early_changes']>=10 and R[k]['80bp']['dev']['incremental_total_return']>0],key=lambda k:R[k]['80bp']['dev']['incremental_annual_mean'],reverse=True)[:8]
    ci={};rc={}
    for p in P:
        Y=V[p];D0=Y-np.stack([Y[bi[k[0]]] for k in specs]);n0=D0.shape[1];rng=np.random.default_rng(42);actual=D0.mean(1).max();center=D0-D0.mean(1)[:,None];hits=0
        for z in range(999):
            ids=((rng.integers(n0,size=(math.ceil(n0/30),1))+np.arange(30))%n0).ravel()[:n0];hits+=center[:,ids].mean(1).max()>=actual
        rc[p]=(hits+1)/1000
        for k in list(dict.fromkeys(shortlist+['base|margin|12|all|1.0','vol|margin|12|all|1.0'])):
            j=names.index(k);ci.setdefault(k,{})[p]=ci_delta(Y[j],Y[bi[specs[j][0]]])
    positive=[k for k in names if '|baseline|' not in k and all(R[k]['80bp'][p]['early_changes']>0 and R[k]['80bp'][p]['incremental_total_return']>0 for p in P)]
    stable=[k for k in positive if all(R[k]['80bp'][p]['early_changes']>=10 and R[k]['80bp'][p]['cagr']>0 for p in P)]
    passes=[k for k in shortlist if k in stable and all(ci[k][p]['30'][0]>0 and rc[p]<.05 for p in ('validation','recent'))]
    out={'note':'Original noon margin and midnight controls, separate entry/increase and exit/reduction, half or full early target, single decision or first eligible of four reviews. Path distribution uses historical same-hour normalized remaining-day moves with prior 730 days, 7d embargo, sign matching and min120 daily observations. Forecast fee and funding approximations only; replay charges full actual modeled fees and archived funding at traded open mark. First transition only per day, half staged to next midnight, no future signal. No new frozen rule. Reused history, no actual fills, full multiplicity or independent prospective proof.','count':N,'positive':positive,'stable':stable,'shortlist':shortlist,'passes':passes,'reality':rc,'ci':ci,'results':R}
    (ROOT/'anticipatory_transition_v2.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k!='results'}
    ks=set(positive+shortlist+[k for k in names if '|baseline|' in k or '|margin|12|' in k])
    summary['selected']={k:R[k] for k in sorted(ks)}
    summary['leaders']={p:sorted([k for k in names if R[k]['80bp'][p]['early_changes']>0],key=lambda k:R[k]['80bp'][p]['incremental_total_return'],reverse=True)[:5] for p in W}
    summary['path_activity']={p:max(R[k]['80bp'][p]['early_changes'] for k in names if '|path|' in k) for p in W}
    (ROOT/'anticipatory_transition_summary_v2.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
