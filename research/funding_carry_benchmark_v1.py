"""Independent funding carry benchmark: no mandatory positive basis trigger.
Equal BTC spot long/perp short, no reverse spot borrowing. Research only.
"""
import numpy as np, math,json,pathlib
import interrupted_replay as ir
from cross_market_intraday_v1 import acquire
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
def main():
    b=np.array([r for r in ir.load() if r[0]<stamp('2026-12-01')]);t=b[:,0].astype(int);assert np.all(np.diff(t)==3600)
    spot=acquire();present=np.array([int(x) in spot for x in t]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in t]);dayok=present.reshape(-1,24).all(1)
    rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);ev=sorted(x for x in rates if t[0]<=x<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    p=sp[:,0];f=b[:,1];bs=b[:,4]/sp[:,3]-1
    prefix=np.r_[0.,np.cumsum(fr)];idx=np.arange(len(t));roll={n:prefix[idx]-prefix[np.maximum(0,idx-n)] for n in (72,168,720)}
    W={k:(int(np.searchsorted(t,stamp(l))),int(np.searchsorted(t,stamp(r)))) for k,(l,r) in {'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-11-30')}.items()}
    def sim(s,e,mode,cadence,fee,reset):
        cash=1.;q=0.;R=[];fund=bp=fees=turn=0.;entries=changes=active=0;peak=1.;bound=0.
        for i in range(s,e):
            if not dayok[i//24]:
                assert q==0;R.append(0.);continue
            pre=cash+q*(p[i]-f[i]);credit=q*f[i]*fr[i];cash+=credit;fund+=credit
            forced=i==e-1 or i%24==23 and (i//24+1>=len(dayok) or not dayok[i//24+1] or reset)
            target=None
            if forced:target=0
            elif i%cadence==0:
                # Entry and exit on past settled funding only. Always-on baseline ignores forecasts.
                want=mode=='always' or roll[int(mode)][i]>0
                target=int(want)
            if target is not None and ((target and q==0) or (not target and q!=0)):
                q1=.25*(cash+q*(p[i]-f[i]))/max(p[i],f[i]) if target else 0.
                delta=q1-q;cost=abs(delta)*(p[i]+f[i])*fee
                cash-=delta*(p[i]-f[i])+cost;fees+=cost;turn+=abs(delta)*(p[i]+f[i])/pre;entries+=int(q1>0);changes+=1;q=q1
            hi=cash+q*(sp[i,1]-b[i,3]);lo=cash+q*(sp[i,2]-b[i,2]);peak=max(peak,pre,hi);bound=max(bound,1-lo/peak)
            if q:
                assert present[i+1];mark=cash+q*(p[i+1]-f[i+1]);bp+=q*((p[i+1]-p[i])-(f[i+1]-f[i]));active+=1
            else:mark=cash
            R.append(mark/pre-1)
        y=np.prod(1+np.array(R).reshape(-1,24),axis=1)-1
        assert abs((np.prod(1+y)-1)-(fund+bp-fees))<1e-8,'cash attribution'
        return y,{'entries':entries,'changes':changes,'turnover':turn,'funding_received':fund,'basis_pnl':bp,'fees':fees,'intrahour_dd_upper':bound,'active_fraction':active/(e-s),'missing_days':int((~dayok[s//24:e//24]).sum()),'positive_weeks':float(np.mean([np.prod(1+y[i:i+7])>1 for i in range(0,len(y),7)]))}
    R={};Y={};diagnostic={}
    for k,(s,e) in W.items():
        z=bs[s:e][present[s:e]];rr=np.array([rates[x] for x in ev if t[s]<=x<t[e]])
        diagnostic[k]={'basis_percentiles':list(map(float,np.quantile(z,[.01,.5,.99]))),'basis_over_10bp':int(np.sum(z>.001)),'basis_over_30bp':int(np.sum(z>.003)),'funding_events':len(rr),'mean_settled_funding':float(rr.mean()),'positive_funding_fraction':float(np.mean(rr>0))}
    for mode in ('always','72','168','720'):
        for cadence in (4,24):
            for reset in (False,True):
                name=f'{mode}-{cadence}h-'+('daily-flat' if reset else 'persistent');R[name]={};Y[name]={}
                for fee in (0.,.004,.008):
                    cost=str(round(fee*10000))+'bp';R[name][cost]={}
                    for k,(s,e) in W.items():
                        y,m=sim(s,e,mode,cadence,fee,reset);x=np.prod((f[s+1:e+1]/f[s:e]).reshape(-1,24),axis=1)-1
                        R[name][cost][k]={**stats(y,x),**m}
                        if fee==.008:Y[name][k]=y
    N=len(R);ci={};rc={}
    for n,v in R.items():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    for k,(s,e) in W.items():
        x=np.prod((f[s+1:e+1]/f[s:e]).reshape(-1,24),axis=1)-1
        rc[k]=reality(np.array([v[k] for v in Y.values()]),x)
        for n in R:ci.setdefault(n,{})[k]=boot(Y[n][k],x)
    passes=[n for n,v in R.items() if all(v['80bp'][k]['cagr']>0 and v['80bp'][k]['alpha']>0 and v['80bp'][k]['batch_p'] is not None and v['80bp'][k]['batch_p']<.05 and ci[n][k]['30'][0]>0 for k in W)]
    out={'note':'16 configs including duplicate always-on cadence controls counted conservatively; 25% entry notional per leg, equal BTC units, 0/40/80bp per instrument per side, settled funding at traded open mark proxy. Retrospectively flatten ahead of missing spot days; these gaps excluded and no fake prices used for positions. Cash attribution asserted, no collateral segregation/liquidation/real simultaneous fills; no untouched holdout or project-level multiplicity. Passes represent statistical screen only, no deployment; long-term carry distinct from intraday income.','count':N,'hours':len(t),'missing_spot_hours':int((~present).sum()),'diagnostics':diagnostic,'passes':passes,'reality':rc,'bootstrap':ci,'results':R}
    (ROOT/'funding_carry_benchmark_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'diagnostics':diagnostic,'passes':passes,'reality':rc,'leaders':{n:{k:{z:m[z] for z in ('cagr','alpha','entries','funding_received','basis_pnl','fees','max_dd','hac30','batch_p')} for k,m in v['80bp'].items()} for n,v in R.items() if n.endswith('persistent')}},indent=2,allow_nan=False))
if __name__=='__main__':main()
