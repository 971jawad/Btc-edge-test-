"""Positive-evidence focused hybrid; not original UDS or any frozen strategy.
Uses completed daily structure and hourly execution; independent capital sleeves.
"""
import numpy as np, json, math,pathlib,datetime as dt
import interrupted_replay as ir
from intraday_funding_audit import funding
from cross_market_intraday_v1 import acquire
from cross_asset_transition_v1 import carry
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
def build(b):
    t=b[:,0].astype(int);o,h,l,c,v,buy=b[:,1:].T
    D=c[23::24];n=len(D);w={}
    def roll(x,k):
        z=np.r_[0.,np.cumsum(x)];i=np.arange(len(x));return (z[i+1]-z[np.maximum(0,i+1-k)])/k
    r=np.r_[0.,np.diff(np.log(D))];up=roll(np.maximum(r,0)**2,30);down=roll(np.minimum(r,0)**2,30)
    ma=roll(D,180);trend=D>ma
    ret60=np.zeros(n);ret60[60:]=D[60:]/D[:-60]-1
    # At UTC daily open, use only preceding complete day.
    def align(x):return np.repeat(np.r_[0,x[:-1]],24)
    tr=align(trend).astype(bool);asym=align(up>1.5*down).astype(bool);bear=align((D<ma)&(ret60<0)).astype(bool)
    cal=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).year%4==2 for x in t])
    valid=np.arange(len(t))>=181*24
    for long in ('calendar','trend-asym'):
        for short in ('none','calendar','calendar-trend'):
            a=(~cal if long=='calendar' else tr&asym)
            s=np.zeros(len(t),bool) if short=='none' else cal if short=='calendar' else cal&bear
            w[long+'__'+short]=np.where(valid,np.where(s,-.25,np.where(a,.5,0.)),0.)
    vol=align(np.sqrt(roll(r*r,30)))
    # Prior completed four hours; no current bar in confirmation.
    impulse=np.zeros(len(t));impulse[5:]=c[4:-1]/c[:-5]-1
    return w,vol,impulse
def sim(b,fr,w,vol,imp,s,e,fee,policy):
    t=b[:,0].astype(int);o,h,l,c=b[:,1:5].T
    cash=1.;q=0.;last=0.;R=[];fund=fees=turn=0.;entries=changes=active=0;peak=1.;dd=0.;pending=None
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f
        eq=cash+q*o[i];target=None;desired=float(w[i])
        if policy=='vol':desired*=.5 if vol[i]>.04 else 1.
        if i==e-1:target=0.
        elif i%24==0:
            if policy=='timing' and desired!=last and desired!=0:
                # Risk reductions/exit immediately; new direction waits for completed 4h confirmation.
                if last!=0 and (last*desired<0 or abs(desired)<abs(last)):target=0.
                pending=(desired,i+12)
            else:
                pending=None
                if desired!=last:target=desired
        if policy=='timing' and pending is not None and i<e-1 and i%4==0:
            d,expiry=pending
            if i>=expiry or d*imp[i]>0:target=d;pending=None
        if target is not None:
            q1=target*eq/o[i];delta=q1-q;cost=abs(delta)*o[i]*fee
            cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre;changes+=int(abs(delta)>1e-12);entries+=int(q1!=0 and (q==0 or q*q1<0));q=q1;last=target
        hi=cash+q*(h[i] if q>=0 else l[i]);lo=cash+q*(l[i] if q>=0 else h[i]);peak=max(peak,pre,hi);dd=max(dd,1-lo/peak)
        R.append((cash+q*o[i+1])/pre-1);active+=q!=0
    y=np.prod(1+np.array(R).reshape(-1,24),1)-1
    return y,{'entries':entries,'changes':changes,'fees':fees,'funding_paid':fund,'turnover':turn,'active_fraction':active/(e-s),'intrahour_dd_upper':dd,'positive_weeks':float(np.mean([np.prod(1+y[i:i+7])>1 for i in range(0,len(y),7)]))}
def main():
    b=np.array([r for r in ir.load() if r[0]<stamp('2026-12-01')]);t=b[:,0].astype(int);assert np.all(np.diff(t)==3600) and t[0]%86400==0
    rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);ev=sorted(k for k in rates if t[0]<=k<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    signals,vol,imp=build(b);spot=acquire();present=np.array([int(x) in spot for x in t]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in t])
    W={k:(int(np.searchsorted(t,stamp(l))),int(np.searchsorted(t,stamp(r)))) for k,(l,r) in {'dev':('2020-08-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-11-30')}.items()}
    X={k:np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1 for k,(s,e) in W.items()}
    R={};Y={}
    for name,w in signals.items():
        for policy in ('base','vol','timing'):
            k=name+'-'+policy;R[k]={};Y[k]={}
            for fee in (.004,.008):
                cost=str(round(fee*10000))+'bp';R[k][cost]={};Y[k][cost]={}
                for p,(s,e) in W.items():
                    y,m=sim(b,fr,w,vol,imp,s,e,fee,policy);R[k][cost][p]={**stats(y,X[p]),**m};Y[k][cost][p]=y
    R['carry']={};Y['carry']={}
    for fee in (.004,.008):
        cost=str(round(fee*10000))+'bp';R['carry'][cost]={};Y['carry'][cost]={}
        for p,(s,e) in W.items():
            y,m=carry(b,sp,present,fr,s,e,fee,'always');R['carry'][cost][p]={**stats(y,X[p]),**m};Y['carry'][cost][p]=y
    # 50/50 starting capital for each selected structural positive candidate, compare against half cash.
    for k in ('trend-asym__calendar-base','trend-asym__calendar-trend-base','trend-asym__calendar-vol','trend-asym__calendar-timing','calendar__calendar-vol'):
        for second in ('carry','cash'):
            name='half-'+k+'+'+second;R[name]={};Y[name]={}
            for cost in ('40bp','80bp'):
                R[name][cost]={};Y[name][cost]={}
                for p in W:
                    d=Y[k][cost][p];c=Y['carry'][cost][p] if second=='carry' else np.zeros_like(d)
                    a=np.r_[1.,np.cumprod(1+d)];b0=np.r_[1.,np.cumprod(1+c)];z=(a+b0)/2;y=z[1:]/z[:-1]-1
                    R[name][cost][p]={**stats(y,X[p]),'directional_contribution':float((a[-1]-1)/2),'carry_contribution':float((b0[-1]-1)/2),'entries':R[k][cost][p]['entries']+(R['carry'][cost][p]['entries'] if second=='carry' else 0),'positive_weeks':float(np.mean([np.prod(1+y[i:i+7])>1 for i in range(0,len(y),7)]))};Y[name][cost][p]=y
    N=len(R);ci={};rc={}
    for k,v in R.items():
        for p,m in v['80bp'].items():
            h=m['hac30'];m['batch_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
            # Known historical search count floor is deliberately not asserted as complete.
            m['p_1404_floor']=min(1.,1404*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
            ci.setdefault(k,{})[p]=boot(Y[k]['80bp'][p],X[p])
    for p in W:rc[p]=reality(np.array([v['80bp'][p] for v in Y.values()]),X[p])
    positive=[k for k,v in R.items() if all(v['80bp'][p]['cagr']>0 and v['80bp'][p]['alpha']>0 for p in W)]
    passes=[k for k in positive if all(R[k]['80bp'][p]['p_1404_floor'] is not None and R[k]['80bp'][p]['p_1404_floor']<.05 and ci[k][p]['30'][0]>0 for p in W)]
    out={'note':'Retrospective positive-evidence selection, 29 combinations, structural daily regime + actual archived perpetual funding and hourly next-open proxy. Calendar and trend-asymmetry long, optional calendar or calendar+trend short. Volatility cap and optional 4h confirmation with 12h deadline; no forecast at execution. Carry uses earlier daily drift cap; 50/50 initial sleeves no rebalance. 40/80bp per leg, historical missing spot day exclusion with pre-gap flatten, no actual collateral or fills, reused history, 1404 trial correction floor not complete. No deployment.','count':N,'windows':W,'positive':positive,'passes':passes,'reality':rc,'bootstrap':ci,'results':R}
    (ROOT/'positive_component_hybrid_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'count':N,'positive':positive,'passes':passes,'reality':rc},indent=2))
if __name__=='__main__':main()
