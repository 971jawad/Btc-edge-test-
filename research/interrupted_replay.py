"""Research successors, NOT recovered originals. Causal hourly walk-forward replay.
Use official futures hourly candles from research/archive; no broker order API.
Entry at next hourly open, cost per side, adverse funding proxy, no same-bar signal.
"""
import csv,datetime as dt,glob,hashlib,json,math,statistics as st,zipfile,io,pathlib
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
MODELS=('MH-CAUSAL-v1','BREAKOUT-CAUSAL-v1','SHORT4H1H-v1','ABSORB3D-v1','FLOW7D-v1','CASH','BUYHOLD')
def load():
    rows={}
    for p in sorted((ROOT/'archive').glob('klines-*.zip')):
        meta=json.loads(p.with_suffix('.json').read_text())
        if hashlib.sha256(p.read_bytes()).hexdigest()!=meta['sha256']:raise ValueError('archive hash mismatch')
        with zipfile.ZipFile(p) as z:
            with z.open(z.namelist()[0]) as f:
                for r in csv.reader(io.TextIOWrapper(f,encoding='utf-8-sig')):
                    if not r or not r[0].isdigit():continue
                    t=int(r[0])//1000
                    b=(t,*map(float,r[1:5]),float(r[7]),float(r[10]))
                    if t in rows and rows[t]!=b:raise ValueError('conflicting official bars')
                    rows[t]=b
    return [rows[t] for t in sorted(rows)]
def signals(b):
    # Each input ends before decision. No unfinished candles.
    if len(b)<24*91 or any(y[0]-x[0]!=H for x,y in zip(b[-24*91:],b[-24*91+1:])):raise ValueError('insufficient contiguous history')
    c=[r[4] for r in b]; p=c[-1]; t=b[-1][0]+H
    d=[c[-1-i*24] for i in range(91)]
    trend=p>st.fmean(d[:90]); r7=p/d[7]-1;r30=p/d[30]-1
    r4=p/c[-5]-1;r1=p/c[-2]-1
    # Separate hypotheses, fixed thresholds; no optimizing on the evaluation window.
    mh=.5 if trend and r7>0 and r30>0 else -.25 if not trend and r7<0 and r30<0 else 0.
    high=max(x[2] for x in b[-25:-1]);low=min(x[3] for x in b[-25:-1])
    flow24=sum(2*x[6]-x[5] for x in b[-24:]);flow72=sum(2*x[6]-x[5] for x in b[-72:])
    breakout=.25 if p>high and flow24>0 else -.25 if p<low and flow24<0 else 0.
    short=-.25 if r4<0 and r1<0 and not trend else 0.
    absorb=.25 if flow72>0 and p<c[-73] else 0.
    flow=.25 if flow24>0 and flow72>0 and p<c[-73] else 0.
    return {'MH-CAUSAL-v1':mh,'BREAKOUT-CAUSAL-v1':breakout,'SHORT4H1H-v1':short,'ABSORB3D-v1':absorb,'FLOW7D-v1':flow,'CASH':0.,'BUYHOLD':1.}
def replay(b,fee):
    # Split on gaps; no synthetic bars; independent start cash per contiguous segment.
    out={m:[] for m in MODELS}
    segment=[]
    def run(s):
        if len(s)<24*92:return
        acct={m:[1.,0.,0.,None,0] for m in MODELS} # cash, units, prior equity, old target, hold expiry
        for i in range(24*91,len(s)-1):
            t,o,*_=s[i]; close=s[i][4]
            hist=s[i-24*91:i]
            sig=signals(hist)
            for m,a in acct.items():
                cash,q,_,old,expiry=a
                w=sig[m]
                # Fixed holds for absorption and flow; no early renewal, no fictitious round trip.
                if m in ('ABSORB3D-v1','FLOW7D-v1'):
                    if t<expiry:w=old
                    elif w:expiry=t+(72 if m=='ABSORB3D-v1' else 168)*H
                if m=='MH-CAUSAL-v1' and t%(24*H) and old is not None:w=old
                e=cash+q*o
                if e<=0:raise ValueError('nonpositive equity')
                cost=0.; changed=(old!=w)
                if changed:
                    target=w*e/o
                    # Fully invested long cannot borrow for fees.
                    if target>q and w>=0:target=min(target,q+max(0.,cash)/(o*(1+fee)))
                    cost=abs(target-q)*o*fee;cash-=(target-q)*o+cost;q=target
                funding=max(0.,-q)*o*.0003/24;cash-=funding
                mark=cash+q*s[i+1][1]
                out[m].append({'t':t,'ret':mark/e-1,'benchmark':s[i+1][1]/o-1,'turnover':cost/fee/e,'trade':int(changed and abs(w-(old or 0))>0),'target':w})
                a[:]=[cash,q,mark,w,expiry]
    for r in b:
        if segment and r[0]!=segment[-1][0]+H:run(segment);segment=[]
        segment.append(r)
    run(segment)
    return out
def metrics(rows):
    if not rows:return None
    r=[x['ret'] for x in rows]; x=[z['benchmark'] for z in rows]; n=len(r);m=st.fmean(r);sd=st.pstdev(r);xm=st.fmean(x);v=sum((u-xm)**2 for u in x)
    beta=sum((u-xm)*(y-m) for u,y in zip(x,r))/v if v else 0.
    residual=[y-beta*u for y,u in zip(r,x)];a=st.fmean(residual);z=[u-a for u in residual]
    def hac(lag):
        lag=min(lag,n-1);g=sum(u*u for u in z)/n
        for k in range(1,lag+1):g+=2*(1-k/(lag+1))*sum(z[i]*z[i-k] for i in range(k,n))/n
        return a/math.sqrt(g/n) if g>0 else None
    eq=peak=1.;dd=0.
    for y in r:eq*=1+y;peak=max(peak,eq);dd=max(dd,1-eq/peak)
    cagr=eq**(8760/n)-1 if eq>0 else -1.
    down=math.sqrt(st.fmean(min(0,y)**2 for y in r))
    return {'hours':n,'cagr_active_time':cagr,'dd_observed_open':dd,'sharpe':m/sd*math.sqrt(8760) if sd else None,'sortino':m/down*math.sqrt(8760) if down else None,'calmar':cagr/dd if dd else None,'dd_aware_cagr':cagr*(1-dd),'beta':beta,'alpha_annual':a*8760,'HAC7d':hac(168),'HAC30d':hac(720),'treynor':m*8760/beta if beta else None,'changes':sum(x['trade'] for x in rows)}
def main():
    b=load()
    if not b:raise ValueError('no verified archives')
    # 2020–22 development, 2023–24 validation, 2025+ previously seen retrospective evaluation.
    # 7-day embargo at boundary; no untouched holdout claim.
    splits=[('development','2020-01-01','2022-12-25'),('validation','2023-01-08','2024-12-25'),('retrospective','2025-01-08','2099-01-01')]
    def stamp(x):return int(dt.datetime.fromisoformat(x).replace(tzinfo=dt.timezone.utc).timestamp())
    out={'source_bars':len(b),'start':b[0][0],'end':b[-1][0],'missing_hours':(b[-1][0]-b[0][0])//H+1-len(b),'note':'New research successors. Historical futures next-open proxy, fee and adverse funding estimate, no order-book fills or actual funding. Gaps excluded; hourly active-time annualization not calendar CAGR. No global multiplicity claim.','models':{}}
    for fee in (.004,.008):
        result=replay(b,fee)
        for model,rows in result.items():
            out['models'][model+'-'+str(int(fee*10000))+'bp']={name:metrics([r for r in rows if stamp(start)<=r['t']<stamp(end)]) for name,start,end in splits}
    (ROOT/'interrupted_results.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':main()
