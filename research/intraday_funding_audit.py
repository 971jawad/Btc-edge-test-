"""Actual historical funding-rate sensitivity and 150-day intraday research.
Uses archived hourly USD-M futures candles, actual archived funding rates,
and hourly opening price proxy for funding mark; not actual fills.
"""
import csv,datetime as dt,hashlib,io,json,math,pathlib,statistics as st,zipfile
import interrupted_replay as ir
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def funding():
    rows={};months=[]
    for p in sorted((ROOT/'archive').glob('fundingRate-*.zip')):
        meta=json.loads(p.with_suffix('.json').read_text())
        if hashlib.sha256(p.read_bytes()).hexdigest()!=meta['sha256']:raise ValueError('funding checksum mismatch')
        month=p.stem.removeprefix('fundingRate-')
        with zipfile.ZipFile(p) as z:
            with z.open(z.namelist()[0]) as f:
                reader=csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig'))
                for r in reader:
                    t=int(r['calc_time'])//1000;rate=float(r['last_funding_rate'])
                    if t%H or not math.isfinite(rate):raise ValueError('funding event not aligned or invalid')
                    if t in rows and rows[t]!=rate:raise ValueError('conflicting funding rates')
                    rows[t]=rate
        months.append(month)
    return rows,set(months)
def run(b,rates,start,end,fee):
    models=ir.MODELS
    a={m:{'cash':1.,'q':0.,'old':None,'expiry':0,'peak':1.,'dd_bound':0.,'funding':0.,'fees':0.,'rows':[]} for m in models}
    for i in range(24*91,len(b)-1):
        t,o,h,l,c,*_=b[i]
        if not start<=t<end:continue
        if b[i+1][0]!=t+H:raise ValueError('gap in selected window')
        sig=ir.signals(b[i-24*91:i])
        for m,x in a.items():
            q=x['q'];cash=x['cash'];pre=cash+q*o
            # Funding at t charged to position held just before t. Opening price is mark proxy.
            fund=q*o*rates.get(t,0.);cash-=fund;x['funding']+=fund
            e=cash+q*o
            w=sig[m];old=x['old']
            if m in ('ABSORB3D-v1','FLOW7D-v1'):
                if t<x['expiry']:w=old
                elif w:x['expiry']=t+(72 if m=='ABSORB3D-v1' else 168)*H
            if m=='MH-CAUSAL-v1' and t%(24*H) and old is not None:w=old
            if w!=old:
                q1=w*e/o
                if w>=0 and q1>q:q1=min(q1,q+max(0.,cash)/(o*(1+fee)))
                cost=abs(q1-q)*o*fee;cash-=(q1-q)*o+cost;q=q1;x['fees']+=cost
            else:cost=0.
            # Worst possible ordering of within-hour extrema: conservative upper bound, not observed path.
            hi=cash+q*(h if q>=0 else l);lo=cash+q*(l if q>=0 else h)
            x['peak']=max(x['peak'],pre,hi)
            x['dd_bound']=max(x['dd_bound'],1-lo/x['peak'])
            nxt=b[i+1][1];mark=cash+q*nxt
            x['rows'].append({'t':t,'ret':mark/pre-1,'benchmark':nxt/o-1,'trade':int(cost>0),'target':w})
            x.update(cash=cash,q=q,old=w)
    return {m:{**ir.metrics(x['rows']),'intrahour_dd_upper_bound':x['dd_bound'],'net_funding_paid_per_initial_equity':x['funding'],'fees_per_initial_equity':x['fees']} for m,x in a.items() if x['rows']}
def main():
    b=ir.load();rates,months=funding()
    if not rates:raise ValueError('no actual funding data')
    # Use latest completed UTC calendar month with archived rates and hourly prices.
    latest=max(months);d=dt.date.fromisoformat(latest+'-01')
    end=int(dt.datetime.combine((d.replace(day=28)+dt.timedelta(days=4)).replace(day=1),dt.time(),dt.timezone.utc).timestamp())
    end=min(end,b[-1][0]);start=end-150*86400
    required={dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime('%Y-%m') for t in range(start,end,H)}
    if not required<=months:raise ValueError('missing funding months in selected interval')
    observed=sorted(t for t in rates if start<=t<end)
    if not observed or observed[0]-start>24*H or end-observed[-1]>24*H or any(y-x>24*H for x,y in zip(observed,observed[1:])):raise ValueError('funding coverage gap')
    out={'start_utc':dt.datetime.fromtimestamp(start,dt.timezone.utc).isoformat(),'end_exclusive_utc':dt.datetime.fromtimestamp(end,dt.timezone.utc).isoformat(),'funding_events':len(observed),'note':'150 days, separate cash start per model, actual archived funding rates with traded open proxy for funding mark, fee scenarios; conservative intrahour DD upper bound, no original strategy reproduction. No full historical OI or executable orderbook.', 'results':{str(int(f*10000))+'bp':run(b,rates,start,end,f) for f in (.004,.008)}}
    (ROOT/'intraday_150d_funding.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':main()
