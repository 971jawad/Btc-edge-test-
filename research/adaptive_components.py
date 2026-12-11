"""Causal top-down regime and bottom-up component selection, two fixed engines.
All choices use only matured historical candidate returns, trailing 365d, 7d embargo.
Hourly inputs; decisions every 24h or 4h; fee stress and actual funding archive.
"""
import math, json, pathlib, datetime as dt
import numpy as np
import interrupted_replay as ir
from intraday_funding_audit import funding
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def stamp(s):return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())
def main():
    b=ir.load();rates,months=funding()
    a=np.asarray(b);t=a[:,0].astype('int64');o=a[:,1];c=a[:,4];v=a[:,5];flow=2*a[:,6]-v
    assert np.all(np.diff(t)==H)
    n=len(t)-1; idx=np.arange(n); prev=np.maximum(idx-1,0)
    def roll(x,L):
        s=np.r_[0.,np.cumsum(x)];return (s[prev+1]-s[np.maximum(prev+1-L,0)])/L
    def mom(L):
        return np.sign(c[prev]/c[np.maximum(prev-L,0)]-1)
    trend=np.sign(c[prev]-roll(c,2160));m7=mom(168);m30=mom(720);m1=mom(24);m4=mom(4)
    f24=np.sign(roll(flow,24));f72=np.sign(roll(flow,72));vol=np.sqrt(np.maximum(0,roll(np.diff(np.log(c),prepend=np.log(c[0]))**2,720)))*math.sqrt(24)
    bear=(trend<0)&(m7<0);bull=(trend>0)&(m7>0);reg=np.where(bull,1,np.where(bear,-1,0))
    # Feature group ablations: price trend, higher-horizon confirmation, flow, reversal, volatility sizing.
    raw={'trend':trend,'agreement':np.where(trend==m30,trend,0),'agreement7':np.where((trend==m7)&(m7==m30),trend,0),
         'flow-confirm':np.where((trend==m7)&(m7==f24),trend,0),'flow-reversal':np.where((f24>0)&(f72>0)&(m7<0),1,0),
         'pullback':np.where((trend==m30)&(m1==-trend)&(m4==trend),trend,0)}
    names=[];targets=[]
    for name,x in raw.items():
        for cadence in (24,120,168,4):
            for sized in (False,True):
                w=np.where(x>0,.5,np.where(x<0,-.25,0.))
                if sized:w=w*np.where(vol>.035,.5,1)
                d=np.where(t[:n]%(cadence*H)==0,idx,0);d=np.maximum.accumulate(d)
                y=w[d].copy();y[:2160]=0
                names.append(f'{name}-{cadence}h'+('-vol' if sized else ''));targets.append(y)
    W=np.array(targets);cost=.008
    funding_vec=np.array([rates.get(int(x),0.) for x in t[:n]])
    # Notional return approximation, drift not rebalanced unless target changes.
    def replay(w,fee):
        cash=1.;q=0.;last=0.;ret=np.zeros(n)
        for i,z in enumerate(w):
            e=cash+q*o[i]
            cash-=q*o[i]*funding_vec[i]
            if z!=last:
                q1=z*(cash+q*o[i])/o[i]
                if z>=0 and q1>q:q1=min(q1,q+max(0,cash)/(o[i]*(1+fee)))
                cash-=(q1-q)*o[i]+abs(q1-q)*o[i]*fee;q=q1;last=z
            ret[i]=(cash+q*o[i+1])/e-1
        return ret
    R=np.array([replay(w,cost) for w in W])
    # Top down: use regime-conditioned alpha in trailing sample. Bottom up: component candidate
    # families compete on net alpha, penalized by HAC-like daily block standard error.
    x=o[1:]/o[:-1]-1
    def choose(start,end,regime=None,eligible=None):
        ids=np.arange(start,end)
        if regime is not None:ids=ids[reg[ids]==regime]
        if len(ids)<24*45:return -1
        X=x[ids];Y=R[:,ids];Xc=X-X.mean();den=(Xc**2).sum()
        beta=(Y@Xc)/den if den else np.zeros(len(names))
        z=Y-beta[:,None]*X;mu=z.mean(axis=1)
        # Conservative daily aggregation accounting for dependence within each day.
        bins=(t[ids]//86400);_,inv=np.unique(bins,return_inverse=True)
        sums=np.array([np.bincount(inv,weights=row) for row in z])
        se=sums.std(axis=1,ddof=1)/np.sqrt(sums.shape[1])
        score=mu*24-2.58*se
        if eligible is not None:score=np.where(eligible,score,-np.inf)
        k=int(np.argmax(score))
        return k if score[k]>0 else -1
    # Decisions for selection monthly; no retuning within month. Separate horizons and combined.
    daily=np.array([not ('-4h' in v) for v in names]);intra=~daily
    alloc={k:np.zeros(n) for k in ('bottom-daily','top-daily','bottom-intraday','top-intraday','combined')}
    selections=[]
    start=stamp('2022-01-01');end=stamp('2026-12-01')
    first=np.searchsorted(t,start);last=np.searchsorted(t,end)
    cuts=[i for i in range(first,last) if dt.datetime.fromtimestamp(int(t[i]),dt.timezone.utc).day==1 and t[i]%86400==0]+[last]
    for l,r in zip(cuts,cuts[1:]):
        e=l-168;s=max(2160,e-8760)
        if e<=s:continue
        chosen={}
        for label,allowed in [('daily',daily),('intraday',intra)]:
            k=choose(s,e,eligible=allowed);chosen['bottom-'+label]=names[k] if k>=0 else 'cash'
            if k>=0:alloc['bottom-'+label][l:r]=W[k,l:r]
            for state in (-1,0,1):
                k=choose(s,e,state,allowed);chosen[f'top-{label}-{state}']=names[k] if k>=0 else 'cash'
                if k>=0:
                    z=alloc['top-'+label][l:r];mask=reg[l:r]==state;z[mask]=W[k,l:r][mask]
        selections.append({'month':dt.datetime.fromtimestamp(int(t[l]),dt.timezone.utc).strftime('%Y-%m'),'selected':chosen})
    alloc['combined']=np.mean(list(alloc.values())[:4],axis=0)
    def metrics(y,l,r):
        rows=[{'t':int(t[i]),'ret':float(y[i]),'benchmark':float(x[i]),'trade':0,'target':0.} for i in range(l,r)]
        return ir.metrics(rows)
    splits={'validation':(stamp('2023-01-08'),stamp('2024-12-25')),'retrospective':(stamp('2025-01-08'),end)}
    out={'note':'48 fixed component configurations, monthly causal selection using 365d past performance and 7d embargo. 40/80bp historical next-open fills, archived funding rates (open mark proxy). Past research periods already seen, not untouched. No global multiplicity or prospective deployment. Conservative selection score is not formal significance.','selections':selections,'results':{},'component_results':{}}
    for fee in (.004,.008):
        for k,w in alloc.items():
            y=replay(w,fee);out['results'][k+'-'+str(int(fee*10000))+'bp']={p:metrics(y,np.searchsorted(t,l),np.searchsorted(t,r)) for p,(l,r) in splits.items()}
    for k,y in zip(names,R):
        out['component_results'][k]={p:metrics(y,np.searchsorted(t,l),np.searchsorted(t,r)) for p,(l,r) in splits.items()}
    (ROOT/'adaptive_component_results.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps(out['results'],indent=2,allow_nan=False))
if __name__=='__main__':main()
