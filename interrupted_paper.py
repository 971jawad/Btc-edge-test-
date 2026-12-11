"""New independent research-only paper observers; never authenticated originals.
Bitstamp executable quote for spot longs and explicitly synthetic shorts. No live orders.
"""
import datetime as dt,hashlib,json,math,os,pathlib,statistics as st,time
import paper
import cao50_forward as cf
ROOT=pathlib.Path(__file__).resolve().parent
H=3600; N=24*91
MODELS=('MH-CAUSAL-SPOT-v1','BREAKOUT-PRICE-SPOT-v1','SHORT4H1H-SPOT-v1','ABSORB3D-FLOW-v1','FLOW7D-v1','BUYHOLD-SPOT','CASH')
COSTS=(.004,.008)
def pin():return hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()
def spot(slot):
    rows={}
    for start in range(slot-N*H,slot,999*H):
        end=min(slot,start+999*H)
        raw=paper.get_json('ohlc/btcusd',{'step':H,'limit':999,'start':start,'end':end-1,'exclude_current_candle':'true'})
        for r in raw['data']['ohlc']:
            t=int(r['timestamp']);v=tuple(float(r[k]) for k in ('open','high','low','close','volume'))
            if not start<=t<end:continue
            if not all(map(math.isfinite,v)) or not 0<v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] or v[4]<0:raise ValueError('invalid spot bar')
            if t in rows and rows[t]!=v:raise ValueError('conflicting bar')
            rows[t]=v
    if set(rows)!=set(range(slot-N*H,slot,H)):raise ValueError('missing finalized spot hourly candle')
    return [rows[t] for t in sorted(rows)]
def prices(b):
    c=[x[3] for x in b];p=c[-1];d=[c[-1-i*24] for i in range(91)]
    trend=p>st.fmean(d[:90]);r7=p/d[7]-1;r30=p/d[30]-1;r4=p/c[-5]-1;r1=p/c[-2]-1
    hi=max(x[1] for x in b[-25:-1]);lo=min(x[2] for x in b[-25:-1])
    return {'MH-CAUSAL-SPOT-v1':.5 if trend and r7>0 and r30>0 else -.25 if not trend and r7<0 and r30<0 else 0.,
    'BREAKOUT-PRICE-SPOT-v1':.25 if p>hi else -.25 if p<lo else 0.,
    'SHORT4H1H-SPOT-v1':-.25 if r4<0 and r1<0 and not trend else 0.}
def flow(slot):
    rows={};ev=[]
    # Exact final observed live source for newest hour; never silently substitute a delayed archive.
    cf.stream_futures(slot,ev,rows)
    need=set(range(slot-73*H,slot,H))
    for d in sorted({t//86400*86400 for t in need-set(rows)}):cf.archive(d,ev,rows)
    if not need<=set(rows):raise ValueError('incomplete 73h flow window')
    a=sum(2*rows[t][2]-rows[t][1] for t in range(slot-24*H,slot,H))
    b=sum(2*rows[t][2]-rows[t][1] for t in range(slot-72*H,slot,H))
    down=rows[slot-H][0]<rows[slot-73*H][0]
    return {'ABSORB3D-FLOW-v1':.25 if b>0 and down else 0.,'FLOW7D-v1':.25 if a>0 and b>0 and down else 0.},ev
def new():
    return {'version':'INTERRUPTED-PAPER-v1','sha256':pin(),'accounts':{m+'-'+str(int(c*10000))+'bp':dict(paper.new_account(),expiry=0,last_slot=None) for m in MODELS for c in COSTS},'observations':[],'fills':[]}
def main():
    if os.environ.get('TRADING_MODE','paper')!='paper':raise RuntimeError('paper only')
    path=ROOT/'research'/'interrupted_paper_state.json';s=json.loads(path.read_text()) if path.exists() else new()
    if s['sha256']!=pin() or set(s['accounts'])!=set(new()['accounts']):raise ValueError('pinned protocol changed')
    now=int(time.time());slot=now//H*H
    errors={};evidence=[];targets={'BUYHOLD-SPOT':1.,'CASH':0.}
    try:
        b=spot(slot);targets.update(prices(b))
        evidence.append({'source':'Bitstamp finalized hourly OHLC','bars':len(b),'last_open':slot-H,'sha256':hashlib.sha256(json.dumps(b).encode()).hexdigest()})
    except Exception as e:errors['spot']=str(e)[:240]
    try:
        f,ev=flow(slot);targets.update(f);evidence.extend(ev)
    except Exception as e:errors['flow']=str(e)[:240]
    try:q=cf.quote(evidence)
    except Exception as e:q=None;errors['quote']=str(e)[:240]
    if q and int(q['quote_ts'])//H*H!=slot:q=None;errors['quote']='slot changed during collection'
    record={'attempt_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'slot':slot,'targets':targets,'errors':errors,'evidence':evidence,'equity':{},'quote':q}
    if q:
        ts=q['quote_ts'];mid=q['mid']
        for model in MODELS:
            for cost in COSTS:
                n=model+'-'+str(int(cost*10000))+'bp';a=s['accounts'][n]
                last=a.get('last_quote_ts');last_mid=a.get('last_mid')
                if last is not None and ts<=last:continue
                if last is not None and a['units']<0:
                    funding=abs(a['units'])*(mid+last_mid)/2*.0003*(ts-last)/86400
                    a['cash']-=funding;a['funding']+=funding
                a['last_quote_ts']=ts;a['last_mid']=mid
                e=paper.equity(a,mid)
                if e<=0:a['halted']=True
                # One signal decision per observed hourly slot; missing signal retains holdings.
                if model in targets and a['last_slot']!=slot and not a['halted']:
                    w=targets[model]
                    if model=='MH-CAUSAL-SPOT-v1' and a['last_slot'] is not None and a['last_slot']//86400==slot//86400:w=a['target']
                    if model in ('ABSORB3D-FLOW-v1','FLOW7D-v1') and slot<a['expiry']:w=a['target']
                    old=a['target']
                    if old!=w:
                        q1=w*e/mid
                        if q1>a['units'] and w>=0:q1=min(q1,a['units']+max(0.,a['cash'])/(q['ask']*(1+cost)))
                        delta=q1-a['units']
                        size=q['ask_size'] if delta>0 else q['bid_size']
                        if abs(delta)>size:
                            errors[n]='insufficient top-of-book depth; no fill'
                        else:
                            paper.fill(a,q1,q['bid'],q['ask'],cost,ts,'observed_target_change',s['fills'],n)
                            a['target']=w;a['last_slot']=slot
                            if model in ('ABSORB3D-FLOW-v1','FLOW7D-v1') and w:a['expiry']=slot+(72 if model=='ABSORB3D-FLOW-v1' else 168)*H
                    else:
                        a['last_slot']=slot
                        if model in ('ABSORB3D-FLOW-v1','FLOW7D-v1') and w and slot>=a['expiry']:a['expiry']=slot+(72 if model=='ABSORB3D-FLOW-v1' else 168)*H
                eq=paper.equity(a,mid);a['peak']=max(a['peak'],eq);a['dd']=max(a['dd'],1-eq/a['peak']);record['equity'][n]=eq
    s['observations'].append(record);paper.atomic(path,json.dumps(s,allow_nan=False,separators=(',',':'))+'\n')
    lines=['# Independent interrupted-research paper challengers','',record['attempt_utc'],'','Paper only. New explicit hypotheses, not original frozen strategies. Spot quote execution; short is synthetic, funding 3bp/day proxy. Price-only breakout is NOT the futures-flow-confirmed historical model. No backfilled trades.','', '| Account | Equity at current observation | Target | Fills | Observed DD |','|---|---:|---:|---:|---:|']
    for n,a in s['accounts'].items():
        e=record['equity'].get(n);lines.append(f"| {n} | {f'{e:.2f}' if e is not None else 'unobserved'} | {a['target']} | {a['fills']} | {a['dd']:.2%} |")
    lines+=['','## Source errors']+[f'- {k}: {v}' for k,v in errors.items()]
    paper.atomic(ROOT/'research'/'INTERRUPTED_PAPER.md','\n'.join(lines)+'\n')
    print('\n'.join(lines))
if __name__=='__main__':main()
