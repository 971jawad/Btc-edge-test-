"""Conditional path discovery, separate frozen-independent retrospective study.
5m execution, hourly decisions; two conditional empirical discovery engines.
Labels use future bars ONLY for training after maturity/embargo and for scoring trades.
"""
import numpy as np, math, json, pathlib, datetime as dt
import fine_session_discovery_v1 as fs
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
DAY=288
def signbin(x,k):return np.where(x>k,2,np.where(x< -k,0,1))
def lag(x,k):
    a=np.zeros_like(x);a[k:]=x[:-k];return a
def features(a):
    # Each candidate index is the next hour's open; all inputs end at i-1.
    c=a[:,3];o,h,l=a[:,:3].T;v=a[:,5];flow=(2*a[:,6]-v)/np.maximum(v,1)
    log=np.log(c);r=np.r_[0.,np.diff(log)]
    rr1=log-lag(log,12);rr4=log-lag(log,48)
    vr=np.sqrt(np.maximum(fs.roll(r*r,288),1e-12));slow=np.sqrt(np.maximum(fs.roll(r*r,288*30),1e-12))
    z1=rr1/np.maximum(vr*np.sqrt(12),.001);z4=rr4/np.maximum(vr*np.sqrt(48),.001)
    # Last completed hour and previous hour sequence, no use of current open in features.
    high=h.reshape(-1,12).max(1);low=l.reshape(-1,12).min(1);op=o[::12];cl=c[11::12]
    span=np.maximum(high-low,1e-8);loc=(cl-low)/span;body=(cl-op)/span
    morphology=np.where((loc>.7)&(body>.4),2,np.where((loc<.3)&(body<-.4),0,1))
    rejection=np.where((loc>.7)&((np.minimum(op,cl)-low)/span>.4),2,np.where((loc<.3)&((high-np.maximum(op,cl))/span>.4),0,1))
    prev=lag(morphology,1)
    hourflow=fs.roll(flow,12)[11::12]
    dayc=c[DAY-1::DAY];daytrend=np.sign(dayc-fs.roll(dayc,30));daytrend[:29]=0
    dayret=dayc/np.maximum(lag(dayc,7),1)-1
    # Previous day trend and previous 4h direction define top-down context.
    idx=np.arange(12,len(c),12);j=idx-1;hh=j//12;day=idx//DAY
    tr=daytrend[np.maximum(day-1,0)];tr7=np.sign(dayret[np.maximum(day-1,0)])
    regime=np.where(tr==tr7,tr,0).astype(int)+1
    volatility=np.where(vr[j]/slow[j]>1.4,2,np.where(vr[j]/slow[j]<.75,0,1))
    session=(idx%DAY)//96
    shock=signbin(z1[j],1.5);slowshock=signbin(z4[j],1.5)
    delta=signbin(hourflow[hh],.08)
    # Top-down and bottom-up representations plus single-component ablations.
    features={
     'bottom':(morphology[hh]*27+prev[hh]*9+rejection[hh]*3+delta).astype(int),
     'top':(regime*27+volatility*9+session*3+slowshock).astype(int),
     'sequence':(morphology[hh]*9+prev[hh]*3+rejection[hh]).astype(int),
     'flow':(shock*3+delta).astype(int),
     'shock':(shock*3+slowshock).astype(int)}
    eligible=(idx>=31*DAY)&(idx%DAY<=DAY-48)
    return idx[eligible],{k:x[eligible] for k,x in features.items()},(regime[eligible]-1),volatility[eligible]
def outcomes(a,idx,fr,hold,mode,d):
    o,h,l,c=a[:,:4].T
    n=len(idx);end=np.minimum(idx+hold,(idx//DAY+1)*DAY-1);p=o[idx];px=o[end].copy()
    typ=np.zeros(n,int)
    if mode=='barrier':
        # Stop first if both touched in same five-minute bar. Adverse opening gaps.
        stop=p*(1-d*.012);take=p*(1+d*.035)
        for k in range(hold):
            j=idx+k;active=(j<end)&(typ==0);j=np.minimum(j,len(o)-1)
            hs=(l[j]<=stop) if d>0 else (h[j]>=stop)
            ht=(h[j]>=take) if d>0 else (l[j]<=take)
            s=active&hs;z=active&~hs&ht
            px[s]=np.minimum(o[j[s]],stop[s]) if d>0 else np.maximum(o[j[s]],stop[s])
            px[z]=take[z];end[s|z]=j[s|z];typ[s]=-1;typ[z]=1
    fsum=np.r_[0.,np.cumsum(fr*o)]
    fund=d*(fsum[end+1]-fsum[idx+1])/p
    gross=d*(px/p-1);ratio=px/p
    return {'end':end,'gross':gross,'ratio':ratio,'fund':fund,'type':typ,'net':gross-.008*(1+ratio)-fund}
def conditional(z,ids,values,nstate):
    # Shrink state estimate toward unconditional mean with 40 pseudo observations.
    n=np.bincount(z[ids],minlength=nstate);s=np.bincount(z[ids],weights=values[ids],minlength=nstate)
    sq=np.bincount(z[ids],weights=values[ids]**2,minlength=nstate)
    base=values[ids].mean();mu=(s+40*base)/(n+40)
    var=np.maximum((sq+40*np.mean(values[ids]**2))/(n+40)-mu**2,1e-8)
    return mu,np.sqrt(var/(n+40)),n
def forecasts(idx,F,labels,days):
    dates=np.array([dt.datetime.fromtimestamp(int(t),dt.timezone.utc).strftime('%Y-%m') for t in days])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,len(days)]
    names=list(F)+['combined'];pred={k:np.full((len(idx),2),-np.inf) for k in names};unc={k:np.full((len(idx),2),np.inf) for k in names};support={k:np.zeros((len(idx),2),int) for k in names}
    for l,e in zip(cuts,cuts[1:]):
        if days[l]<stamp('2022-01-01'):continue
        # 2-year training; seven days + complete outcome horizon embargo.
        ids=np.flatnonzero((idx//DAY>=max(31,l-7-730))&(idx//DAY<l-7))
        test=np.flatnonzero((idx//DAY>=l)&(idx//DAY<e))
        if len(ids)<2000:continue
        for k,z in F.items():
            for col,L in enumerate(labels):
                mu,se,n=conditional(z,ids,L['net'],int(z.max())+1)
                pred[k][test,col]=mu[z[test]];unc[k][test,col]=se[z[test]];support[k][test,col]=n[z[test]]
        # Two independently estimated values, conservative uncertainty bound; no learned OOS blend.
        pred['combined'][test]=(pred['top'][test]+pred['bottom'][test])/2
        unc['combined'][test]=np.maximum(unc['top'][test],unc['bottom'][test])
        support['combined'][test]=np.minimum(support['top'][test],support['bottom'][test])
    return pred,unc,support
def replay(a,idx,labels,pred,unc,support,side,threshold,fee,s,e,reg,gate):
    o,h,l,c=a[:,:4].T;y=np.zeros(e-s);n=0;peak=eq=1.;dd=0.;prev=-1;gross=[];net=[];ls=[0,0];tp=sl=0;dayeq=1.;lastday=-1;dailycnt=np.zeros(e-s,int)
    for k in np.flatnonzero((idx//DAY>=s)&(idx//DAY<e)):
        i=idx[k]
        if i<=prev:continue
        scores=pred[k]-threshold*unc[k];scores=np.where(support[k]>=60,scores,-np.inf)
        if side=='long':scores[1]=-np.inf
        if side=='short':scores[0]=-np.inf
        if gate:
            if reg[k]!=1:scores[0]=-np.inf
            if reg[k]!=-1:scores[1]=-np.inf
        col=int(np.argmax(scores))
        if not scores[col]>0:continue
        L=labels[col];end=int(L['end'][k]);p=o[i];d=1 if col==0 else -1
        r=.25*(L['gross'][k]-fee*(1+L['ratio'][k])-L['fund'][k])
        # Conservative full-bar extrema bound, including possible post-exit path.
        best=max(0.,np.max(h[i:end+1])/p-1) if d>0 else max(0.,1-np.min(l[i:end+1])/p)
        worst=min(0.,np.min(l[i:end+1])/p-1) if d>0 else min(0.,1-np.max(h[i:end+1])/p)
        peak=max(peak,eq*(1+.25*best));dd=max(dd,1-eq*(1+.25*(worst-fee-abs(L['fund'][k])))/peak)
        day=i//DAY
        if day!=lastday:lastday=day;dayeq=eq
        eq*=1+r;peak=max(peak,eq);dd=max(dd,1-eq/peak);y[day-s]=eq/dayeq-1;dailycnt[day-s]+=1
        prev=end;n+=1;gross.append(L['gross'][k]);net.append(r);ls[col]+=1;tp+=L['type'][k]==1;sl+=L['type'][k]==-1
    return y,{'entries':n,'long_entries':ls[0],'short_entries':ls[1],'tp':int(tp),'sl':int(sl),'mean_gross_notional':float(np.mean(gross)) if n else None,'mean_net_account':float(np.mean(net)) if n else None,'win_rate':float(np.mean(np.array(net)>0)) if n else None,'intraday_dd_upper':float(dd),'positive_weeks':float(np.mean([np.prod(1+y[i:i+7])>1 for i in range(0,len(y),7)]))}
def main():
    t,a,valid,manifest=fs.acquire();assert valid.all(),'strict no gaps in this experiment'
    rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);days=t[::DAY]
    idx,F,reg,vol=features(a);bench=a[DAY-1::DAY,3]/a[::DAY,0]-1
    W={k:(int(np.searchsorted(days,stamp(l))),int(np.searchsorted(days,stamp(r)))) for k,(l,r) in {'dev':('2022-01-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}.items()}
    ev=sorted(x for x in rates if stamp('2020-01-01')<=x<stamp(fs.END));assert ev and ev[0]-t[0]<=86400 and stamp(fs.END)-ev[-1]<=86400 and max(np.diff(ev))<=86400
    results={};vectors={};diagnostic={}
    for hold in (48,96):
        for mode in ('time','barrier'):
            L=[outcomes(a,idx,fr,hold,mode,d) for d in (1,-1)]
            pred,se,n=forecasts(idx,F,L,days)
            for name in pred:
                diagnostic[f'{hold}-{mode}-{name}']={}
                for p,(s,e) in W.items():
                    ids=(idx//DAY>=s)&(idx//DAY<e)
                    v=np.where(n[name][ids]>=60,pred[name][ids],-np.inf)
                    diagnostic[f'{hold}-{mode}-{name}'][p]={'positive_forecasts':int(np.sum(v>0)),'max_supported_forecast':float(np.max(v)) if np.isfinite(v).any() else None}
                for side in ('long','short','both'):
                    for z in (0.,1.):
                        for gate in (False,True):
                            key=f'{hold*5//60}h-{mode}-{name}-{side}-z{z:g}'+('-trend' if gate else '')
                            results[key]={};vectors[key]={}
                            for fee in (.004,.008):
                                cost=str(int(fee*10000))+'bp';results[key][cost]={}
                                for p,(s,e) in W.items():
                                    y,m=replay(a,idx,L,pred[name],se[name],n[name],side,z,fee,s,e,reg,gate)
                                    results[key][cost][p]={**stats(y,bench[s:e]),**m}
                                    if fee==.008:vectors[key][p]=y
            print('completed',hold,mode,flush=True)
    N=len(results);rc={};ci={}
    for v in results.values():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_bonferroni_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    short=sorted([k for k in results if results[k]['80bp']['dev']['entries']>=20 and results[k]['80bp']['dev']['cagr']>0 and (results[k]['80bp']['dev']['hac30'] or 0)>0],key=lambda k:results[k]['80bp']['dev']['hac30'],reverse=True)[:8]
    for p,(s,e) in W.items():
        Y=np.array([v[p] for v in vectors.values()]);rc[p]=reality(Y,bench[s:e])
        for k in short:ci.setdefault(k,{})[p]=boot(vectors[k][p],bench[s:e])
    passes=[k for k in short if all(results[k]['80bp'][p]['entries']>=30 and results[k]['80bp'][p]['cagr']>0 and results[k]['80bp'][p]['alpha']>0 and results[k]['80bp'][p]['batch_bonferroni_p'] is not None and results[k]['80bp'][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    out={'note':'288? count computed below. Six feature engines, 4h/8h holding, time vs 1.2% stop/3.5% target, separate directions, confidence and trend gates. Empirical conditional net payoffs, 40 pseudo-observations shrinkage, >=60 state observations, monthly refit trailing 730 days with 7d embargo. Both cost scenarios use same double-cost-selected signals. Hourly next-open proxy, 25% notional, actual funding rate with traded open mark, intraday flat. Reused historical data, not untouched OOS; no orderbook, full project multiplicity, or Kelly. Heuristic uncertainty not formal confidence due overlapping training events. No deployment.', 'count':N,'bars':int(valid.sum()),'event_count':len(idx),'windows':W,'diagnostics':diagnostic,'shortlist':short,'reality':rc,'bootstrap':ci,'passes':passes,'results':results}
    out['note']=out['note'].replace('288? count computed below.',str(N)+' configurations.')
    (ROOT/'path_discovery_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k not in ('results','diagnostics')}
    summary['leaders']=[{'name':k,'metrics':results[k]['80bp']} for k in sorted([k for k in results if results[k]['80bp']['recent']['entries']>=10],key=lambda k:results[k]['80bp']['recent']['alpha'],reverse=True)[:8]]
    summary['active_by_engine']={k:{p:max([v['80bp'][p]['entries'] for n,v in results.items() if '-'+k+'-' in n],default=0) for p in W} for k in ('bottom','top','combined','sequence','flow','shock')}
    summary['positive_all']=[k for k,v in results.items() if all(v['80bp'][p]['cagr']>0 and v['80bp'][p]['alpha']>0 and v['80bp'][p]['entries']>=20 for p in W)]
    (ROOT/'path_discovery_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps(summary,indent=2,allow_nan=False))
if __name__=='__main__':main()
