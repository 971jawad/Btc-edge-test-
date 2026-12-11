"""Historical 4h entry timing extension on pre-futures spot proxy.
Exact prior policy with adverse short financing and explicit data-gap resets.
"""
import numpy as np,json,pathlib,inspect
import historical_2017_2022_v1 as hist
import positive_component_hybrid_v1 as pos
from mechanism_discovery_v1 import stats,stamp,boot
from allweather_components_v1 import ci_delta
ROOT=pathlib.Path(__file__).resolve().parent
def main():
    rows,manifest=hist.spotdata()
    code=inspect.getsource(hist.spot);code=code[:code.index('    out={}')]+ '    return b,C,S,g,v,present,dayok\n'
    code=code.replace('def spot():','def setup():').replace('    rows,manifest=spotdata()','    rows=SPOT_ROWS')
    ns=dict(vars(hist));ns['SPOT_ROWS']=rows;exec(code,ns)
    b,C,S,g,v,present,dayok=ns['setup']();t=b[:,0].astype(int)
    # Exact structural context from the earlier spot proxy. Four-hour price impulse
    # uses only the two completed close endpoints and requires all intermediate bars.
    imp=np.zeros(len(t));imp[5:]=b[4:-1,4]/b[:-5,4]-1
    valid=np.zeros(len(t),bool)
    valid[5:]=np.lib.stride_tricks.sliding_window_view(present,5)[:-1].all(1)
    imp[~valid]=0.
    src=inspect.getsource(pos.sim).replace('def sim(','def spot_sim(').replace('f=q*o[i]*fr[i]','f=max(0.,-q)*o[i]*(.0003/24)')
    ns=dict(vars(pos));exec(src,ns);sim=ns['spot_sim']
    out={}
    for p,l,r in [('2017partial-2019','2017-08-26','2020-01-01'),('2017partial-2022','2017-08-26','2023-01-01'),('2018','2018-01-01','2019-01-01'),('2022','2022-01-01','2023-01-01')]:
        s,e=np.searchsorted(t,[stamp(l),stamp(r)]);n=(e-s)//24
        good=dayok[s//24:e//24].copy() & present[s+24:e+24:24]
        cuts=np.flatnonzero(np.diff(np.r_[False,good,False].astype(int)));x=np.zeros(n);out[p]={'excluded_days':int((~good).sum())}
        for fee in (.004,.008):
            cost=str(round(fee*10000))+'bp';R={};Y={}
            for core in ('base','trend-short','vol'):
                for policy in ('base','timing'):
                    key=core+'-'+policy;y=np.zeros(n);changes=entries=0
                    for a,z in zip(cuts[::2],cuts[1::2]):
                        u,w=s+24*a,s+24*z
                        z0,m=sim(b,np.zeros(len(b)),C[core],np.zeros(len(b)),imp,u,w,fee,policy);y[a:z]=z0
                        x[a:z]=np.prod((b[u+1:w+1,1]/b[u:w,1]).reshape(-1,24),1)-1
                        changes+=m['changes'];entries+=m['entries']
                    Y[key]=y;R[key]={**stats(y,x),'total_return':float(np.prod(1+y)-1),'changes':changes,'entries':entries,'alpha_ci':boot(y,x)}
                a=Y[core+'-timing'];z=Y[core+'-base'];R[core+'-timing']['incremental_return']=float(np.prod(1+a)-np.prod(1+z));R[core+'-timing']['incremental_ci']=ci_delta(a,z)
            out[p][cost]=R
    z={'note':'Spot proxy only, prior-day Bitstamp context, 3bp/day adverse short financing, 40/80bp per side; missing days removed and segments independently restarted with prior-gap liquidation. Exact original entry confirmation and 12h deadline; vol+timing is an additional combination, not original frozen strategy. Historical reuse, no deployment.','results':out}
    (ROOT/'historical_timing_spot_v1.json').write_text(json.dumps(z,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
