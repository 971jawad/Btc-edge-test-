"""November 2026 intraday overlay on structural long/short core.
Historical paper research; no frozen modifications. Fixed hypotheses, not untouched OOS.
"""
import numpy as np,datetime as dt,json,math,pathlib,csv,io,zipfile,hashlib
import interrupted_replay as ir
from intraday_funding_audit import funding
from mechanism_discovery_v1 import stats,stamp
from fine_session_discovery_v1 import get
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def roll(x,k):
    z=np.r_[0.,np.cumsum(x,dtype=float)];i=np.arange(len(x));return (z[i+1]-z[np.maximum(0,i+1-k)])/k
def lag(x,k):
    z=np.zeros_like(x);z[k:]=x[:-k];return z
def cat(x,k):return np.where(x>k,2,np.where(x< -k,0,1)).astype(int)
def build(b,fr):
    t=b[:,0].astype(int);o,h,l,c,v,buy=b[:,1:].T
    # Exact structural rule from positive_component_hybrid_v1, completed UTC days.
    D=c[23::24];r=np.r_[0.,np.diff(np.log(D))]
    tr=D>roll(D,180);asym=roll(np.maximum(r,0)**2,30)>1.5*roll(np.minimum(r,0)**2,30)
    long=np.repeat(np.r_[False,tr[:-1]&asym[:-1]],24)[:len(t)]
    cal=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).year%4==2 for x in t])
    w=np.where(cal,-.25,np.where(long,.5,0.));w[:181*24]=0
    log=np.log(c);rr=np.r_[0.,np.diff(log)];vol=np.sqrt(np.maximum(roll(rr*rr,168),1e-10))
    r4=(log-lag(log,4))/np.maximum(vol*2,.001);r24=(log-lag(log,24))/np.maximum(vol*np.sqrt(24),.001)
    flow=roll(2*buy-v,4)/np.maximum(roll(v,4),1)
    loc=(c-l)/np.maximum(h-l,1e-8)
    volstate=cat(np.log(np.sqrt(np.maximum(roll(rr*rr,24),1e-10))/vol),.3)
    # Orient predictors by current structural direction; no future data in inputs.
    d=np.sign(w);z4=lag(r4,1)*d;z24=lag(r24,1)*d;zflow=lag(flow,1)*d;zloc=(lag(loc,1)-.5)*d
    top=cat(z24,1)*27+lag(volstate,1)*9+cat(lag(roll(fr,72)*72,1)*d,.0005)*3+(t%86400)//28800
    bottom=cat(z4,1)*27+cat(zflow,.05)*9+cat(zloc,.2)*3+cat(lag(r4,5)*d,1)
    return w,{'top':top.astype(int),'bottom':bottom.astype(int)},z4,zflow,z24
def predict(b,w,states,s):
    o=b[:,1];d=np.sign(w);p={};count={}
    # Fixed training cutoff Oct 25 for November; rolling 2 years, nonoverlapping 4h labels.
    ids=np.arange(max(181*24,s-168-2*8760),s-168-4,4)
    for key,z in states.items():
        p[key]=np.zeros(len(w));count[key]=np.zeros(len(w))
        for side in (-1,1):
            train=ids[d[ids]==side];test=np.flatnonzero(d==side)
            if len(train)<100:continue
            y=side*(o[train+4]/o[train]-1)
            n=np.bincount(z[train],minlength=81);sums=np.bincount(z[train],weights=y,minlength=81)
            p[key][test]=np.where(n[z[test]]>=30,sums[z[test]]/(n[z[test]]+40),0.)
            count[key][test]=n[z[test]]
    p['blend']=(p['top']+p['bottom'])/2;count['blend']=np.minimum(count['top'],count['bottom'])
    return p,count
def fine_month():
    name='BTCUSDT-5m-2026-11.zip';url='https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/5m/'+name
    raw=get(url);digest=get(url+'.CHECKSUM').decode().split()[0].lower();assert hashlib.sha256(raw).hexdigest()==digest
    rows=[]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
            if r and r[0].isdigit():rows.append((int(r[0])//1000,*map(float,r[1:5])))
    a=np.array(rows);assert len(a)==8640 and np.array_equal(a[:,0],np.arange(stamp('2026-11-01'),stamp('2026-12-01'),300));assert np.all(a[:,3]>0) and np.all(a[:,3]<=np.minimum(a[:,1],a[:,4])) and np.all(a[:,2]>=np.maximum(a[:,1],a[:,4]))
    return a,digest
def sim(b,fr,w,p,count,z4,zflow,z24,s,e,fee,mode,fine=None):
    o=b[:,1];cash=1.;q=core=0.;last=0.;mult=1.;expiry=-1;peak=1.;dd=0.;obsdd=0.;R=[];fund=fees=turn=gross=0.;adjust=trims=adds=restores=corechanges=0;events=[];exposure=[];lastmark=1.
    for i in range(s,e):
        pre=cash+q*o[i];f=q*o[i]*fr[i];cash-=f;fund+=f;eq=cash+q*o[i]
        target=q;why=None
        if i==s or i%24==0 and w[i]!=last:
            last=float(w[i]);core=last*eq/o[i];mult=.5 if mode=='half-core' else 1.;expiry=-1;target=core*mult;why='core';corechanges+=1
        elif i%4==0 and core:
            if mode in ('top','bottom','blend','blend-scale'):
                pred=p[mode.split('-')[0]][i];n=count[mode.split('-')[0]][i]
                # Incremental unit pays two fee sides if later restored. No cheaper fictional fills.
                wanted=mult
                if n>=30 and pred<-(2*fee+.001):wanted=.5
                elif mode=='blend-scale' and n>=30 and pred>2*fee+.001:wanted=1.5
                elif mult!=1 and (i>=expiry or pred* (mult-1)<=0):wanted=1.
                if wanted!=mult:mult=wanted;expiry=i+8;target=core*mult;why='model'
            elif mode in ('shock','shock-flow','shock-restore'):
                # Risk trim after large move against structural direction; not a return forecast.
                if mult==1 and z4[i]<-2. and (mode=='shock' or zflow[i]<-.05):
                    mult=.5;expiry=i+8;target=core*mult;why='shock-trim'
                elif mult<1 and (i>=expiry or (mode=='shock-restore' and z4[i]>.5)):
                    mult=1.;target=core;why='restore'
        if abs(target-q)>1e-14:
            delta=target-q;cost=abs(delta)*o[i]*fee;cash-=delta*o[i]+cost;fees+=cost;turn+=abs(delta)*o[i]/pre
            if why!='core':
                adjust+=1;trims+=int(abs(target)<abs(q));adds+=int(abs(target)>abs(q) and abs(target)>abs(core));restores+=int(abs(target)>abs(q) and abs(target)<=abs(core))
                events.append({'utc':dt.datetime.fromtimestamp(int(b[i,0]),dt.timezone.utc).isoformat(),'why':why,'old_weight':float(q*o[i]/eq),'new_weight':float(target*o[i]/eq)})
            q=target
        # Mark with finer candle extrema and closes for November; same hourly fills across controls.
        bars=fine[(i-s)*12:(i-s+1)*12,1:5] if fine is not None else b[i:i+1,1:5]
        for op,hi,lo,cl in bars:
            high=cash+q*(hi if q>=0 else lo);low=cash+q*(lo if q>=0 else hi);peak=max(peak,high,pre);dd=max(dd,1-low/peak)
            mark=cash+q*cl;lastmark=max(lastmark,mark);obsdd=max(obsdd,1-mark/lastmark)
        gross+=q*(o[i+1]-o[i]);mark=cash+q*o[i+1];exposure.append(abs(q*o[i]/pre))
        # Exact month-end next open, terminal exit cost; no December funding in Nov interval.
        if i==e-1:
            cost=abs(q)*o[i+1]*fee;fees+=cost;turn+=abs(q)*o[i+1]/mark;mark-=cost;cash=mark;q=0.
            dd=max(dd,1-mark/peak);obsdd=max(obsdd,1-mark/lastmark)
        R.append(mark/pre-1)
    y=np.prod(1+np.array(R).reshape(-1,24),1)-1
    total=float(np.prod(1+y)-1);assert abs(total-(gross-fund-fees))<1e-8
    return y,{'return':total,'fees':fees,'funding_paid':fund,'gross_price_pnl':gross,'turnover':turn,'core_changes':corechanges,'overlay_adjustments':adjust,'trims':trims,'adds':adds,'restores':restores,'mean_abs_exposure':float(np.mean(exposure)),'intraday_dd_upper':dd,'observed_close_dd':obsdd,'positive_days':int(np.sum(y>0)),'negative_days':int(np.sum(y<0)),'events':events,'daily_returns':y.tolist()}
def main():
    b=np.array(ir.load());t=b[:,0].astype(int);assert np.all(np.diff(t)==H) and t[0]%86400==0
    # Use complete day prefix for structural signal; include Dec1 opening price separately via full archive.
    n=len(t)//24*24;b=b[:n];t=t[:n];rates,months=funding();fr=np.array([rates.get(int(k),0.) for k in t])
    s=int(np.searchsorted(t,stamp('2026-11-01')));e=int(np.searchsorted(t,stamp('2026-12-01')));assert t[e]-t[s]==720*H and e-s==720
    ev=sorted(k for k in rates if t[s]<=k<t[e]);assert '2026-11' in months and ev and ev[0]-t[s]<=86400 and t[e]-ev[-1]<=86400 and max(np.diff(ev))<=86400
    fine,digest=fine_month();assert np.allclose(fine[::12,1],b[s:e,1],rtol=1e-10,atol=1e-6)
    w,F,z4,zflow,z24=build(b,fr);P,C=predict(b,w,F,s)
    results={};x=np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1
    modes=('baseline','half-core','top','bottom','blend','blend-scale','shock','shock-flow','shock-restore')
    for fee in (.004,.008):
        cost=str(round(fee*10000))+'bp';results[cost]={}
        for mode in modes:
            y,m=sim(b,fr,w,P,C,z4,zflow,z24,s,e,fee,mode,fine);results[cost][mode]={**stats(y,x),**m}
        for mode,m in results[cost].items():m['incremental_return']=m['return']-results[cost]['baseline']['return']
    # Prior fixed calibration window (same code, fit strictly before each calendar month).
    historical={}
    for month in ('2026-08-01','2026-09-01','2026-10-01'):
        d=dt.date.fromisoformat(month);end=(d.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
        l=int(np.searchsorted(t,stamp(month)));r=int(np.searchsorted(t,stamp(end.isoformat())));p,c=predict(b,w,F,l)
        historical[month]={}
        for mode in modes:
            y,m=sim(b,fr,w,p,c,z4,zflow,z24,l,r,.008,mode);historical[month][mode]={k:m[k] for k in ('return','overlay_adjustments','intraday_dd_upper','mean_abs_exposure')}
    out={'note':'Nine fixed policies incl baseline and half-exposure control. Structural signal exact reconstructed prior research, not frozen UDS. Nov1 cash start, Dec1 00 UTC terminal liquidation; 4h decisions on prior completed hourly data; model trained two years ending 7 days+4h before Nov1, state shrinkage, minimum 30. Actual archived funding using traded open mark proxy, 40/80bp per side. 5m OHLC observed close DD and conservative high-low bound; not orderbook or actual fills. Scale variant may raise exposure 50% above core; risk trim changes exposure; compare half-core. Prior months retrospective diagnostic only. November previously used in project, 30 days not proof of alpha. Carry sleeve unchanged and not simulated here; directional return delta contributes half at initial equal sleeve capital. No deployment.','start':'2026-11-01','end_exclusive':'2026-12-01','hourly_bars':e-s,'five_minute_bars':len(fine),'five_minute_sha256':digest,'funding_events':len(ev),'btc_return':float(np.prod(1+x)-1),'structural_targets':{str(k):int(np.sum(w[s:e]==k)) for k in np.unique(w[s:e])},'forecasts':{k:{'max':float(np.max(v[s:e])),'min':float(np.min(v[s:e])),'supported':int(np.sum(C[k][s:e]>=30))} for k,v in P.items()},'results':results,'prior_months':historical}
    (ROOT/'november_intraday_overlay_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps({**{k:v for k,v in out.items() if k!='results'},'results':{c:{k:{z:m[z] for z in ('return','incremental_return','fees','funding_paid','overlay_adjustments','intraday_dd_upper','positive_days','mean_abs_exposure')} for k,m in v.items()} for c,v in results.items()}},indent=2))
if __name__=='__main__':main()
