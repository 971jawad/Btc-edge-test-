"""Fine-resolution candle/session discovery. Public USD-M archives, paper research only.
5m execution, 5m/15m completed features, flat at UTC day end. No original strategy edits.
"""
import csv,datetime as dt,hashlib,io,json,math,pathlib,urllib.request,zipfile,concurrent.futures as cf,time
import numpy as np
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
STEP=300; PERDAY=288
START='2020-01-01'; END='2026-12-01'
def get(url):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-public-research/1.0'}),timeout=45) as r:return r.read()
        except Exception:
            if k==2:raise
            time.sleep(2**k)
def acquire():
    months=[f'{y}-{m:02d}' for y in range(2020,2027) for m in range(1,13) if (y,m)<(2026,12)]
    def job(month):
        url='https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-'+month+'.zip'
        raw=get(url);digest=get(url+'.CHECKSUM').decode().split()[0].lower()
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('checksum '+month)
        d=dt.date.fromisoformat(month+'-01');e=(d.replace(day=28)+dt.timedelta(days=4)).replace(day=1);start=stamp(d.isoformat());end=stamp(e.isoformat())
        rows={}
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
                if not r or not r[0].isdigit():continue
                t=int(r[0])//1000;a=tuple(float(r[i]) for i in (1,2,3,4,5,7,10))
                if t%STEP or not start<=t<end or t in rows or not all(map(math.isfinite,a)) or not 0<a[2]<=min(a[0],a[3])<=max(a[0],a[3])<=a[1] or not 0<=a[6]<=a[5] or a[4]<0:raise ValueError('invalid row '+month)
                rows[t]=a
        return rows,{'month':month,'url':url,'sha256':digest,'rows':len(rows),'missing':(end-start)//STEP-len(rows)}
    with cf.ThreadPoolExecutor(max_workers=8) as pool:parts=list(pool.map(job,months))
    t=np.arange(stamp(START),stamp(END),STEP,dtype=np.int64)
    a=np.zeros((len(t),7));valid=np.zeros(len(t),bool)
    # Placeholder values are never eligible features or executions. Exclude entire days with gaps.
    a[:,:4]=1.
    for rows,_ in parts:
        for k,v in rows.items():i=(k-int(t[0]))//STEP;a[i]=v;valid[i]=True
    return t,a,valid,[m for _,m in parts]
def roll(x,n):
    s=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (s[i+1]-s[np.maximum(0,i+1-n)])/n
def lag(x,n):
    z=np.zeros_like(x);z[n:]=x[:-n];return z
def past_ext(x,n,op):
    z=np.zeros_like(x);z[n:]=op(np.lib.stride_tricks.sliding_window_view(x,n)[:-1],axis=1);return z
def build(t,a,valid,factor):
    n=len(t)//factor;z=a.reshape(n,factor,7);u=t[::factor];o=z[:,0,0];h=z[:,:,1].max(1);l=z[:,:,2].min(1);c=z[:,-1,3];base=z[:,:,4].sum(1);v=z[:,:,5].sum(1);buy=z[:,:,6].sum(1)
    good=valid.reshape(n,factor).all(1);B=PERDAY//factor
    # Every prior 30-day feature window must be contiguous; no synthetic candles contribute.
    elig=roll(good.astype(float),30*B)>=1-1e-12;elig[:30*B]=False
    rng=np.maximum(h-l,1e-9);body=abs(c-o)/rng;loc=(c-l)/rng;lower=(np.minimum(o,c)-l)/rng;upper=(h-np.maximum(o,c))/rng
    flow=(2*buy-v)/np.maximum(v,1);vr=v/np.maximum(roll(v,24*12//factor),1);r4=c/np.maximum(lag(c,48//factor),1)-1
    atr=roll(rng/np.maximum(c,1),24*12//factor);hi=past_ext(h,60//factor,np.max);lo=past_ext(l,60//factor,np.min)
    dayh=h.reshape(-1,B).max(1);dayl=l.reshape(-1,B).min(1);dayc=c.reshape(-1,B)[:,-1]
    ph=np.repeat(lag(dayh,1),B);pl=np.repeat(lag(dayl,1),B)
    daytrend=np.sign(lag(dayc,1)-lag(roll(dayc,30),1));daytrend[:31]=0
    # Session UTC 00/08/16. Opening 30m range known only after completion.
    S=96//factor;K=6//factor;hh=h.reshape(-1,S);ll=l.reshape(-1,S);idx=np.tile(np.arange(S),len(h)//S)
    oh=np.repeat(hh[:,:K].max(1),S);ol=np.repeat(ll[:,:K].min(1),S);after=idx>=K
    bv=base.reshape(-1,S).cumsum(1).ravel();qv=v.reshape(-1,S).cumsum(1).ravel();vw=qv/np.maximum(bv,1e-9)
    # Four-hour trend using trailing 4h return and completed daily trend at current candle.
    rprev=c/np.maximum(lag(c,48//factor),1)-1
    reg=np.repeat(daytrend,B)
    ctx=np.where((reg==np.sign(rprev)),reg,0)
    def both(a,b):return np.where(a&~b,1,np.where(b&~a,-1,0))
    pat={
      'opening-break':both(after&(c>oh)&(lag(c,1)<=oh)&(body>.55),after&(c<ol)&(lag(c,1)>=ol)&(body>.55)),
      'opening-failure':both(after&(l<ol)&(c>ol)&(loc>.65),after&(h>oh)&(c<oh)&(loc<.35)),
      'prior-day-sweep':both((l<pl)&(c>pl)&(loc>.65),(h>ph)&(c<ph)&(loc<.35)),
      'two-step-reclaim':both((lag(l,1)<lag(lo,1))&(lag(c,1)>lag(lo,1))&(c>lag(h,1))&(loc>.65),(lag(h,1)>lag(hi,1))&(lag(c,1)<lag(hi,1))&(c<lag(l,1))&(loc<.35)),
      'absorption':both((lower>.35)&(loc>.65)&(flow<-.08)&(vr>1.5),(upper>.35)&(loc<.35)&(flow>.08)&(vr>1.5)),
      'vwap-reclaim':both(after&(lag(c,1)<lag(vw,1))&(c>vw)&(r4<-.008)&(flow>.05),after&(lag(c,1)>lag(vw,1))&(c<vw)&(r4>.008)&(flow<-.05)),
      'compression-break':both((lag(roll(rng/np.maximum(c,1),12//factor),1)<.65*lag(atr,1))&(c>hi)&(body>.7)&(vr>1.4),(lag(roll(rng/np.maximum(c,1),12//factor),1)<.65*lag(atr,1))&(c<lo)&(body>.7)&(vr>1.4)),
      'delta-flip':both((r4<-.012)&(lag(flow,1)<-.2)&(flow>.15)&(loc>.7)&(vr>1.3),(r4>.012)&(lag(flow,1)>.2)&(flow<-.15)&(loc<.3)&(vr>1.3))
    }
    out={}
    for k,x in pat.items():
        ix=np.flatnonzero(elig&(x!=0));entry=(ix+1)*factor;ok=entry<len(t);ix=ix[ok];entry=entry[ok]
        # Decision at next 5m open after completed 5m/15m candle. Entry must be same day.
        ok=(entry//PERDAY)==((entry-1)//PERDAY);ix=ix[ok];entry=entry[ok]
        out[k]=(entry,x[ix],ctx[ix])
    return out,daytrend
def outcomes(t,a,valid,events,fr,mode):
    # Precompute causal outcomes independently per event. No lookahead for signal or entry.
    # Full valid UTC day required (historical exclusion for data quality only). Exit no later than next day open.
    o,h,l,c=a[:,:4].T;goodday=valid.reshape(-1,PERDAY).all(1)
    entries,dirs,ctx=events;rows=[]
    for i,d,g in zip(entries,dirs,ctx):
        day=i//PERDAY;endday=(day+1)*PERDAY
        if not goodday[day] or i+12>=endday:continue
        hold=48 if mode=='4h' else 96 if mode=='8h' else 96
        j=min(i+hold,endday-1);p=o[i];end=j;px=o[j];exit_inbar=False
        if mode=='asym':
            stop=p*(1-d*.012);take=p*(1+d*.035)
            hs=(l[i:j]<=stop) if d>0 else (h[i:j]>=stop)
            ht=(h[i:j]>=take) if d>0 else (l[i:j]<=take)
            hits=np.flatnonzero(hs|ht)
            if len(hits):
                k=i+int(hits[0]);end=k
                # Stop gets priority; take never improves through opening gap.
                px=(min(o[k],stop) if d>0 else max(o[k],stop)) if hs[k-i] else take
                exit_inbar=True
        # Funding at entry open is excluded; funding at exit bar open is charged to existing position.
        f=float(np.sum(fr[i+1:end+1]*o[i+1:end+1]/p))*d
        endbar=min(end+1,len(o))
        best=max(0.,float(np.max(h[i:endbar])/p-1)) if d>0 else max(0.,float(1-np.min(l[i:endbar])/p))
        worst=min(0.,float(np.min(l[i:endbar])/p-1)) if d>0 else min(0.,float(1-np.max(h[i:endbar])/p))
        # Time-exit bar extrema included deliberately as conservative DD envelope.
        rows.append((int(i),int(end),int(d),int(g),float(d*(px/p-1)),float(px/p),f,best,worst))
    return rows
def replay(rows,side,gate,fee,nd):
    y=np.zeros(nd);counts=np.zeros(nd,dtype=int);gross=[];net=[];prev=-1;eq=peak=1.;bound=0.;day=-1;dayeq=1.;nlong=nshort=0
    for i,e,d,g,r,ratio,f,best,worst in rows:
        if i<=prev or (side=='long' and d<0) or (side=='short' and d>0):continue
        if gate=='trend' and g!=d or gate=='range' and g!=0 or gate=='counter' and g!=-d:continue
        k=i//PERDAY
        if k!=day:day=k;dayeq=eq
        # Fixed 25% notional relative to account equity at entry; no borrowed spot.
        ret=.25*(r-fee*(1+ratio)-f);peak=max(peak,eq*(1+.25*best));bound=max(bound,1-eq*(1+.25*(worst-fee-f))/peak)
        eq*=1+ret;peak=max(peak,eq);bound=max(bound,1-eq/peak);y[k]=eq/dayeq-1;counts[k]+=1;gross.append(r);net.append(ret);prev=e
        nlong+=d>0;nshort+=d<0
    return y,counts,{'entries':len(gross),'long_entries':nlong,'short_entries':nshort,'mean_gross_notional':float(np.mean(gross)) if gross else None,'mean_net_account':float(np.mean(net)) if net else None,'win_rate':float(np.mean(np.array(net)>0)) if net else None,'intraday_dd_envelope':bound}
def main():
    t,a,valid,manifest=acquire();rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);nd=len(t)//PERDAY
    days=t[::PERDAY];bench=a[PERDAY-1::PERDAY,3]/a[::PERDAY,0]-1
    goodday=valid.reshape(-1,PERDAY).all(1);bench=np.where(goodday,bench,0.)
    W={k:(int(np.searchsorted(days,stamp(l))),int(np.searchsorted(days,stamp(r)))) for k,(l,r) in {'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}.items()}
    # Validate funding coverage throughout tested windows.
    for s,e in W.values():
        ev=sorted(x for x in rates if days[s]<=x<days[e] if e<len(days)) if e<len(days) else sorted(x for x in rates if days[s]<=x<stamp(END))
        end=days[e] if e<len(days) else stamp(END)
        if not ev or ev[0]-days[s]>86400 or end-ev[-1]>86400 or max(np.diff(ev))>86400:raise ValueError('funding coverage')
    results={};series={};tradecounts={};eventlib={};dayreg=None
    for factor in (1,3):
        patterns,dayreg=build(t,a,valid,factor)
        for name,events in patterns.items():
            for mode in ('4h','8h','asym'):
                rows=outcomes(t,a,valid,events,fr,mode)
                for side in ('long','short','both'):
                    for gate in ('none','trend','range','counter'):
                        key=f'{factor*5}m-{name}-{mode}-{side}-{gate}';eventlib[key]=(rows,side,gate)
                        results[key]={}
                        # Replay each window separately to avoid carry and report meaningful trade metrics.
                        for w,(s,e) in W.items():
                            rr=[r for r in rows if s<=r[0]//PERDAY<e]
                            y,n,m=replay(rr,side,gate,.008,nd);results[key][w]={**stats(y[s:e],bench[s:e]),**m}
                        y,n,_=replay(rows,side,gate,.008,nd);series[key]=y;tradecounts[key]=n
            print('finished',factor*5,name,flush=True)
    names=list(results);Y=np.array([series[k] for k in names]);N=np.array([tradecounts[k] for k in names]);count=len(names)
    for v in results.values():
        for z in v.values():
            h=z['hac30'];z['batch_bonferroni_p']=min(1.,count*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k in names if results[k]['dev']['entries']>=30 and results[k]['dev']['cagr']>0 and (results[k]['dev']['hac30'] or 0)>0],key=lambda k:results[k]['dev']['hac30'],reverse=True)[:10]
    # Gross and normal-cost ablations on development-only shortlist plus predeclared diagnostic controls.
    controls=[k for k in names if k.endswith('8h-both-none')]
    diagnostics={};ci={};rc={}
    for k in list(dict.fromkeys(shortlist+controls)):
        rows,side,gate=eventlib[k];diagnostics[k]={}
        for fee in (0.,.004):
            z={}
            for p,(s,e) in W.items():
                rr=[r for r in rows if s<=r[0]//PERDAY<e];y,n,m=replay(rr,side,gate,fee,nd);z[p]={**stats(y[s:e],bench[s:e]),**m}
            diagnostics[k][str(int(fee*10000))+'bp']=z
    for p,(s,e) in W.items():
        x=bench[s:e];rc[p]=reality(Y[:,s:e],x)
        for k in shortlist:ci.setdefault(k,{})[p]=boot(series[k][s:e],x)
    # Independent bottom-up/top-down walk-forward model selection. Each day flat at close,
    # monthly model selection on matured trailing 365 days with seven-day embargo.
    # Top-down uses prior daily trend known at day's start; choose within regime.
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in days])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,nd]
    bu=np.zeros(nd);td=np.zeros(nd);buc=np.zeros(nd,int);tdc=np.zeros(nd,int);choices=[]
    def choose(ids):
        if len(ids)<60:return -1
        x=bench[ids];X=x-x.mean();den=X@X
        yy=Y[:,ids];beta=(yy@X)/den if den else np.zeros(count);r=yy-beta[:,None]*x
        mu=r.mean(1);sd=r.std(1,ddof=1);score=np.divide(mu*np.sqrt(len(ids)),sd,out=np.zeros(count),where=sd>1e-12)
        score=np.where((N[:,ids].sum(1)>=30)&(yy.mean(1)>0)&(score>2.),score,-np.inf)
        k=int(np.argmax(score));return k if np.isfinite(score[k]) else -1
    for l,e in zip(cuts,cuts[1:]):
        if days[l]<stamp('2022-01-01'):continue
        end=l-7;start=max(31,end-365);ids=np.arange(start,end)
        if len(ids)<180:continue
        k=choose(ids);row={'month':str(dates[l]),'bottom':names[k] if k>=0 else 'cash','top':{}}
        if k>=0:bu[l:e]=Y[k,l:e];buc[l:e]=N[k,l:e]
        for g in (-1,0,1):
            k=choose(ids[dayreg[ids]==g]);mask=dayreg[l:e]==g
            row['top'][str(g)]=names[k] if k>=0 else 'cash'
            if k>=0:td[l:e][mask]=Y[k,l:e][mask];tdc[l:e][mask]=N[k,l:e][mask]
        choices.append(row)
    ensemble=(bu+td)/2
    adaptive={}
    for k,y,cnt in [('bottom',bu,buc),('top',td,tdc),('equal-sleeves',ensemble,buc+tdc)]:
        adaptive[k]={p:{**stats(y[s:e],bench[s:e]),'entries':int(cnt[s:e].sum()),'bootstrap':boot(y[s:e],bench[s:e])} for p,(s,e) in W.items() if p!='dev'}
    passes=[k for k in shortlist if all(results[k][p]['entries']>=30 and results[k][p]['cagr']>0 and results[k][p]['alpha']>0 and results[k][p]['batch_bonferroni_p'] is not None and results[k][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    out={'note':'576 fixed session/candle candidates. Official USD-M 5m archives, 15m derived, 25% notional, intraday flat, next-open proxy, adverse stop-first, actual funding rates with traded open mark proxy. 80bp per side throughout; 0/40bp diagnostics on dev shortlist and fixed controls. Missing days and 30-day feature windows excluded; missing benchmark day set zero. Daily close/open benchmark (intraday only, no overnight gaps). Adaptive monthly choices use past 365 days, 7-day embargo, prior day regime, heuristic t threshold; equal sleeves rebalanced daily, no overnight exposure. Reused history, no true untouched holdout, full project multiplicity, actual fills or Kelly. No deployment.','manifest':manifest,'bars':int(valid.sum()),'missing_bars':int((~valid).sum()),'invalid_days':int((~goodday).sum()),'count':count,'windows':W,'shortlist':shortlist,'bootstrap':ci,'reality':rc,'passes':passes,'adaptive':adaptive,'choices':choices,'diagnostics':diagnostics,'results':results}
    (ROOT/'fine_session_discovery_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k not in ('results','manifest','choices','diagnostics')}
    summary['shortlist_metrics']={k:results[k] for k in shortlist}
    summary['recent_active_leaders']=[{'name':k,'metrics':results[k]} for k in sorted([k for k in names if results[k]['recent']['entries']>=30],key=lambda k:results[k]['recent']['alpha'],reverse=True)[:5]]
    summary['positive_all_periods']=[k for k in names if all(results[k][p]['alpha']>0 and results[k][p]['cagr']>0 and results[k][p]['entries']>=30 for p in W)]
    summary['gross_controls']={k:{p:{'gross':v['0bp'][p]['mean_gross_notional'],'net_normal':v['40bp'][p]['mean_net_account'],'net_double':results[k][p]['mean_net_account'],'entries':results[k][p]['entries']} for p in W} for k,v in diagnostics.items()}
    (ROOT/'fine_session_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('gross_controls','shortlist_metrics','recent_active_leaders','bootstrap')},indent=2,allow_nan=False))
if __name__=='__main__':main()
