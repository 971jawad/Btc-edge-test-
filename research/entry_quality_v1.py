"""Independent entry-quality experiment after fine-session v1.
Limit fills are conservative OHLC proxies, NOT observed queue execution.
Retrospective hypotheses from previously seen periods; paper research only.
"""
import math,json,pathlib
import numpy as np
import fine_session_discovery_v1 as fs
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
DAY=288
def build_outcomes(a,valid,events,fr,offset,exit_mode,penetration):
    o,h,l,c=a[:,:4].T;good=valid.reshape(-1,DAY).all(1)
    entries,dirs,contexts=events;rows=[];eligible=missed=0
    for i,d,g in zip(entries,dirs,contexts):
        i=int(i);d=int(d);g=int(g);day=i//DAY;endday=(day+1)*DAY
        if not good[day] or i+12>=endday:continue
        eligible+=1;start=i;ref=o[i];p=ref
        if offset:
            p=ref*(1-d*offset)
            j=min(i+25,endday-12)
            if j<=i+1:missed+=1;rows.append((i,i,d,g,0.,1.,0.,0.,0.,False));continue
            hit=(l[i+1:j]<=p*(1-penetration)) if d>0 else (h[i+1:j]>=p*(1+penetration))
            ids=np.flatnonzero(hit)
            if not len(ids):missed+=1;rows.append((i,j-1,d,g,0.,1.,0.,0.,0.,False));continue
            start=i+1+int(ids[0])
        end=min(start+96,endday-1);px=o[end]
        if exit_mode=='barrier':
            stop=p*(1-d*.012);take=p*(1+d*.035)
            hs=(l[start:end]<=stop) if d>0 else (h[start:end]>=stop)
            ht=(h[start:end]>=take) if d>0 else (l[start:end]<=take)
            # Cannot credit a take-profit on the limit fill bar; stop may occur there.
            if offset and len(ht):ht[0]=False
            hit=np.flatnonzero(hs|ht)
            if len(hit):
                k=int(hit[0]);end=start+k
                px=(min(o[end],stop) if d>0 else max(o[end],stop)) if hs[k] else take
        f=float(np.sum(fr[start+1:end+1]*o[start+1:end+1]/p))*d
        endbar=min(end+1,len(o))
        best=max(0.,float(np.max(h[start:endbar])/p-1)) if d>0 else max(0.,float(1-np.min(l[start:endbar])/p))
        worst=min(0.,float(np.min(l[start:endbar])/p-1)) if d>0 else min(0.,float(1-np.max(h[start:endbar])/p))
        # Reserve capital from signal submission until exit: no overlapping accepted intents.
        rows.append((i,end,d,g,float(d*(px/p-1)),float(px/p),f,best,worst,True))
    return rows,eligible,missed
def replay(rows,side,gate,fee,nd):
    y=np.zeros(nd);counts=np.zeros(nd,dtype=int);gross=[];net=[];prev=-1;eq=peak=1.;bound=0.;day=-1;dayeq=1.;nlong=nshort=accepted=missed=0
    for i,e,d,g,r,ratio,f,best,worst,filled in rows:
        if i<=prev or (side=='long' and d<0) or (side=='short' and d>0):continue
        if gate=='trend' and g!=d:continue
        prev=e;accepted+=1
        if not filled:missed+=1;continue
        k=i//DAY
        if k!=day:day=k;dayeq=eq
        ret=.25*(r-fee*(1+ratio)-f);peak=max(peak,eq*(1+.25*best));bound=max(bound,1-eq*(1+.25*(worst-fee-f))/peak)
        eq*=1+ret;peak=max(peak,eq);bound=max(bound,1-eq/peak);y[k]=eq/dayeq-1;counts[k]+=1;gross.append(r);net.append(ret);nlong+=d>0;nshort+=d<0
    return y,counts,{'entries':len(gross),'accepted_intents':accepted,'unfilled_intents':missed,'long_entries':nlong,'short_entries':nshort,'mean_gross_notional':float(np.mean(gross)) if gross else None,'mean_net_account':float(np.mean(net)) if net else None,'win_rate':float(np.mean(np.array(net)>0)) if net else None,'intraday_dd_envelope':bound}
def main():
    t,a,valid,manifest=fs.acquire();rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);nd=len(t)//DAY;days=t[::DAY]
    bench=a[DAY-1::DAY,3]/a[::DAY,0]-1;good=valid.reshape(-1,DAY).all(1);bench=np.where(good,bench,0.)
    W={k:(int(np.searchsorted(days,stamp(l))),int(np.searchsorted(days,stamp(r)))) for k,(l,r) in {'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}.items()}
    for s,e in W.values():
        end=days[e] if e<len(days) else stamp(fs.END);ev=sorted(x for x in rates if days[s]<=x<end)
        assert ev and ev[0]-days[s]<=86400 and end-ev[-1]<=86400 and max(np.diff(ev))<=86400
    # Fixed hypotheses informed by prior batch, explicitly not independent untouched research.
    p5,dayreg=fs.build(t,a,valid,1);p15,_=fs.build(t,a,valid,3)
    P={'5m-opening-failure':p5['opening-failure'],'5m-prior-day-sweep':p5['prior-day-sweep'],'15m-opening-failure':p15['opening-failure'],'15m-compression-break':p15['compression-break'],'5m-absorption':p5['absorption'],'15m-delta-flip':p15['delta-flip']}
    results={};series={};cnt={};library={};coverage={}
    for name,ev in P.items():
        for offset in (0.,.0025,.005,.01):
            for mode in ('time8','barrier'):
                rows,n,miss=build_outcomes(a,valid,ev,fr,offset,mode,.001)
                label=f'{name}-offset{offset:g}-{mode}'
                coverage[label]={'eligible_signals':n,'unfilled_signals':miss,'potential_filled_signals':n-miss,'fill_fraction':(n-miss)/n if n else None}
                for side in ('long','short','both'):
                    for gate in ('none','trend'):
                        key=f'{label}-{side}-{gate}';library[key]=(name,offset,mode,side,gate,rows);results[key]={}
                        for p,(s,e) in W.items():
                            rr=[r for r in rows if s<=r[0]//DAY<e];y,z,m=replay(rr,side,gate,.008,nd);results[key][p]={**stats(y[s:e],bench[s:e]),**m}
                        y,z,_=replay(rows,side,gate,.008,nd);series[key]=y;cnt[key]=z
        print('completed',name,flush=True)
    names=list(results);N=len(names);Y=np.array([series[k] for k in names]);C=np.array([cnt[k] for k in names])
    for v in results.values():
        for m in v.values():
            h=m['hac30'];m['batch_bonferroni_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k in names if results[k]['dev']['entries']>=30 and results[k]['dev']['cagr']>0 and (results[k]['dev']['hac30'] or 0)>0],key=lambda k:results[k]['dev']['hac30'],reverse=True)[:8]
    control=[k for k in names if k.endswith('time8-both-none')]
    diag={};ci={};rc={}
    for k in dict.fromkeys(shortlist+control):
        name,off,mode,side,gate,rows=library[k]
        strict,_,_=build_outcomes(a,valid,P[name],fr,off,mode,.0025) if off else (rows,0,0)
        diag[k]={}
        for p,(s,e) in W.items():
            rr=[r for r in rows if s<=r[0]//DAY<e];sr=[r for r in strict if s<=r[0]//DAY<e]
            zz={}
            for label,fee,source in [('gross',0.,rr),('normal',.004,rr),('strict_double',.008,sr)]:
                y,n,m=replay(source,side,gate,fee,nd);zz[label]={**stats(y[s:e],bench[s:e]),**m}
            diag[k][p]=zz
    for p,(s,e) in W.items():
        rc[p]=reality(Y[:,s:e],bench[s:e])
        for k in shortlist:ci.setdefault(k,{})[p]=boot(series[k][s:e],bench[s:e])
    # Dynamic model competition. Bottom-up picks best entry method with matured net evidence;
    # top-down additionally conditions selection on previous daily trend. No position carries across days.
    import datetime as dt
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in days])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,nd];bu=np.zeros(nd);td=np.zeros(nd);bn=np.zeros(nd,int);tn=np.zeros(nd,int);choices=[]
    def choose(ids):
        if len(ids)<60:return -1
        x=bench[ids];xc=x-x.mean();den=xc@xc;y=Y[:,ids]
        beta=(y@xc)/den if den else np.zeros(N);res=y-beta[:,None]*x;mu=res.mean(1);sd=res.std(1,ddof=1)
        ts=np.divide(mu*np.sqrt(len(ids)),sd,out=np.zeros(N),where=sd>1e-12)
        score=np.where((C[:,ids].sum(1)>=30)&(y.mean(1)>0)&(ts>2),ts,-np.inf);k=int(np.argmax(score))
        return k if np.isfinite(score[k]) else -1
    for l,e in zip(cuts,cuts[1:]):
        if days[l]<stamp('2022-01-01'):continue
        ids=np.arange(max(31,l-7-365),l-7)
        if len(ids)<180:continue
        k=choose(ids);row={'month':str(dates[l]),'bottom':names[k] if k>=0 else 'cash','top':{}}
        if k>=0:bu[l:e]=Y[k,l:e];bn[l:e]=C[k,l:e]
        for g in (-1,0,1):
            k=choose(ids[dayreg[ids]==g]);mask=dayreg[l:e]==g;row['top'][str(g)]=names[k] if k>=0 else 'cash'
            if k>=0:td[l:e][mask]=Y[k,l:e][mask];tn[l:e][mask]=C[k,l:e][mask]
        choices.append(row)
    adaptive={k:{p:{**stats(y[s:e],bench[s:e]),'entries':int(n[s:e].sum()),'ci':boot(y[s:e],bench[s:e])} for p,(s,e) in W.items() if p!='dev'} for k,y,n in [('bottom',bu,bn),('top',td,tn),('equal-sleeves',(bu+td)/2,bn+tn)]}
    passes=[k for k in shortlist if all(results[k][p]['entries']>=30 and results[k][p]['alpha']>0 and results[k][p]['cagr']>0 and results[k][p]['batch_bonferroni_p'] is not None and results[k][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 and diag[k][p]['strict_double']['cagr']>0 for p in ('validation','recent'))]
    note='288 new retrospective entry/exit configurations; selected pattern families from earlier seen history, no untouched holdout. 5m next-open market versus 0.25/0.5/1% limit improvement, 2h expiry, 0.10% penetration required, 0.25% stress on controls and development shortlist. No profit target on limit-fill bar, stop-first ambiguity, time exit or 1.2% stop/3.5% TP, same-day flat. Actual settled funding with traded open proxy. Fixed 25% exposure, same 80bp per side for market and limit, not assumed maker discount. OHLC proxies cannot prove queue fills; missed intents unfilled, potential counts not execution rates. All accepted intents reserve capital from submission until expiry or exit, including unfilled intents. No overlapping orders or positions. Queue priority remains unobserved. Monthly selection 365d trailing/7d embargo, prior daily trend. Within-batch correction only. No deployment.'
    out={'note':note,'count':N,'bars':int(valid.sum()),'coverage':coverage,'shortlist':shortlist,'reality':rc,'passes':passes,'bootstrap':ci,'adaptive':adaptive,'results':results,'diagnostics':diag,'choices':choices}
    (ROOT/'entry_quality_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k not in ('results','diagnostics','choices','coverage')}
    summary['leaders']=[{'name':k,'metrics':results[k]} for k in sorted([k for k in names if results[k]['recent']['entries']>=30],key=lambda k:results[k]['recent']['alpha'],reverse=True)[:5]]
    summary['control_comparison']={k:{p:{'entries':results[k][p]['entries'],'gross':z['gross']['mean_gross_notional'],'net_double':results[k][p]['mean_net_account'],'strict_double':z['strict_double']['mean_net_account'],'strict_entries':z['strict_double']['entries']} for p,z in diag[k].items()} for k in control}
    summary['coverage']=coverage
    summary['positive_all_periods']=[k for k in names if all(results[k][p]['entries']>=30 and results[k][p]['alpha']>0 and results[k][p]['cagr']>0 for p in W)]
    (ROOT/'entry_quality_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('control_comparison','coverage','leaders','bootstrap')},indent=2))
if __name__=='__main__':main()
