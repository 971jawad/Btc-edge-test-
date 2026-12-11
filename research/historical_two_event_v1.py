"""Fixed two-event simultaneous overlay test. No search, no tuning.
Half-weight each component, net actual changes using original adaptive simulator.
"""
import numpy as np, json, pathlib, inspect
import historical_2017_2022_v1 as hist
import allweather_adaptive_v1 as ad
import interrupted_replay as ir
from allweather_components_v1 import features,ci_delta,regime_stats
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,stamp
ROOT=pathlib.Path(__file__).resolve().parent
def result(y,x,base,reg):
    return {**stats(y,x),'total_return':float(np.prod(1+y)-1),'incremental_total_return':float(np.prod(1+y)-np.prod(1+base)),'incremental_ci':ci_delta(y,base),'regimes':regime_stats(y,x,reg,base),'positive_weeks':float(np.mean([np.prod(1+y[j:j+7])>1 for j in range(0,len(y),7)]))}
def test(b,fr,C,S,g,windows,sim,present=None,dayok=None):
    t=b[:,0].astype(int);out={}
    for p,l,r in windows:
        s,e=np.searchsorted(t,[stamp(l),stamp(r)]);n=(e-s)//24
        good=np.ones(n,bool) if present is None else dayok[s//24:e//24].copy() & present[s+24:e+24:24]
        cuts=np.flatnonzero(np.diff(np.r_[False,good,False].astype(int)));X=np.zeros(n)
        for a,z in zip(cuts[::2],cuts[1::2]):
            u,w=s+24*a,s+24*z;X[a:z]=np.prod((b[u+1:w+1,1]/b[u:w,1]).reshape(-1,24),1)-1
        out[p]={'excluded_days':int((~good).sum())}
        for fee in (.004,.008):
            cost=str(round(fee*10000))+'bp';R={}
            for core in ('base','vol','trend-short','cash'):
                lib=[(core,'none','any',0.,8,'full'),(core,'pullback','range',.125,24,'full'),(core,'shock-reversal','range',.125,24,'trim'),(core,'displacement','range',.125,24,'trim')]
                combos={'baseline':(0,0),'pullback-half':(1,0),'shock-half':(0,2),'displacement-half':(0,3),'pullback+shock':(1,2),'pullback+displacement':(1,3),'shock+displacement':(2,3)}
                base=None
                for k,(a0,z0) in combos.items():
                    y=np.zeros(n);changes=overlay=0
                    for a,z in zip(cuts[::2],cuts[1::2]):
                        u,w=s+24*a,s+24*z
                        plan=np.repeat(np.array([[a0],[z0]]),z-a,axis=1)
                        yy,m=sim(b,fr,C[core],S,g,lib,plan,u,u,w,fee,'blend')
                        y[a:z]=yy;changes+=m['changes'];overlay+=m['overlay_changes']
                    if base is None:base=y.copy()
                    R[core+'-'+k]={**result(y,X,base,g[s:e:24]),'changes':changes,'overlay_changes':overlay}
            out[p][cost]=R
        print(p,flush=True)
    return out
def main():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==3600)
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t]);C=hist.core(b);S,g,v=features(b,fr);S['none']=np.zeros(len(b),int)
    W=[('2020H2-2022','2020-07-01','2023-01-01'),('2023-24','2023-01-08','2024-12-25'),('2025-26','2025-01-08','2026-12-01'),('November','2026-11-01','2026-12-01')]
    for _,l,r in W:
        ev=sorted(k for k in rates if stamp(l)<=k<stamp(r));assert ev and ev[0]-stamp(l)<=86400 and stamp(r)-ev[-1]<=86400 and max(np.diff(ev))<=86400
    f=test(b,fr,C,S,g,W,ad.simulate)
    rows,_=hist.spotdata();code=inspect.getsource(hist.spot);code=code[:code.index('    out={}')]+ '    return b,C,S,g,v,present,dayok\n'
    code=code.replace('def spot():','def setup():').replace('    rows,manifest=spotdata()','    rows=SPOT_ROWS')
    ns=dict(vars(hist));ns['SPOT_ROWS']=rows;exec(code,ns);b,C,S,g,v,present,dayok=ns['setup']()
    code=inspect.getsource(ad.simulate).replace('def simulate(','def spot_sim(').replace('f=q*o[i]*fr[i]','f=max(0.,-q)*o[i]*(.0003/24)')
    ns=dict(vars(ad));exec(code,ns)
    spot=test(b,np.zeros(len(b)),C,S,g,[('2017partial-2019','2017-08-26','2020-01-01'),('2017partial-2022','2017-08-26','2023-01-01')],ns['spot_sim'],present,dayok)
    out={'note':'28 fixed policies per window: four structural contexts x seven combinations. Original adaptive execution, constant two-component plans, half weight per leg (6.25% nominal each), 24h persistence, range filter. Matched one-component half-size controls; no parameter search. Actual archived futures funding; earlier spot proxy with modeled adverse short financing and retrospective gap resets. Reused history, no untouched holdout or actual fills; no deployment. Cash trim signals necessarily inactive.','futures':f,'spot':spot}
    (ROOT/'historical_two_event_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
