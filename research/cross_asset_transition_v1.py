"""Cross-asset + volatility-transition + funding persistence research.
Historical paper research only; no frozen edits, no live orders.
"""
import numpy as np, math,json,pathlib,datetime as dt,csv,io,zipfile,hashlib,concurrent.futures as cf
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
import interrupted_replay as ir
from intraday_funding_audit import funding
from cross_market_intraday_v1 import acquire,get
from persistence_relative_state_v1 import inputs,directional,roll,lag
from mechanism_discovery_v1 import stats,boot,reality,stamp
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def asset(symbol,t):
    root=ROOT/'cross_asset_archive';root.mkdir(exist_ok=True)
    months=[f'{y}-{m:02d}' for y in range(2020,2027) for m in range(1,13) if (2020,3)<=(y,m)<(2026,12)]
    def job(month):
        name=f'{symbol}-1h-{month}.zip';p=root/name;side=p.with_suffix('.json')
        url=f'https://data.binance.vision/data/futures/um/monthly/klines/{symbol}/1h/{name}'
        if p.exists() and side.exists():raw=p.read_bytes();sha=json.loads(side.read_text())['sha256']
        else:sha=get(url+'.CHECKSUM').decode().split()[0].lower();raw=get(url)
        assert hashlib.sha256(raw).hexdigest()==sha
        d=dt.date.fromisoformat(month+'-01');e=(d.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
        start=stamp(d.isoformat());end=stamp(e.isoformat());rows={}
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for r in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='utf-8-sig')):
                if not r or not r[0].isdigit():continue
                ts=int(r[0])//1000;v=tuple(float(r[i]) for i in (1,2,3,4,7,10))
                if ts%H or not start<=ts<end or ts in rows or not all(map(math.isfinite,v)) or not 0<v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] or not 0<=v[5]<=v[4]:raise ValueError('bad row '+name)
                rows[ts]=v
        p.write_bytes(raw);side.write_text(json.dumps({'url':url,'sha256':sha,'rows':len(rows),'missing':(end-start)//H-len(rows)})+'\n')
        return rows
    with cf.ThreadPoolExecutor(max_workers=8) as pool:parts=list(pool.map(job,months))
    d={k:v for a in parts for k,v in a.items()};present=np.array([int(x) in d for x in t])
    a=np.array([d.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in t])
    print(symbol,'hours',int(present.sum()),'missing',int((~present).sum()),flush=True)
    return a,present
def features(b,fr,others,valid):
    X,split,reg=inputs(b,fr);c=b[:,4];r=np.r_[0.,np.diff(np.log(c))]
    basevol=np.sqrt(np.maximum(roll(r*r,168),1e-10));cross=[]
    for a in others:
        z=np.log(a[:,3]);rz=np.r_[0.,np.diff(z)]
        mx=roll(r,168);mz=roll(rz,168);cov=roll(r*rz,168)-mx*mz;vx=np.maximum(roll(rz*rz,168)-mz*mz,1e-9)
        beta=np.clip(cov/vx,-2,3);corr=cov/np.sqrt(vx*np.maximum(roll(r*r,168)-mx*mx,1e-9))
        for k in (1,4,12,24):
            br=np.log(c)-lag(np.log(c),k);ar=z-lag(z,k)
            cross.extend([ar/np.maximum(basevol*np.sqrt(k),.001),(br-beta*ar)/np.maximum(basevol*np.sqrt(k),.001)])
        cross.extend([corr,roll(2*a[:,5]-a[:,4],4)/np.maximum(roll(a[:,4],4),1)])
    v4=np.sqrt(np.maximum(roll(r*r,4),1e-10));v24=np.sqrt(np.maximum(roll(r*r,24),1e-10));ratio=v24/basevol
    volatility=[v4/basevol,ratio,ratio-lag(ratio,4),ratio-lag(ratio,24),np.abs(r)/basevol,roll((abs(r)>2*basevol).astype(float),24)]
    # Settled funding only: actual future funding never used for features.
    sums=[roll(fr,k)*k for k in (24,72,168,720)]
    fundingx=sums+[sums[1]-lag(sums[1],72),roll((fr>0).astype(float),168),roll((fr<0).astype(float),168)]
    def align(z):return np.clip(lag(np.column_stack(z),1),-10,10)
    cross=align(cross);volatility=align(volatility);fundingx=align(fundingx)
    # Exclude all inputs after any missing cross-asset hour for 8 days; same eligible dates for matched controls.
    good=lag(roll(valid.astype(float),193),1)>=1-1e-12;good[:2161]=False
    bottom=X[:,:split];top=X[:,split:]
    return {'base':X,'cross':np.column_stack([X,cross]),'vol':np.column_stack([X,volatility]),'fund':np.column_stack([X,fundingx]),'full':np.column_stack([X,cross,volatility,fundingx]),'bottom':np.column_stack([bottom,cross]),'top':np.column_stack([top,volatility,fundingx])},good,reg
def forecast(t,o,F,good,h):
    n=len(t);y=np.zeros(n);y[:-h]=o[h:]/o[:-h]-1
    dates=np.array([dt.datetime.fromtimestamp(int(x),dt.timezone.utc).strftime('%Y-%m') for x in t])
    cuts=np.r_[0,np.flatnonzero(dates[1:]!=dates[:-1])+1,n]
    out={}
    specs=[('linear','base'),('linear','full')]+[('tree',k) for k in F]
    for model,name in specs:
        z=F[name];p=np.zeros(n)
        for l,e in zip(cuts,cuts[1:]):
            if t[l]<stamp('2022-01-01'):continue
            end=l-168-h;ids=np.arange(max(2161,end-8760*2),end,h);ids=ids[good[ids]]
            if len(ids)<300:continue
            sc=StandardScaler().fit(z[ids]);a=sc.transform(z[ids]);x=sc.transform(z[l:e])
            m=Ridge(alpha=len(ids)*.05) if model=='linear' else HistGradientBoostingRegressor(max_iter=30,max_leaf_nodes=7,min_samples_leaf=60,l2_regularization=3.,learning_rate=.07,early_stopping=False,random_state=42)
            m.fit(a,np.clip(y[ids],-.15,.15));p[l:e]=m.predict(x)
        p[~good]=0;out[model+'-'+name]=p
    out['tree-blend']=(out['tree-bottom']+out['tree-top'])/2
    return out
def carry(b,sp,present,fr,s,e,fee,mode):
    # Equal BTC units, 25% initial notional each. Independent sleeve.
    o=b[:,1];p=sp[:,0];dayok=present.reshape(-1,24).all(1);past=lag(roll(fr,720)*720,1)
    cash=1.;q=0.;R=[];fund=bp=fees=turn=0.;entries=0;active=0;maxgross=0.;peak=1.;dd=0.
    for i in range(s,e):
        if not dayok[i//24]:assert q==0;R.append(0.);continue
        pre=cash+q*(p[i]-o[i]);credit=q*o[i]*fr[i];cash+=credit;fund+=credit
        forced=i==e-1 or i%24==23 and not dayok[i//24+1]
        eq=cash+q*(p[i]-o[i]);target=q
        if forced:target=0.
        elif i%24==0:
            want=mode=='always' or (past[i]>0 if q==0 else past[i]>=-.0005)
            if not want:target=0.
            elif q==0 or q*max(p[i],o[i])/eq>.35:target=.25*eq/max(p[i],o[i])
        if q!=target:
            delta=target-q;cost=abs(delta)*(p[i]+o[i])*fee
            cash-=delta*(p[i]-o[i])+cost;fees+=cost;turn+=abs(delta)*(p[i]+o[i])/pre;entries+=int(q==0 and target>0);q=target
        maxgross=max(maxgross,q*(p[i]+o[i])/eq)
        high=cash+q*(sp[i,1]-b[i,3]);low=cash+q*(sp[i,2]-b[i,2]);peak=max(peak,pre,high);dd=max(dd,1-low/peak)
        if q:
            assert present[i+1];mark=cash+q*(p[i+1]-o[i+1]);bp+=q*((p[i+1]-p[i])-(o[i+1]-o[i]));active+=1
        else:mark=cash
        R.append(mark/pre-1)
    y=np.prod(1+np.array(R).reshape(-1,24),axis=1)-1
    assert abs(np.prod(1+y)-1-(fund+bp-fees))<1e-8
    return y,{'entries':entries,'funding_received':fund,'basis_pnl':bp,'fees':fees,'turnover':turn,'active_fraction':active/(e-s),'max_gross_open':maxgross,'intrahour_dd_upper':dd,'excluded_days':int((~dayok[s//24:e//24]).sum())}
def main():
    b=np.array([r for r in ir.load() if r[0]<stamp('2026-12-01')]);t=b[:,0].astype(int);assert np.all(np.diff(t)==H)
    rates,_=funding();fr=np.array([rates.get(int(x),0.) for x in t]);ev=sorted(k for k in rates if t[0]<=k<stamp('2026-12-01'));assert ev and ev[0]-t[0]<=86400 and stamp('2026-12-01')-ev[-1]<=86400 and max(np.diff(ev))<=86400
    eth,ok1=asset('ETHUSDT',t);bnb,ok2=asset('BNBUSDT',t);F,good,reg=features(b,fr,[eth,bnb],ok1&ok2)
    spot=acquire();present=np.array([int(x) in spot for x in t]);sp=np.array([spot.get(int(x),(1.,1.,1.,1.,0.,0.)) for x in t])
    W={k:(int(np.searchsorted(t,stamp(l))),int(np.searchsorted(t,stamp(r)))) for k,(l,r) in {'dev':('2022-01-01','2022-12-25'),'validation':('2023-01-08','2024-12-25'),'recent':('2025-01-08','2026-11-30')}.items()}
    X={k:np.prod((b[s+1:e+1,1]/b[s:e,1]).reshape(-1,24),1)-1 for k,(s,e) in W.items()}
    R={};Y={};diagnostics={}
    for h in (4,24):
        pred=forecast(t,b[:,1],F,good,h)
        for name,p in pred.items():
            diagnostics[f'{h}h-{name}']={}
            for k,(s,e) in W.items():
                ids=np.arange(s,e-h,h);ids=ids[good[ids]];z=b[ids+h,1]/b[ids,1]-1;pp=p[ids]
                diagnostics[f'{h}h-{name}'][k]={'n':len(ids),'mse':float(np.mean((z-pp)**2)),'zero_mse':float(np.mean(z*z)),'correlation':float(np.corrcoef(z,pp)[0,1]) if np.std(pp)>0 else None,'directional_payoff':float(np.mean(np.sign(pp)*z))}
            for policy in ('netted','hysteresis','incremental'):
                for side in ('both','long','short'):
                    key=f'{h}h-{name}-{policy}-{side}';R[key]={};Y[key]={}
                    for fee in (0.,.004,.008):
                        cost=str(round(fee*10000))+'bp';R[key][cost]={};Y[key][cost]={}
                        for k,(s,e) in W.items():
                            y,m=directional(b,fr,p,reg,s,e,h,policy,fee,side);R[key][cost][k]={**stats(y,X[k]),**m};Y[key][cost][k]=y
        print('completed',h,flush=True)
    # Carry only and predetermined 50/50 capital split; no daily rebalancing or hidden capital injection.
    for mode in ('always','30d-hysteresis'):
        key='carry-'+mode;R[key]={};Y[key]={}
        for fee in (0.,.004,.008):
            cost=str(round(fee*10000))+'bp';R[key][cost]={};Y[key][cost]={}
            for k,(s,e) in W.items():
                y,m=carry(b,sp,present,fr,s,e,fee,mode);R[key][cost][k]={**stats(y,X[k]),**m};Y[key][cost][k]=y
    # Matched hybrid against equal capital cash+directional and cash+carry controls.
    keys=[f'{h}h-tree-{z}-{policy}-both' for h in (4,24) for z in ('base','full','blend') for policy in ('hysteresis','incremental')]
    for key in keys:
        for mode in ('cash','carry-always','carry-30d-hysteresis'):
            name='half-'+key+'+'+mode;R[name]={};Y[name]={}
            for cost in ('0bp','40bp','80bp'):
                R[name][cost]={};Y[name][cost]={}
                for k in W:
                    d=Y[key][cost][k];c=np.zeros_like(d) if mode=='cash' else Y[mode][cost][k]
                    D=np.r_[1.,np.cumprod(1+d)];C=np.r_[1.,np.cumprod(1+c)];wealth=.5*(D+C);y=wealth[1:]/wealth[:-1]-1
                    R[name][cost][k]={**stats(y,X[k]),'entries':R[key][cost][k]['entries']+(0 if mode=='cash' else R[mode][cost][k]['entries']),'directional_total_contribution':float(.5*(D[-1]-1)),'carry_total_contribution':float(.5*(C[-1]-1))};Y[name][cost][k]=y
    N=len(R)
    for v in R.values():
        for m in v['80bp'].values():
            h=m['hac30'];m['batch_p']=min(1.,N*.5*math.erfc(h/math.sqrt(2))) if h is not None else None
    shortlist=sorted([k for k,v in R.items() if v['80bp']['dev']['entries']>=20 and v['80bp']['dev']['cagr']>0 and (v['80bp']['dev']['hac30'] or 0)>0],key=lambda k:R[k]['80bp']['dev']['hac30'],reverse=True)[:8]
    ci={};rc={}
    for k in W:
        rc[k]=reality(np.array([v['80bp'][k] for v in Y.values()]),X[k])
        for name in list(dict.fromkeys(shortlist+['carry-always','carry-30d-hysteresis'])):ci.setdefault(name,{})[k]=boot(Y[name]['80bp'][k],X[k])
    passes=[n for n in shortlist if all(R[n]['80bp'][k]['cagr']>0 and R[n]['80bp'][k]['alpha']>0 and R[n]['80bp'][k]['entries']>=20 and R[n]['80bp'][k]['batch_p'] is not None and R[n]['80bp'][k]['batch_p']<.05 and ci[n][k]['30'][0]>0 for k in ('validation','recent'))]
    effects={}
    for label,base,alt in [('cross','tree-base','tree-cross'),('volatility','tree-base','tree-vol'),('funding','tree-base','tree-fund'),('joint','tree-base','tree-full'),('nonlinear','linear-full','tree-full'),('blend','tree-full','tree-blend')]:
        pairs=[(k,k.replace(base,alt,1)) for k in R if k[0].isdigit() and base in k];pairs=[(a,b) for a,b in pairs if b in R]
        effects[label]={p:{'pairs':len(pairs),'gross_alpha_delta':float(np.mean([R[b]['0bp'][p]['alpha']-R[a]['0bp'][p]['alpha'] for a,b in pairs])),'net_alpha_delta':float(np.mean([R[b]['80bp'][p]['alpha']-R[a]['80bp'][p]['alpha'] for a,b in pairs])),'turnover_delta':float(np.mean([R[b]['80bp'][p]['turnover']-R[a]['80bp'][p]['turnover'] for a,b in pairs]))} for p in W}
    note='New retrospective matched-component study. ETH and BNB futures checksum archives March 2020 onward (January–February intentionally unrequested to avoid pre-listing gaps); feature gaps exclude new forecasts, existing hysteresis may hold during missing observations. All inputs from completed hours; monthly fit 2y trailing, nonoverlapping labels, 7d+label embargo. 4h and 24h forecasts, 25% nominal directional cap, persistent and incremental policies inherited unchanged. 0/40/80bp each side plus settled funding, traded open proxy. Carry independent 25% each leg, risk cap review daily, actual funding cash reconciliation, retrospective pre-gap flatten. Combined sleeves split initial capital 50/50 with no rebalancing. Reused windows, not untouched, no actual fills or global correction; no margin segregation or liquidation model. No deployment.'
    out={'note':note,'count':N,'hours':len(t),'asset_archive_start':'2020-03-01','missing_includes_unrequested_warmup':True,'missing':{'eth':int((~ok1).sum()),'bnb':int((~ok2).sum()),'spot':int((~present).sum())},'eligible':int(good.sum()),'effects':effects,'diagnostics':diagnostics,'shortlist':shortlist,'passes':passes,'reality':rc,'bootstrap':ci,'results':R}
    (ROOT/'cross_asset_transition_v1.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    summary={k:v for k,v in out.items() if k not in ('results','diagnostics')}
    summary['leaders']={label:[{'name':k,'metrics':R[k]['80bp']} for k in sorted([k for k in R if fn(k) and R[k]['80bp']['recent']['entries']>=10],key=lambda k:R[k]['80bp']['recent']['alpha'],reverse=True)[:4]] for label,fn in [('directional',lambda k:k[0].isdigit()),('hybrid',lambda k:k.startswith('half-'))]}
    summary['carry']={k:R[k]['80bp'] for k in ('carry-always','carry-30d-hysteresis')}
    summary['positive_all']=[k for k,v in R.items() if all(v['80bp'][p]['alpha']>0 and v['80bp'][p]['cagr']>0 for p in W)]
    summary['forecast_comparison']={k:v for k,v in diagnostics.items() if '24h-' in k}
    (ROOT/'cross_asset_transition_summary_v1.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n');print(json.dumps(summary,indent=2,allow_nan=False))
if __name__=='__main__':main()
