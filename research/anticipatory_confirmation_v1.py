"""Fixed noon-rule confirmation audit, with delayed execution and carry. No tuning."""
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
    from cross_market_intraday_v1 import acquire
    from cross_asset_transition_v1 import carry
    from scipy.stats import norm,binomtest
    W['december_observed']=tuple(np.searchsorted(t,[stamp('2026-12-01'),stamp('2026-12-10')]))
    # Explicit separate non-overlapping futures periods, no claim of untouched data.
    margin=(abs(pc/ma-1)>.003)&(abs(up-1.5*dn)/np.maximum(up+dn,1e-10)>.10)
    def simulate(k,s,e,fee,delay=0,frac=1.,skip=-1,baseline=False):
        core=cores[k];a=proposed[k]
        events=np.arange(s+12,e,24)
        events=events[margin[events]&(a[events]!=core[events])]
        plans={int(i+delay):float(core[i]+frac*(a[i]-core[i])) for i in events if i!=skip and i+delay<e} if not baseline else {}
        cash=1.;q=0.;lastw=99.;peak=1.;dd=0.;fees=fund=gross=turn=0.;changes=0;R=[];daily=1.
        for i in range(s,e):
            pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
            target=lastw
            if hour[i]==0:daily=pre;target=core[i]
            elif i in plans:target=plans[i]
            if target!=lastw:
                q1=target*eq/o[i];delta=q1-q;cost=abs(delta)*o[i]*fee
                cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre;changes+=abs(delta)>1e-12;q=q1;lastw=target
            high=cash+q*(h[i] if q>=0 else l[i]);low=cash+q*(l[i] if q>=0 else h[i]);peak=max(peak,pre,high);dd=max(dd,1-low/peak)
            gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1]
            if i==e-1:
                cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost;dd=max(dd,1-mark/peak)
            if hour[i]==23:R.append(mark/daily-1)
        y=np.array(R);total=float(np.prod(1+y)-1);assert abs(total-(gross-fund-fees))<1e-8
        return y,{'total_return':total,'changes':int(changes),'early_changes':len(plans),'fees':fees,'funding_paid':fund,'gross_price_pnl':gross,'turnover':turn,'intrahour_dd_upper':dd},events
    def compare(y,base,x):
        d=y-base;n=len(d);u=d-d.mean();v=float(u@u/n);out={}
        for L in (7,30):
            g=v+sum(2*(1-j/(L+1))*float(u[j:]@u[:-j]/n) for j in range(1,min(n-1,L)+1))
            out['paired_hac'+str(L)]=float(d.mean()/math.sqrt(g/n)) if g>1e-24 else None
        h=out['paired_hac30'];out['p_floor_1404']=min(1.,1404*norm.sf(h)) if h is not None else None
        out.update({'incremental_total_return':float(np.prod(1+y)-np.prod(1+base)),'annual_incremental_mean':float(d.mean()*365),'paired_ci':ci_delta(y,base),'incremental_alpha':stats(d,x)['alpha']})
        return out
    def combine(a,c):
        v=.5*(np.r_[1.,np.cumprod(1+a)]+np.r_[1.,np.cumprod(1+c)])
        return v[1:]/v[:-1]-1
    spot=acquire();bb=b[:np.searchsorted(t,stamp('2026-12-01'))];present=np.array([int(k) in spot for k in bb[:,0]]);sp=np.array([spot.get(int(k),(1.,1.,1.,1.,0.,0.)) for k in bb[:,0]])
    R={};coverage={};events_all={k:[] for k in ('base','vol')};raw={k:[] for k in ('base','vol')};benchmark=[]
    for p,(s,e) in W.items():
        assert e>s and e<len(t)
        x=np.prod((o[s+1:e+1]/o[s:e]).reshape(-1,24),1)-1
        ev=sorted(k for k in rates if t[s]<=k<t[e]);covered=bool(ev and ev[0]-t[s]<=86400 and t[e]-ev[-1]<=86400 and (len(ev)<2 or max(np.diff(ev))<=86400))
        coverage[p]={'funding_events':len(ev),'coverage_pass':covered}
        if not covered and p=='december_observed':
            print('December skipped: missing complete funding archive',flush=True);continue
        assert covered
        R[p]={}
        for fee in (.004,.008,.012,.016):
            z=str(round(fee*10000))+'bp';R[p][z]={}
            cy=None
            if p!='december_observed' and fee in (.004,.008):
                cy,cm=carry(bb,sp,present,fr[:len(bb)],s,e,fee,'always')
                R[p][z]['carry']={**stats(cy,x),**cm,'total_return':float(np.prod(1+cy)-1)}
            for k in ('base','vol'):
                base,bm,_=simulate(k,s,e,fee,baseline=True);R[p][z][k]={'baseline':{**stats(base,x),**bm}}
                A=R[p][z][k]
                for delay,frac in [(0,1.),(0,.5),(1,1.),(2,1.),(4,1.)]:
                    y,m,events=simulate(k,s,e,fee,delay,frac)
                    key=f'delay{delay}-fraction{frac}';A[key]={**stats(y,x),**m,**compare(y,base,x)}
                    if cy is not None:
                        a=combine(y,cy);control=combine(base,cy)
                        A[key]['carry_hybrid']={**stats(a,x),**compare(a,control,x),'total_return':float(np.prod(1+a)-1),'positive_weeks':float(np.mean([np.prod(1+a[j:j+7])>1 for j in range(0,len(a),7)]))}
                        A['baseline']['carry_hybrid']={**stats(control,x),'total_return':float(np.prod(1+control)-1),'positive_weeks':float(np.mean([np.prod(1+control[j:j+7])>1 for j in range(0,len(control),7)]))}
                    if fee==.008 and delay==0 and frac==1. and p in ('dev','validation','recent'):
                        raw[k].append((y,base,x))
                        # Each event's influence on terminal log wealth: remove one, leave everything else identical.
                        for i in events:
                            loo,_,_=simulate(k,s,e,fee,skip=int(i))
                            effect=float(np.log1p(y).sum()-np.log1p(loo).sum())
                            events_all[k].append({'utc':dt.datetime.fromtimestamp(int(t[i]),dt.timezone.utc).isoformat(),'period':p,'old_target':float(cores[k][i]),'new_target':float(proposed[k][i]),'confirmed':bool(proposed[k][i]==cores[k][i+12]),'terminal_log_wealth_influence':effect})
        print('completed',p,flush=True)
    pooled={}
    for k,parts in raw.items():
        y,base,x=map(np.concatenate,zip(*parts));events=events_all[k]
        vals=np.array([a['terminal_log_wealth_influence'] for a in events])
        positive=int((vals>0).sum());negative=int((vals<0).sum());n=positive+negative
        pooled[k]={**compare(y,base,x),'events':len(events),'positive_influence':positive,'negative_influence':negative,'confirmed':sum(a['confirmed'] for a in events),'event_sign_p_descriptive':float(binomtest(positive,n,.5,alternative='greater').pvalue) if n else None,'sum_log_influence':float(vals.sum()),'largest_log_influence':float(vals.max()) if len(vals) else None,'pooled_log_wealth_advantage':float(np.log1p(y).sum()-np.log1p(base).sum()),'without_largest_log_influence':float(np.log1p(y).sum()-np.log1p(base).sum()-vals.max()) if len(vals) else None,'event_details':events}
    out={'note':'Fixed noon rule (0.3% trend and 0.10 asymmetry margin), same original structural baseline, 0/1/2/4h fixed delays without signal recomputation, half and full exposure; 40/80/120/160bp per side, actual archived funding traded-open proxy. Historical windows independently reset; pooled series concatenates three nonoverlapping windows, not continuous holdings. 999 paired block resamples, paired HAC on incremental mean, 1404 historical trial floor not complete. Leave-one-event-out influences include persistent later sizing effects; sign test descriptive because events not independent. Carry exact archived spot paired sleeve, 50/50 initial split, original last-hour-open liquidation, retrospective gaps, no real collateral/fills. December1–9 evaluation only if funding coverage passes; otherwise explicitly skipped. Not prospective, no carry there. No tuning, no new frozen edits or deployment.','results':R,'pooled':pooled,'coverage':coverage}
    (ROOT/'anticipatory_confirmation_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False,default=lambda v:v.item() if isinstance(v,np.generic) else str(v))+'\n')
if __name__=='__main__':main()
