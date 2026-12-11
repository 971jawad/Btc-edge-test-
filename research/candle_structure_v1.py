"""Candle structure discovery v1. New research only; no orders or changes to frozen baselines.
Top-down completed daily/4h context; bottom-up candle morphology and sequences.
Hourly official futures OHLC and settled funding, independent chronological evaluation.
"""
import numpy as np, json, math, pathlib, datetime as dt
import interrupted_replay as ir
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def lag(a,k):
    z=np.zeros_like(a);z[k:]=a[:-k];return z
def roll(a,k):
    s=np.r_[0.,np.cumsum(a,dtype=float)];i=np.arange(len(a));return (s[i+1]-s[np.maximum(0,i+1-k)])/k
def extrema(a,k,fn):
    z=np.zeros_like(a)
    z[k:]=fn(np.lib.stride_tricks.sliding_window_view(a,k)[:-1],axis=1)
    return z
def build(b):
    t=b[:,0].astype(np.int64);o,h,l,c,v,buy=b[:,1:].T
    span=np.maximum(h-l,1e-8);body=abs(c-o)/span;loc=(c-l)/span
    lower=(np.minimum(o,c)-l)/span;upper=(h-np.maximum(o,c))/span
    direction=np.sign(c-o);r=np.log(c)-lag(np.log(c),1);r[0]=0
    atr=roll(span/c,24);wide=span/c>1.3*atr;vol=v>1.4*roll(v,72)
    flow=(2*buy-v)/np.maximum(v,1);p4=c/np.maximum(lag(c,4),1)-1
    hi12=extrema(h,12,np.max);lo12=extrema(l,12,np.min)
    hi24=extrema(h,24,np.max);lo24=extrema(l,24,np.min)
    # Each pattern's inputs are the completed signal candle and earlier bars.
    def dual(up,dn):return np.where(up&~dn,1,np.where(dn&~up,-1,0))
    pat={
    'wick-rejection':dual((lower>.55)&(loc>.7)&wide,(upper>.55)&(loc<.3)&wide),
    'sweep-reclaim':dual((l<lo12)&(c>lo12)&(loc>.65),(h>hi12)&(c<hi12)&(loc<.35)),
    'engulfing':dual((direction>0)&(lag(direction,1)<0)&(o<=lag(c,1))&(c>=lag(o,1))&(body>.65),(direction<0)&(lag(direction,1)>0)&(o>=lag(c,1))&(c<=lag(o,1))&(body>.65)),
    'inside-expansion':dual((lag(h,1)<lag(h,2))&(lag(l,1)>lag(l,2))&(c>lag(h,2))&(body>.65),(lag(h,1)<lag(h,2))&(lag(l,1)>lag(l,2))&(c<lag(l,2))&(body>.65)),
    'three-bar-reversal':dual((lag(direction,2)<0)&(lag(body,1)<.3)&(direction>0)&(c>lag(o,2)),(lag(direction,2)>0)&(lag(body,1)<.3)&(direction<0)&(c<lag(o,2))),
    'absorption-wick':dual((lower>.35)&(loc>.65)&vol&(flow<-.08),(upper>.35)&(loc<.35)&vol&(flow>.08)),
    'effort-no-result':dual((p4<-.015)&vol&(body<.3)&(loc>.65)&(flow<-.08),(p4>.015)&vol&(body<.3)&(loc<.35)&(flow>.08)),
    'breakout-retest':dual((lag(c,1)>lag(hi24,1))&(l<=lag(hi24,1)*1.003)&(c>lag(hi24,1))&(loc>.65),(lag(c,1)<lag(lo24,1))&(h>=lag(lo24,1)*.997)&(c<lag(lo24,1))&(loc<.35)),
    'range-displacement':dual(wide&(body>.8)&(c>hi12)&(flow>.08),wide&(body>.8)&(c<lo12)&(flow<-.08)),
    'exhaustion':dual((p4<-.025)&wide&vol&(loc>.7),(p4>.025)&wide&vol&(loc<.3))}
    # Top-down context derived only from completed UTC daily / 4-hour candles.
    d=np.zeros(len(t));f=np.zeros(len(t));volreg=np.zeros(len(t));ds=[];fs=[]
    for i in range(len(t)):
        if i and t[i]%86400==0:
            ds.append(c[i-1])
        if i and t[i]%(4*H)==0:
            fs.append(c[i-1])
        if len(ds)>=30:
            d[i]=np.sign(ds[-1]-np.mean(ds[-30:]))
        if len(fs)>=12:
            f[i]=np.sign(fs[-1]-np.mean(fs[-12:]))
        if i>=720:volreg[i]=atr[i-1]/max(np.mean(atr[i-720:i]),1e-8)
    reg=np.where(d==f,d,0)
    return {k:lag(x,1).astype(int) for k,x in pat.items()},reg,volreg,lag(atr,1)
def run(b,fr,s,e,signal,reg,volreg,atr,side,gate,exit_mode,fee):
    t=b[:,0].astype(np.int64);o,h,l,c=b[:,1:5].T
    cash=1.;q=0.;entry=0.;entryeq=1.;expiry=-1;stop=take=0.;entries=0;peak=1.;dd=0.;funds=fees=0.;R=[];X=[];net=[];gross=[];directions=[0,0]
    for i in range(s,e):
        pre=cash+q*o[i]
        f=q*o[i]*fr[i];cash-=f;funds+=f
        closed=False
        # Exit by time or adverse opening gap. No same-bar re-entry.
        if q and (i>=expiry or i==e-1 or (q>0 and o[i]<=stop) or (q<0 and o[i]>=stop)):
            px=o[i];cost=abs(q)*px*fee;cash+=q*px-cost;fees+=cost
            gross.append(np.sign(q)*(px/entry-1));net.append(cash/entryeq-1);q=0.;closed=True
        direction=int(signal[i])
        if not q and not closed and i+24<e and direction and (side=='both' or (side=='long' and direction>0) or (side=='short' and direction<0)):
            allowed=gate=='none' or (gate=='trend' and direction==reg[i]) or (gate=='reversal' and direction==-reg[i]) or (gate=='range' and reg[i]==0) or (gate=='highvol' and volreg[i]>1.25)
            if allowed:
                entry=o[i];entryeq=cash;q=.25*direction*cash/entry;cost=abs(q)*entry*fee;cash-=q*entry+cost;fees+=cost;entries+=1;directions[int(direction<0)]+=1
                if exit_mode=='time6':expiry=i+6;stop=0 if q>0 else float('inf');take=float('inf') if q>0 else 0
                elif exit_mode=='time24':expiry=i+24;stop=0 if q>0 else float('inf');take=float('inf') if q>0 else 0
                elif exit_mode=='atr':
                    risk=max(.012,min(.04,2*atr[i]));stop=entry*(1-direction*risk);take=entry*(1+direction*2.5*risk);expiry=i+24
                else:stop=entry*(1-direction*.012);take=entry*(1+direction*.035);expiry=i+24
        if q:
            # Conservative intrahour drawdown: full-bar extrema may include post-exit movement.
            upper=cash+q*(h[i] if q>0 else l[i]);lower=cash+q*(l[i] if q>0 else h[i]);peak=max(peak,pre,upper);dd=max(dd,1-lower/peak)
            hitstop=l[i]<=stop if q>0 else h[i]>=stop
            hittake=h[i]>=take if q>0 else l[i]<=take
            if hitstop or hittake:
                px=(min(o[i],stop) if q>0 else max(o[i],stop)) if hitstop else take
                cost=abs(q)*px*fee;cash+=q*px-cost;fees+=cost
                gross.append(np.sign(q)*(px/entry-1));net.append(cash/entryeq-1);q=0.
        end=cash+q*o[i+1];peak=max(peak,end);dd=max(dd,1-end/peak)
        R.append(end/pre-1);X.append(o[i+1]/o[i]-1)
    y=np.prod(1+np.array(R).reshape(-1,24),axis=1)-1;x=np.prod(1+np.array(X).reshape(-1,24),axis=1)-1
    return y,x,{**stats(y,x),'entries':entries,'long_entries':directions[0],'short_entries':directions[1],'intrahour_dd_upper':dd,'mean_gross_notional':float(np.mean(gross)) if gross else None,'mean_net_account':float(np.mean(net)) if net else None,'win_rate':float(np.mean(np.array(net)>0)) if net else None,'fees':fees,'funding_paid':funds}
def main():
    b=np.array(ir.load());t=b[:,0].astype(np.int64);assert np.all(np.diff(t)==H);rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t])
    patterns,reg,vr,atr=build(b)
    windows={'dev':('2020-05-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-12-01')}
    W={k:(np.searchsorted(t,stamp(s)),np.searchsorted(t,stamp(e))) for k,(s,e) in windows.items()}
    for s,e in W.values():
        assert (e-s)%24==0
        ev=sorted(k for k in rates if t[s]<=k<t[e]);assert ev and ev[0]-t[s]<=24*H and t[e]-ev[-1]<=24*H and max(np.diff(ev))<=24*H
    # First-stage component library: 10 patterns * 3 sides * 4 context gates * 4 exits = 480.
    # High-volatility gate used in independent discovery below via additional fixed configs.
    specs=[(p,side,g,ex) for p in patterns for side in ('long','short','both') for g in ('none','trend','reversal','range') for ex in ('time6','time24','atr','fixed')]
    specs += [(p,'both','highvol',ex) for p in patterns for ex in ('time6','time24','atr','fixed')]
    results={};vectors={};specmap={}
    for p,side,g,ex in specs:
        key=f'{p}-{side}-{g}-{ex}';specmap[key]=(p,side,g,ex);results[key]={};vectors[key]={}
        for name,(s,e) in W.items():
            y,x,m=run(b,fr,s,e,patterns[p],reg,vr,atr,side,g,ex,.008);results[key][name]=m;vectors[key][name]=y
        if len(results)%40==0:print('completed',len(results),flush=True)
    N=len(results)
    for z in results.values():
        for m in z.values():
            h=m['hac30'];m['batch_bonferroni_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    # Predeclared development shortlist only, then inspect validation and recent. Also report gross and normal costs.
    def score(k):
        m=results[k]['dev'];return m['hac30'] if m['entries']>=30 and m['cagr']>0 and m['hac30'] is not None else -1e6
    shortlist=[k for k in sorted(results,key=score,reverse=True)[:12] if score(k)>0]
    normal={};ci={};rc={}
    for k in shortlist:
        p,side,g,ex=specmap[k];normal[k]={};ci[k]={}
        for name,(s,e) in W.items():
            y,x,m=run(b,fr,s,e,patterns[p],reg,vr,atr,side,g,ex,.004);normal[k][name]=m
            ci[k][name]=boot(vectors[k][name],x)
    for name,(s,e) in W.items():
        x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
        rc[name]=reality(np.array([v[name] for v in vectors.values()]),x)
    passes=[k for k in shortlist if all(results[k][p]['entries']>=30 and results[k][p]['cagr']>0 and results[k][p]['alpha']>0 and results[k][p]['batch_bonferroni_p'] is not None and results[k][p]['batch_bonferroni_p']<.05 and ci[k][p]['30'][0]>0 for p in ('validation','recent'))]
    out={'note':'520 fixed candle hypotheses, separate long/short/both, top-down context from completed UTC daily and 4h candles, bottom-up hourly patterns. Independent cash starts, next-hour open proxy, 25% notional, actual archived funding with open mark proxy, 80bp each side for all candidates; 40bp on development shortlist. Stop-first ambiguous bar; full-bar DD conservative. No actual orderbook execution or untouched holdout. Within-batch correction only. No deployment.', 'source_hours':len(t),'count':N,'windows':windows,'shortlist':shortlist,'normal_cost_shortlist':normal,'bootstrap':ci,'reality':rc,'passes':passes,'results':results}
    (ROOT/'candle_structure_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in out.items() if k not in ('results','normal_cost_shortlist','bootstrap')},indent=2))
if __name__=='__main__':main()
