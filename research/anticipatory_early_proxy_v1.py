"""Earlier historical check of the exact noon margin mechanism.
Cross-venue spot price proxy, not executable perpetual returns.
No changes to earlier strategy files or frozen protocols.
"""
import numpy as np, json, pathlib, inspect, datetime as dt
import historical_2017_2022_v1 as hist
from anticipatory_transition_v1 import roll
from mechanism_discovery_v1 import stats,stamp
from allweather_components_v1 import ci_delta
ROOT=pathlib.Path(__file__).resolve().parent
def main():
    rows,manifest=hist.spotdata()
    code=inspect.getsource(hist.spot);code=code[:code.index('    out={}')]+ '    return b,C,S,g,v,present,dayok\n'
    code=code.replace('def spot():','def setup():').replace('    rows,manifest=spotdata()','    rows=SPOT_ROWS')
    ns=dict(vars(hist));ns['SPOT_ROWS']=rows;exec(code,ns)
    b,C,S,g,v,present,dayok=ns['setup']();t=b[:,0].astype(int);o,h,l,c=b[:,1:5].T
    # Match the original historical proxy's prior-day Bitstamp core.
    db=np.array(json.loads((ROOT.parent/'state.json').read_text())['bars']);dtm=db[:,0].astype(int);D=db[:,4]
    assert np.all(np.diff(dtm)==86400)
    r=np.r_[0.,np.diff(np.log(D))];j=np.searchsorted(dtm,t-t%86400)-1;assert np.all(dtm[j]==t-t%86400-86400)
    # Normalize Binance intraday returns to preceding Bitstamp close. Avoid assuming USD==USDT.
    daystart=np.arange(len(t))//24*24;hr=np.arange(len(t))%24;pc=np.r_[c[0],c[:-1]]
    prior=c[np.maximum(daystart-1,0)];pc=D[j]*pc/prior
    rp=np.log(pc/D[j]);up=roll(np.maximum(r,0)**2,29)[j]*29+np.maximum(rp,0.)**2;dn=roll(np.minimum(r,0)**2,29)[j]*29+np.minimum(rp,0.)**2
    ma=(roll(D,179)[j]*179+pc)/180
    cal=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).year%4==2 for x in t])
    base=np.where(cal,-.25,np.where((pc>ma)&(up>1.5*dn),.5,0.))
    P={'base':base,'vol':base*np.where(np.sqrt((up+dn)/30)>.04,.5,1.)}
    good=np.r_[False,present[:-1]] & present[np.maximum(daystart-1,0)]
    margin=(abs(pc/ma-1)>.003)&(abs(up-1.5*dn)/np.maximum(up+dn,1e-10)>.10)
    specs=[(k,scope,frac) for k in ('base','vol') for scope,frac in [('baseline',0.),('all',1.),('add',1.),('trim',1.),('all',.5)]]
    out={}
    for label,l0,r0 in [('early','2017-08-26','2020-01-01'),('full','2017-08-26','2023-01-01'),('2020-22','2020-01-01','2023-01-01')]:
        s,e=np.searchsorted(t,[stamp(l0),stamp(r0)]);n=(e-s)//24
        valid=dayok[s//24:e//24].copy() & present[s+24:e+24:24]
        cuts=np.flatnonzero(np.diff(np.r_[False,valid,False].astype(int)));X=np.zeros(n)
        for a,z in zip(cuts[::2],cuts[1::2]):
            u,w=s+24*a,s+24*z;X[a:z]=np.prod((o[u+1:w+1]/o[u:w]).reshape(-1,24),1)-1
        out[label]={'excluded_days':int((~valid).sum())}
        for fee in (.004,.008):
            R={};Y={}
            for k,scope,frac in specs:
                y=np.zeros(n);events=confirmed=0
                for a,z in zip(cuts[::2],cuts[1::2]):
                    u,w=s+24*a,s+24*z;cash=1.;q=0.;last=99.;daily=1.
                    for i in range(u,w):
                        pre=cash+q*o[i];cash-=max(0.,-q)*o[i]*(.0003/24);eq=cash+q*o[i];target=last
                        if hr[i]==0:daily=pre;target=C[k][i]
                        elif hr[i]==12 and scope!='baseline' and good[i] and margin[i] and P[k][i]!=C[k][i]:
                            p0=P[k][i];old=C[k][i];allow=scope=='all' or (p0*old>=0 and ((scope=='trim' and abs(p0)<abs(old)) or (scope=='add' and abs(p0)>abs(old))))
                            if allow:
                                target=old+frac*(p0-old);events+=1;confirmed+=int(p0==C[k][i+12])
                        if target!=last:
                            q1=target*eq/o[i];delta=q1-q;cash-=delta*o[i]+abs(delta)*o[i]*fee;q=q1;last=target
                        mark=cash+q*o[i+1]
                        if i==w-1:mark-=abs(q)*o[i+1]*fee
                        if hr[i]==23:y[(i-s)//24]=mark/daily-1
                key=k+'|'+scope+'|'+str(frac);Y[key]=y;base_y=Y[k+'|baseline|0.0']
                R[key]={**stats(y,X),'total_return':float(np.prod(1+y)-1),'incremental_total_return':float(np.prod(1+y)-np.prod(1+base_y)),'early_changes':events,'confirmed_changes':confirmed,'incremental_ci':ci_delta(y,base_y)}
            out[label][str(round(fee*10000))+'bp']=R
    z={'note':'Prior-day Bitstamp structural core; provisional daily close uses Binance spot same-day return anchored to prior Bitstamp close. Noon original 0.3% trend and 0.10 asymmetry margin, same two cost cases, independent gap segments with terminal liquidation. Synthetic adverse short financing 3bp/day. Earlier spot proxy is not exact futures execution, historical gap exclusions retrospective, no prospective proof. Fixed 10 policies, no retuning.','results':out}
    (ROOT/'anticipatory_early_proxy_v1.json').write_text(json.dumps(z,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
