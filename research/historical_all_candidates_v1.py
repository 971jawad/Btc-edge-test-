"""Historical extension of exact 508 factorial, 29 focused strategies, 16 adaptive policies.
No threshold changes; 2017–22 reused historical evidence, not prospective.
"""
import numpy as np, math, json, pathlib
import historical_2017_2022_v1 as hist
import allweather_adaptive_v1 as ad
import positive_component_hybrid_v1 as pos
from allweather_components_v1 import features,replay,ci_delta,regime_stats
from cross_asset_transition_v1 import carry
from mechanism_discovery_v1 import stats,stamp,boot
from intraday_funding_audit import funding
import interrupted_replay as ir
ROOT=pathlib.Path(__file__).resolve().parent
def specs(C,S):
    return [(c,'none','any',0.,8,'full') for c in C]+[(c,z,g,a,h,m) for c in C for z in S if z!='none' for g in ('any','trend','range') for a in (.0625,.125) for h in (8,24) for m in ('full','trim') if not(c=='cash' and m=='trim')]
def name(s):return '|'.join(map(str,s))
def result(y,x,base=None):
    m=stats(y,x);m['total_return']=float(np.prod(1+y)-1);m['positive_weeks']=float(np.mean([np.prod(1+y[i:i+7])>1 for i in range(0,len(y),7)]))
    if base is not None:
        m['incremental_total_return']=float(np.prod(1+y)-np.prod(1+base));m['incremental_annual_mean']=float((y-base).mean()*365)
    return m
def summarize_grid(Y,X,sp,meta,reg):
    names=list(map(name,sp));bi={v[0]:i for i,v in enumerate(sp) if v[1]=='none'}
    R={}
    for i,k in enumerate(names):
        base=Y[bi[sp[i][0]]];m=result(Y[i],X,base)
        m.update(meta[i]);m['regimes']=regime_stats(Y[i],X,reg,base)
        R[k]=m
    return R
def paired(R,sp):
    lookup={v:name(v) for v in sp};out={}
    for label,i,a,b in [('trend_gate',2,'any','trend'),('range_gate',2,'any','range'),('longer_hold',4,8,24),('size',3,.0625,.125),('trim_only',5,'full','trim')]:
        pairs=[]
        for v in sp:
            if v[1]=='none' or v[i]!=a:continue
            w=list(v);w[i]=b;w=tuple(w)
            if w in lookup:pairs.append((name(v),name(w)))
        out[label]={'pairs':len(pairs),'incremental_annual_mean_delta':float(np.mean([R[b]['incremental_annual_mean']-R[a]['incremental_annual_mean'] for a,b in pairs]))}
    return out
def combine(a,c):
    A=np.r_[1.,np.cumprod(1+a)];B=np.r_[1.,np.cumprod(1+c)];v=(A+B)/2;return v[1:]/v[:-1]-1
def main():
    rows,manifest=hist.spotdata()
    # Reuse exact earlier historical spot setup through the original function body,
    # stopping before its ten-policy loop. No change to rules or gap treatment.
    import inspect
    code=inspect.getsource(hist.spot)
    code=code[:code.index('    out={}')]+ '    return b,C,S,g,v,present,dayok\n'
    code=code.replace('def spot():','def setup():').replace('    rows,manifest=spotdata()','    rows=SPOT_ROWS')
    ns=dict(vars(hist));ns['SPOT_ROWS']=rows;exec(code,ns)
    sb,SC,SS,sg,sv,present,dayok=ns['setup']()
    st=sb[:,0].astype(int);sp=specs(SC,SS);assert len(sp)==508
    output={'note':'Exact library and original execution policies; two fee levels. Earlier spot proxy uses prior-day Bitstamp structural context, adverse 3bp/day short financing, historical pre-gap flatten/restarters and excluded days. Actual futures July2020 onward; carry uses exact original 25% each leg and drift cap; fixed 50/50 initial sleeves, no rebalance. Adaptive continuous start Jan2021 with training from Aug2020, same selection rule, initial abstention until history sufficient. No pre-futures carry simulated. Reused history; no prospective proof, actual fills or full global multiplicity. No deployment.','spot_manifest':manifest,'grid_spot':{},'grid_futures':{},'focused':{},'adaptive':{}}
    for p,l,r in [('2017partial-2019','2017-08-26','2020-01-01'),('2017partial-2022','2017-08-26','2023-01-01')]:
        s,e=np.searchsorted(st,[stamp(l),stamp(r)]);n=(e-s)//24
        good=dayok[s//24:e//24].copy() & present[s+24:e+24:24]
        cuts=np.flatnonzero(np.diff(np.r_[False,good,False].astype(int)));X=np.zeros(n)
        out={'excluded_days':int((~good).sum()),'missing_hours':int((~present[s:e]).sum())}
        for fee in (.004,.008):
            Y=np.zeros((len(sp),n));M=[{'overlay_changes':0,'changes':0} for _ in sp]
            for a,z in zip(cuts[::2],cuts[1::2]):
                u,w=s+24*a,s+24*z
                yy,mm=hist.spot_replay(sb,np.zeros(len(sb)),SC,SS,sg,sv,u,w,fee,sp);Y[:,a:z]=yy
                X[a:z]=np.prod((sb[u+1:w+1,1]/sb[u:w,1]).reshape(-1,24),1)-1
                for i,m in enumerate(mm):
                    for k in M[i]:M[i][k]+=m[k]
            R=summarize_grid(Y,X,sp,M,sg[s:e:24]);out[str(round(fee*10000))+'bp']={'results':R,'effects':paired(R,sp)}
        output['grid_spot'][p]=out;print('spot',p,flush=True)
    b=np.array(ir.load());b=b[:len(b)//24*24];t=b[:,0].astype(int);assert np.all(np.diff(t)==3600)
    rates,_=funding();fr=np.array([rates.get(int(k),0.) for k in t]);C=hist.core(b);S,g,v=features(b,fr);S['none']=np.zeros(len(b),int);sp=specs(C,S)
    psp=np.array([rows.get(int(k),(1.,1.,1.,1.,0.,0.)) for k in t]);ok=np.array([int(k) in rows for k in t])
    signals,vol,imp=pos.build(b)
    for p,l,r in [('2020H2-2022','2020-07-01','2023-01-01'),('2020H2','2020-07-01','2021-01-01'),('2021','2021-01-01','2022-01-01'),('2022','2022-01-01','2023-01-01')]:
        s,e=np.searchsorted(t,[stamp(l),stamp(r)]);X=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
        ev=sorted(k for k in rates if t[s]<=k<t[e]);assert ev and ev[0]-t[s]<=86400 and t[e]-ev[-1]<=86400 and max(np.diff(ev))<=86400
        output['grid_futures'][p]={};output['focused'][p]={}
        for fee in (.004,.008):
            cost=str(round(fee*10000))+'bp'
            Y,M=replay(b,fr,C,S,g,v,s,e,fee,sp);R=summarize_grid(Y,X,sp,M,g[s:e:24]);output['grid_futures'][p][cost]={'results':R,'effects':paired(R,sp)}
            cy,cm=carry(b,psp,ok,fr,s,e,fee,'always');F={'carry':{**result(cy,X),**cm}};Z={}
            for k,w in signals.items():
                for policy in ('base','vol','timing'):
                    key=k+'-'+policy;y,m=pos.sim(b,fr,w,vol,imp,s,e,fee,policy);Z[key]=y;F[key]={**result(y,X),**m}
            for key in ('trend-asym__calendar-base','trend-asym__calendar-trend-base','trend-asym__calendar-vol','trend-asym__calendar-timing','calendar__calendar-vol'):
                for second in ('carry','cash'):
                    y=combine(Z[key],cy if second=='carry' else np.zeros_like(cy));base=combine(Z[key],np.zeros_like(cy));F['half-'+key+'+'+second]=result(y,X,base)
            assert len(F)==29
            output['focused'][p][cost]=F
        print('futures',p,flush=True)
    # Exact adaptive engine, earlier chronological start, 7-day embargo retained.
    start,s,e=np.searchsorted(t,[stamp('2020-08-01'),stamp('2021-01-01'),stamp('2023-01-01')])
    X=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
    for fee in (.004,.008):
        cost=str(round(fee*10000))+'bp';A={};cy,cm=carry(b,psp,ok,fr,s,e,fee,'always')
        for c in C:
            lib=[z for z in sp if z[0]==c];train,_=replay(b,fr,C,S,g,v,start,e,fee,lib)
            plan,log=ad.schedules(t,g,train,lib,start,s,e)
            base=None
            for mode in ('baseline','bottom','top','blend'):
                y,m=ad.simulate(b,fr,C[c],S,g,lib,plan,start,s,e,fee,mode)
                if base is None:base=y
                z=combine(y,cy);ctrl=combine(base,cy)
                A[c+'-'+mode]={**result(y,X,base),**m,'carry_hybrid':result(z,X,ctrl),'selected_months_bottom':sum("'none'" not in x['bottom'] for x in log),'selected_months_top':sum(any("'none'" not in q for q in x['top'].values()) for x in log)}
        output['adaptive'][cost]=A;print('adaptive',cost,flush=True)
    # Compact summary and complete results. No selection on historical windows.
    summ={'note':output['note'],'grid':{},'focused':output['focused'],'adaptive':output['adaptive']}
    for family in ('grid_spot','grid_futures'):
        summ['grid'][family]={}
        for p,v in output[family].items():
            R=v['80bp']['results'];active=[(k,m) for k,m in R.items() if '|none|' not in k and m['overlay_changes']>0]
            summ['grid'][family][p]={'count':len(R),'active_positive':sum(m['incremental_total_return']>1e-10 for k,m in active),'active_total':len(active),'effects':v['80bp']['effects'],'leaders':sorted(active,key=lambda x:x[1]['incremental_total_return'],reverse=True)[:5],'fixed':{k:R[k] for k in hist.NAMES},'extra_november_winner':R['trend-short|pullback|range|0.125|8|full']}
    def dump(p,z):p.write_text(json.dumps(z,indent=2,allow_nan=False,default=lambda v:v.item() if isinstance(v,np.generic) else str(v))+'\n')
    dump(ROOT/'historical_all_candidates_v1.json',output);dump(ROOT/'historical_all_candidates_summary_v1.json',summ)
if __name__=='__main__':main()
