"""Independent causal adaptive component selection, actual switching accounting.
Uses prior fixed candidate returns as training labels; no frozen changes or real trades.
"""
import numpy as np, math, pathlib, json, datetime as dt
import interrupted_replay as ir
from intraday_funding_audit import funding
from positive_component_hybrid_v1 import build
from allweather_components_v1 import features,replay,regime_stats,ci_delta
from cross_market_intraday_v1 import acquire
from cross_asset_transition_v1 import carry
from mechanism_discovery_v1 import stats,stamp,boot
ROOT=pathlib.Path(__file__).resolve().parent
def choose(Y,base,ids,mask,minimum=60):
    # Same candidate family, net paired increments, no fitting to future outcomes.
    # Seven-day contiguous block means (zeros outside conditional regime).
    if mask.sum()<minimum:return 0
    d=(Y[:,ids]-base[ids])*mask
    m=d.sum(1)/mask.sum()
    # Candidate must actually differ from baseline on >=20 conditional days.
    n=(np.abs(d)>1e-10).sum(1)
    blocks=[d[:,i:i+7].sum(1) for i in range(0,d.shape[1]-6,7)]
    if len(blocks)<12:return 0
    z=np.stack(blocks,axis=1)
    se=z.std(1,ddof=1)*np.sqrt(z.shape[1])/mask.sum()
    score=np.where((n>=20)&(m>0),m-2.58*se,-np.inf)
    k=int(np.argmax(score))
    return k if score[k]>0 else 0
def schedules(t,reg,Y,specs,start,first,end):
    days=t[start:end:24];rd=reg[start:end:24];n=len(days)
    plans=np.zeros((2,n),int);log=[]
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in days])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,n]
    for l,e in zip(cuts,cuts[1:]):
        if days[l]<t[first]:continue
        stop=l-7;ids=np.arange(max(0,stop-365),stop)
        if len(ids)<180:continue
        k=choose(Y,Y[0],ids,np.ones(len(ids),bool),180)
        plans[0,l:e]=k;row={'month':str(dates[l]),'bottom':str(specs[k]),'top':{}}
        for g in (-1,0,1):
            k=choose(Y,Y[0],ids,rd[ids]==g);m=rd[l:e]==g;plans[1,l:e][m]=k;row['top'][str(g)]=str(specs[k])
        log.append(row)
    return plans,log
def simulate(b,fr,core,signals,reg,specs,plans,start,s,e,fee,mode):
    # Core is persistent. Each adaptive engine maintains its own tactical quantity;
    # combined mode nets two half-size adjustments within one account.
    o,h,l=b[:,1:4].T;cash=1.;q=qc=0.;last=99.;tact=np.zeros(2);expire=np.zeros(2,int);selected=np.zeros(2,int)
    peak=1.;dd=0.;gross=fund=fees=turn=0.;active=changes=overlay=0;Y=[];daily=1.;actions=[]
    weights=np.array([1.,0.]) if mode=='bottom' else np.array([0.,1.]) if mode=='top' else np.array([.5,.5]) if mode=='blend' else np.zeros(2)
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
        if i%24==0:
            daily=pre;want=core[i]
            if want!=last:
                qc=want*eq/o[i];last=want;tact[:]=0;expire[:]=0
            ix=plans[:,(i-start)//24]
            reset=ix!=selected;tact[reset]=0;expire[reset]=0;selected=ix.copy()
        if i%4==0:
            for j in range(2):
                if weights[j]==0:continue
                _,name,gate,size,hold,kind=specs[selected[j]]
                signal=signals[name][i];allowed=gate=='any' or gate=='trend' and signal==reg[i] or gate=='range' and reg[i]==0
                allowed=allowed and (kind=='full' or last*signal<0)
                if i>=expire[j]:
                    new=weights[j]*signal*size*eq/o[i] if allowed else 0.
                    if kind=='trim':new=np.sign(new)*min(abs(new),weights[j]*abs(qc))
                    if new!=0 and np.sign(tact[j])==np.sign(new):new=tact[j]
                    if new!=tact[j]:overlay+=1
                    tact[j]=new
                    if new:expire[j]=i+hold
        target=qc+tact.sum()
        if abs(target-q)>1e-13 and abs(target)>abs(qc) and tact.sum()!=0:
            bounded=np.clip(target,min(qc,-.375*eq/o[i]),max(qc,.5*eq/o[i]))
            if target!=bounded:
                tact*= (bounded-qc)/tact.sum();target=bounded
        delta=target-q;cost=abs(delta)*o[i]*fee;cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre
        if abs(delta)>1e-13:
            changes+=1
            if stamp('2026-11-01')<=b[i,0]<stamp('2026-12-01'):actions.append({'utc':dt.datetime.fromtimestamp(int(b[i,0]),dt.timezone.utc).isoformat(),'old_weight':float(q*o[i]/eq),'new_weight':float(target*o[i]/eq)})
        q=target;upper=cash+q*(h[i] if q>=0 else l[i]);lower=cash+q*(l[i] if q>=0 else h[i]);peak=max(peak,pre,upper);dd=max(dd,1-lower/peak)
        gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1];active+=q!=0
        if i==e-1:
            cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost;dd=max(dd,1-mark/peak)
        if i%24==23:Y.append(mark/daily-1)
    Y=np.array(Y);assert abs(np.prod(1+Y)-1-(gross-fund-fees))<1e-8
    return Y,{'fees':fees,'funding_paid':fund,'gross_price_pnl':gross,'turnover':turn,'changes':changes,'overlay_changes':overlay,'intrahour_dd_upper':dd,'november_actions':actions}
def main():
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==3600)
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t]);ev=sorted(k for k in rates if t[0]<=k<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    start=int(np.searchsorted(t,stamp('2020-08-01')));s=int(np.searchsorted(t,stamp('2022-01-01')));e=int(np.searchsorted(t,stamp('2026-12-01')))
    signals,reg,vr=features(b,fr);signals['none']=np.zeros(len(t),int);w,v,_=build(b)
    C={'base':w['trend-asym__calendar'],'vol':w['trend-asym__calendar']*np.where(v>.04,.5,1.),'trend-short':w['trend-asym__calendar-trend'],'cash':np.zeros(len(t))}
    X=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
    W={k:(int((np.searchsorted(t,stamp(l))-s)//24),int((np.searchsorted(t,stamp(r))-s)//24)) for k,(l,r) in {'dev':('2022-01-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01'),'november':('2026-11-01','2026-12-01')}.items()}
    R={};Z={};meta={};logs={};cis={}
    for name in C:
        specs=[(name,'none','any',0.,8,'full')]+[(name,z,g,a,h,m) for z in signals if z!='none' for g in ('any','trend','range') for a in (.0625,.125) for h in (8,24) for m in ('full','trim') if not(name=='cash' and m=='trim')]
        for fee in (.004,.008):
            cost=str(round(fee*10000))+'bp'
            train,_=replay(b,fr,C,signals,reg,vr,start,e,fee,specs)
            plan,log=schedules(t,reg,train,specs,start,s,e);logs[name+'-'+cost]=log
            for mode in ('baseline','bottom','top','blend'):
                key=name+'-'+mode;z,m=simulate(b,fr,C[name],signals,reg,specs,plan,start,s,e,fee,mode);Z.setdefault(key,{})[cost]=z;meta.setdefault(key,{})[cost]=m
            for mode in ('baseline','bottom','top','blend'):
                key=name+'-'+mode;z=Z[key][cost];base=Z[name+'-baseline'][cost];R.setdefault(key,{})[cost]={}
                for p,(l,r) in W.items():
                    a=z[l:r];bb=base[l:r];R[key][cost][p]={**stats(a,X[l:r]),'total_return':float(np.prod(1+a)-1),'incremental_total_return':float(np.prod(1+a)-np.prod(1+bb)),'positive_weeks':float(np.mean([np.prod(1+a[j:j+7])>1 for j in range(0,len(a),7)])),'regimes':regime_stats(a,X[l:r],reg[s+24*l:s+24*r:24],bb)}
                    if cost=='80bp' and p!='november':cis.setdefault(key,{})[p]=ci_delta(a,bb)
        print('completed',name,flush=True)
    # Combine with independently replayed carry for same continuous capital path.
    bb=b[:e];spot=acquire();present=np.array([int(x) in spot for x in bb[:,0]]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in bb[:,0]])
    hybrid={}
    for fee in (.004,.008):
        cost=str(round(fee*10000))+'bp';cy,_=carry(bb,sp,present,fr[:e],s,e,fee,'always')
        def combine(d):
            a=np.r_[1.,np.cumprod(1+d)];c=np.r_[1.,np.cumprod(1+cy)];q=(a+c)/2;return q[1:]/q[:-1]-1
        for key in R:
            base=combine(Z[key.split('-')[0]+'-baseline'][cost]) if not key.startswith('trend-short') else combine(Z['trend-short-baseline'][cost])
            y=combine(Z[key][cost]);hybrid.setdefault(key,{})[cost]={p:{**stats(y[l:r],X[l:r]),'total_return':float(np.prod(1+y[l:r])-1),'incremental_vs_core_carry':float(np.prod(1+y[l:r])-np.prod(1+base[l:r]))} for p,(l,r) in W.items()}
    # All-weather requires improvement in each observed regime and each historical period, not only monthly winner.
    positive=[k for k in R if not k.endswith('-baseline') and all(R[k]['80bp'][p]['total_return']>0 and R[k]['80bp'][p]['incremental_total_return']>0 and cis[k][p]['30'][0]>0 and all(x['mean_daily_increment'] is not None and x['mean_daily_increment']>0 for x in R[k]['80bp'][p]['regimes'].values()) for p in ('dev','validation','recent'))]
    out={'note':'Adaptive independent component selection. Each core has full fixed factorial library; monthly bottom-up unconditional paired incremental selection and top-down conditional on prior-day regime. Trailing 365 days ending seven days before month start, minimum conditional observations, >=20 differential days, conservative 7-day block heuristic threshold. Blend nets both half-sized tactical positions in one live-style simulation, actual modeled transition fees, no splice. 40/80bp per side, actual funding with traded open proxy, continuous equity from Jan2022, November within recent not independent. Training candidate outcomes past matured only, but library historically selected. Carry separate 50/50 initial capital, drift; retrospective spot gap handling. No DSR/PBO/global correction/actual execution/prospective evidence. No deployment.','policies':len(R),'candidate_count':508,'windows':W,'positive_allweather_screen':positive,'results':R,'meta':meta,'selection':logs,'incremental_ci':cis,'hybrid':hybrid}
    (ROOT/'allweather_adaptive_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'policies':len(R),'positive_allweather_screen':positive,'selection_counts':{k:sum(x['bottom']!=str(('none',)) and "'none'" not in x['bottom'] for x in v) for k,v in logs.items()}},indent=2))
if __name__=='__main__':main()
