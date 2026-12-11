"""Rare-shock response and position-management research. All decisions causal.
Separate study from conditional path model. No orders or frozen changes.
"""
import json,math,pathlib
import numpy as np
import fine_session_discovery_v1 as fs
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
DAY=288
def main():
    t,a,valid,manifest=fs.acquire();assert valid.all();rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t])
    o,h,l,c,base,v,buy=a.T;nd=len(t)//DAY;days=t[::DAY];bench=c[DAY-1::DAY]/o[::DAY]-1
    ev=sorted(x for x in rates if t[0]<=x<stamp(fs.END));assert ev and ev[0]-t[0]<=86400 and stamp(fs.END)-ev[-1]<=86400 and max(np.diff(ev))<=86400
    log=np.log(c);r=np.r_[0.,np.diff(log)];vol=np.sqrt(np.maximum(fs.roll(r*r,DAY*7),1e-12));flow=(2*buy-v)/np.maximum(v,1)
    f3=fs.roll(flow,3);f12=fs.roll(flow,12);relvol=fs.roll(v,12)/np.maximum(fs.roll(v,DAY*7),1)
    dayc=c[DAY-1::DAY];trend=np.sign(dayc-fs.roll(dayc,30));trend[:29]=0
    W={k:(int(np.searchsorted(days,stamp(l))),int(np.searchsorted(days,stamp(r)))) for k,(l,r) in {'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}.items()}
    configs={};eventcounts={}
    # Decision each completed 15m; event begins only at first threshold crossing, avoids redundant repeated signals.
    ix=np.arange(3,len(t),3);j=ix-1
    for name,L,threshold in [('1h-2pct',12,.02),('4h-4pct',48,.04),('1h-3sigma',12,None)]:
        move=log-fs.lag(log,L);mag=np.abs(move)
        trigger=mag>=threshold if threshold else mag>=np.maximum(.012,3*vol*np.sqrt(L))
        trigger[:DAY*31]=False
        # Prior completed 15m context; sign crossing also starts a new episode.
        earlier=fs.lag(trigger,3);oldsign=fs.lag(np.sign(move),3)
        event=trigger[j]&(~earlier[j]|(np.sign(move[j])!=oldsign[j]))&(ix%DAY<DAY-96)
        ids=ix[event];eventcounts[name]=len(ids)
        for response in ('continue','reverse'):
            d0=np.sign(move[ids-1]).astype(int)*(1 if response=='continue' else -1)
            for entry in ('now','confirm','confirm-flow'):
                if entry=='now':ii=ids.copy();d=d0.copy()
                else:
                    # Exactly 15m delay, then require new completed 15m movement to agree.
                    ii=ids+3;d=d0.copy();good=d*(c[ii-1]/o[ids]-1)>0
                    if entry=='confirm-flow':good&=d*f3[ii-1]>.05
                    ii=ii[good];d=d[good]
                g=trend[ii//DAY-1]
                configs[(name,response,entry)]=(ii,d,g)
    def outcomes(events,exitmode):
        ii,dd,gg=events;rows=[]
        for i,d,g in zip(ii,dd,gg):
            i=int(i);d=int(d);day=i//DAY;endday=(day+1)*DAY
            if i+48>=endday:continue
            p=o[i];end=min(i+(48 if exitmode=='4h' else 96),endday-1);px=o[end];stop=p*(1-d*.02)
            # Dynamic management: after 2h review every 30m, retain only if fresh direction AND flow agree.
            # Static stop applied in all variants to make management ablation comparable.
            for k in range(i,end):
                if (l[k]<=stop if d>0 else h[k]>=stop):
                    end=k;px=min(o[k],stop) if d>0 else max(o[k],stop);break
                if exitmode=='adaptive' and k+1>=i+24 and (k+1-i)%6==0:
                    if d*(c[k]/c[k-6]-1)<=0 and d*f12[k]<=0:
                        end=k+1;px=o[end];break
            fund=d*float(np.sum(fr[i+1:end+1]*o[i+1:end+1]/p))
            best=max(0.,np.max(h[i:end+1])/p-1) if d>0 else max(0.,1-np.min(l[i:end+1])/p)
            worst=min(0.,np.min(l[i:end+1])/p-1) if d>0 else min(0.,1-np.max(h[i:end+1])/p)
            rows.append((i,end,d,int(g),float(d*(px/p-1)),float(px/p),fund,float(best),float(worst)))
        return rows
    results={};vectors={};lib={}
    for (name,response,entry),events in configs.items():
        for ex in ('4h','8h','adaptive'):
            rows=outcomes(events,ex)
            for side in ('long','short','both'):
                for gate in ('none','trend','counter'):
                    k=f'{name}-{response}-{entry}-{ex}-{side}-{gate}';lib[k]=rows,side,gate;results[k]={};vectors[k]={}
                    for fee in (0.,.004,.008):
                        cost=str(int(fee*10000))+'bp';results[k][cost]={}
                        for p,(s,e) in W.items():
                            rr=[r for r in rows if s<=r[0]//DAY<e];y,n,m=fs.replay(rr,side,gate,.0+fee,nd)
                            results[k][cost][p]={**stats(y[s:e],bench[s:e]),**m}
                            if fee==.008:vectors[k][p]=y[s:e]
        print('finished',name,response,entry,flush=True)
    N=len(results)
    for v in results.values():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_bonferroni_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k in results if results[k]['80bp']['dev']['entries']>=20 and results[k]['80bp']['dev']['cagr']>0 and (results[k]['80bp']['dev']['hac30'] or 0)>0],key=lambda k:results[k]['80bp']['dev']['hac30'],reverse=True)[:8]
    ci={};rc={}
    for p,(s,e) in W.items():
        rc[p]=reality(np.array([v[p] for v in vectors.values()]),bench[s:e])
        for k in shortlist:ci.setdefault(k,{})[p]=boot(vectors[k][p],bench[s:e])
    passes=[k for k in shortlist if all(results[k]['80bp'][p]['entries']>=30 and results[k]['80bp'][p]['alpha']>0 and results[k]['80bp'][p]['cagr']>0 and results[k]['80bp'][p]['batch_bonferroni_p'] is not None and results[k]['80bp'][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    # Matched-component comparisons (same other choices) average differences across all pairs,
    # descriptive equal-weight across hypotheses, NOT independent trial significance.
    effects={}
    for label,baseline,alternative in [('delay','now','confirm'),('flow_increment','confirm','confirm-flow'),('management','8h','adaptive'),('shorter_hold','8h','4h'),('context','none','trend')]:
        pairs=[]
        for k in results:
            if ('-'+baseline+'-') in k:other=k.replace('-'+baseline+'-','-'+alternative+'-',1)
            elif k.endswith('-'+baseline):other=k[:-(len(baseline))]+alternative
            else:continue
            if other in results:pairs.append((k,other))
        effects[label]={p:{'pairs':len(pairs),'mean_alpha_delta':float(np.mean([results[b]['80bp'][p]['alpha']-results[a]['80bp'][p]['alpha'] for a,b in pairs])),'mean_entry_delta':float(np.mean([results[b]['80bp'][p]['entries']-results[a]['80bp'][p]['entries'] for a,b in pairs])),'improved_fraction':float(np.mean([results[b]['80bp'][p]['alpha']>results[a]['80bp'][p]['alpha'] for a,b in pairs]))} for p in W}
    out={'note':'486? computed count. 3 shock definitions, continuation/reversal, immediate versus delayed and flow-confirmed entries, 4/8h or adaptive management, long/short/both, trend/counter/none. 2% stop common to all. 5m next-open and stop-first proxy, 25% allocation, settled funding and traded open proxy. 0/40/80bp per side; independent starts, UTC flat. Reused history, no actual orderbook or untouched holdout. Paired component deltas descriptive; improvement can reflect reduced exposure. Within-batch tests only. No deployment.','count':N,'bars':int(valid.sum()),'eventcounts':eventcounts,'windows':W,'shortlist':shortlist,'reality':rc,'bootstrap':ci,'passes':passes,'component_effects':effects,'results':results}
    out['note']=out['note'].replace('486? computed count.',str(N)+' configurations.')
    (ROOT/'shock_management_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k!='results'}
    summary['leaders']=[{'name':k,'metrics':results[k]['80bp'],'gross':{p:results[k]['0bp'][p]['mean_gross_notional'] for p in W}} for k in sorted([k for k in results if results[k]['80bp']['recent']['entries']>=20],key=lambda k:results[k]['80bp']['recent']['alpha'],reverse=True)[:8]]
    summary['positive_all']=[k for k,v in results.items() if all(v['80bp'][p]['entries']>=20 and v['80bp'][p]['alpha']>0 and v['80bp'][p]['cagr']>0 for p in W)]
    (ROOT/'shock_management_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n');print(json.dumps(summary,indent=2,allow_nan=False))
if __name__=='__main__':main()
