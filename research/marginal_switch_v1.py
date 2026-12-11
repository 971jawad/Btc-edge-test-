"""Causal marginal switching decision experiment, independent of prior policy grid.
Past observed state transitions estimate signed next-block price payoff. Explicit switching cost.
No real execution or frozen modifications.
"""
import json,math,pathlib,datetime as dt
import numpy as np
import interrupted_replay as ir
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def roll(x,n):
    z=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (z[i+1]-z[np.maximum(0,i+1-n)])/n
def lag(x,n):
    z=np.zeros_like(x);z[n:]=x[:-n];return z
def cat(x,th):return np.where(x>th,2,np.where(x< -th,0,1)).astype(int)
def build(b,rate):
    t=b[:,0].astype(int);o,h,l,c,v,buy=b[:,1:].T
    log=np.log(c);r=np.r_[0.,np.diff(log)];vol=np.sqrt(np.maximum(roll(r*r,168),1e-10))
    shock=cat((log-lag(log,4))/np.maximum(vol*2,.001),1.);shockprev=lag(shock,4)
    flow=cat(roll(2*buy-v,4)/np.maximum(roll(v,4),1),.035)
    loc=(c-l)/np.maximum(h-l,1e-8);wick=cat(loc-.5,.2)
    trend=cat(log-roll(log,720),.025);volreg=cat(np.log(np.maximum(np.sqrt(np.maximum(roll(r*r,24),1e-10))/vol,1e-5)),.3)
    slow=cat(log-lag(log,168),.025);fund=cat(roll(rate,72)*72,.0005)
    return {'bottom':lag(shock*27+shockprev*9+flow*3+wick,1),'top':lag(trend*27+volreg*9+slow*3+fund,1)},lag(vol,1)
def forecast(t,o,states,hold):
    n=len(t);label=np.zeros(n);label[:-hold]=o[hold:]/o[:-hold]-1
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in t])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,n];out={k:np.zeros(n) for k in states};sig={k:np.zeros(n) for k in states}
    for l,e in zip(cuts,cuts[1:]):
        if t[l]<stamp('2022-01-01'):continue
        stop=l-168-hold;ids=np.arange(max(2160,stop-2*8760),stop,hold)
        if len(ids)<500:continue
        for k,z in states.items():
            count=np.bincount(z[ids],minlength=81);v=np.bincount(z[ids],weights=label[ids],minlength=81)
            sq=np.bincount(z[ids],weights=label[ids]**2,minlength=81)
            # Shrink to zero rather than bullish unconditional drift; sparse states remain neutral.
            mu=v/(count+40);second=(sq+40*np.mean(label[ids]**2))/(count+40)
            a=z[l:e];out[k][l:e]=np.where(count[a]>=30,mu[a],0.);sig[k][l:e]=np.maximum(second[a]-mu[a]**2,1e-7)
    out['combined']=(out['bottom']+out['top'])/2;sig['combined']=np.maximum(sig['bottom'],sig['top'])
    return out,sig
def sim(b,rate,p,var,hold,policy,side,fee,s,e):
    t=b[:,0].astype(int);o,h,l,c=b[:,1:5].T
    grid=np.array([-.25,-.125,0.,.125,.25]);grid=grid[grid>=0] if side=='long' else grid[grid<=0] if side=='short' else grid
    cash=1.;q=0.;R=[];peak=1.;dd=0.;turn=0.;entries=changes=0;gross=funds=fees=0.;active=0;prev=0.;weekly=[]
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*rate[i];cash-=f;funds+=f/pre;eq=cash+q*o[i];w=q*o[i]/eq;target=None
        if i==e-1:target=0.
        elif t[i]%(hold*H)==0:
            # Forecast payoff of holding target until next review; switching only pays incremental turnover.
            # No future actual funding is used in decisions. Realized funding charged above.
            risk=2.*grid*grid*var[i]
            utility=grid*p[i]-risk
            if policy=='marginal':utility-=fee*np.abs(grid-w)
            elif policy=='roundtrip-gate':utility-=2*fee*np.abs(grid)
            # Staying at exact drifted exposure is a feasible action, no rebalancing needed.
            k=int(np.argmax(utility));target=float(grid[k])
            if policy=='marginal':
                stay=w*p[i]-2*w*w*var[i]
                if abs(w)<=.30 and stay>=utility[k]-1e-12:target=None
            if policy!='marginal' and target==prev:target=None
        if target is not None:
            q1=target*eq/o[i];delta=q1-q;cost=abs(delta)*o[i]*fee
            cash-=delta*o[i]+cost;fees+=cost/pre;turn+=abs(delta)*o[i]/pre
            if abs(delta)>1e-12:changes+=1;entries+=int(q1!=0 and (q==0 or q*q1<0))
            q=q1;prev=target
        upper=cash+q*(h[i] if q>=0 else l[i]);lower=cash+q*(l[i] if q>=0 else h[i]);peak=max(peak,pre,upper);dd=max(dd,1-lower/peak)
        mark=cash+q*o[i+1];R.append(mark/pre-1);gross+=q*(o[i+1]-o[i])/pre;active+=q!=0
    y=np.prod(1+np.array(R).reshape(-1,24),axis=1)-1
    return y,{'entries':entries,'changes':changes,'turnover':turn,'gross_contribution_sum':gross,'fee_contribution_sum':fees,'funding_contribution_sum':funds,'active_fraction':active/(e-s),'intrahour_dd_upper':dd,'weekly_positive_fraction':float(np.mean([np.prod(1+y[j:j+7])>1 for j in range(0,len(y),7)]))}
def main():
    b=np.array([r for r in ir.load() if r[0]<=stamp('2026-12-01')]);t=b[:,0].astype(int);assert np.all(np.diff(t)==H) and t[-1]==stamp('2026-12-01')
    rates,_=funding();rate=np.array([rates.get(int(x),0.) for x in t]);ev=sorted(k for k in rates if t[0]<=k<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    states,_=build(b,rate)
    W={k:(int(np.searchsorted(t,stamp(l))),int(np.searchsorted(t,stamp(r)))) for k,(l,r) in {'dev':('2022-01-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}.items()}
    R={};Y={}
    for hold in (4,12):
        pred,var=forecast(t,b[:,1],states,hold)
        for k,p in pred.items():
            for policy in ('greedy','roundtrip-gate','marginal'):
                for side in ('long','short','both'):
                    key=f'{hold}h-{k}-{policy}-{side}';R[key]={};Y[key]={}
                    for fee in (.004,.008):
                        cost=str(round(fee*10000))+'bp';R[key][cost]={}
                        for n,(s,e) in W.items():
                            y,m=sim(b,rate,p,var[k],hold,policy,side,fee,s,e);x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
                            R[key][cost][n]={**stats(y,x),**m}
                            if fee==.008:Y[key][n]=y
        print('completed horizon',hold,flush=True)
    N=len(R)
    for v in R.values():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k,v in R.items() if v['80bp']['dev']['entries']>=10 and v['80bp']['dev']['cagr']>0 and (v['80bp']['dev']['hac30'] or 0)>0],key=lambda k:R[k]['80bp']['dev']['hac30'],reverse=True)[:8]
    ci={};rc={}
    for p,(s,e) in W.items():
        x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
        rc[p]=reality(np.array([v[p] for v in Y.values()]),x)
        for k in shortlist:ci.setdefault(k,{})[p]=boot(Y[k][p],x)
    passes=[k for k in shortlist if all(R[k]['80bp'][p]['entries']>=20 and R[k]['80bp'][p]['cagr']>0 and R[k]['80bp'][p]['alpha']>0 and R[k]['80bp'][p]['batch_p'] is not None and R[k]['80bp'][p]['batch_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    effects={}
    for alternative in ('roundtrip-gate','marginal'):
        pairs=[(k,k.replace('-greedy-','-'+alternative+'-')) for k in R if '-greedy-' in k]
        effects[alternative]={p:{'pairs':len(pairs),**{z+'_delta':float(np.mean([R[b]['80bp'][p][z]-R[a]['80bp'][p][z] for a,b in pairs])) for z in ('alpha','turnover','active_fraction','gross_contribution_sum','fee_contribution_sum','funding_contribution_sum')}} for p in W}
    out={'note':'54 candidates, 4h/12h decision grid, empirical conditional state transition payoff, nonoverlapping past labels, monthly 2-year trailing fit with 7d+label embargo, shrinkage. Two engines and equal blend. Greedy vs round-trip gate vs incremental switching-cost objective, nominal max 25% at decisions (drift possible); 40/80bp per side, settled funding at traded open proxy. Cost scenarios refit policy choice not just fee sensitivity. 2x variance penalty heuristic, not Kelly. No actual fills/untouched holdout/global multiplicity. No deployment.','count':N,'hours':len(t),'shortlist':shortlist,'passes':passes,'bootstrap':ci,'reality':rc,'effects':effects,'results':R}
    (ROOT/'marginal_switch_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k!='results'}
    summary['leaders']=[{'name':k,'metrics':R[k]['80bp']} for k in sorted([k for k in R if R[k]['80bp']['recent']['entries']>=10],key=lambda k:R[k]['80bp']['recent']['alpha'],reverse=True)[:5]]
    summary['positive_all']=[k for k,v in R.items() if all(v['80bp'][p]['entries']>=10 and v['80bp'][p]['cagr']>0 and v['80bp'][p]['alpha']>0 for p in W)]
    summary['active_by_policy']={k:{p:max(v['80bp'][p]['entries'] for n,v in R.items() if '-'+k+'-' in n) for p in W} for k in ('greedy','roundtrip-gate','marginal')}
    (ROOT/'marginal_switch_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n');print(json.dumps(summary,indent=2,allow_nan=False))
if __name__=='__main__':main()
