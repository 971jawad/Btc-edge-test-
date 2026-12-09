"""Prospective, public-data-only BTC paper tournament. No broker order API."""
import datetime as dt
import hashlib
import json
import math
import os
import statistics as st
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DAY = 86400
INITIAL = 10000.0
FIRST = int(dt.datetime(2011,8,18,tzinfo=dt.timezone.utc).timestamp())
MODELS = {
    'CA-LS25-R10': ('core', .008, True, False),
    'CA-LS25-R10-normal': ('core', .004, True, False),
    'CA-LS25-no-band': ('core', .008, False, False),
    'ETX-1-quote-challenger': ('core', .008, True, True),
    'WCO-7-price-challenger': ('wco', .008, True, False),
    'ARM50': ('arm', .008, True, False),
    'Cycle50': ('cycle', .008, True, False),
    'Short25-calendar': ('short', .008, True, False),
    'BTC-buy-hold': ('hold', .008, False, False),
    'Cash': ('cash', .008, False, False),
}
VERSION='BTC-PAPER-TOURNAMENT-v1'

def iso(ts): return dt.datetime.fromtimestamp(ts,dt.timezone.utc).isoformat()
def date(ts): return dt.datetime.fromtimestamp(ts,dt.timezone.utc).date()
def get_json(endpoint, params=None):
    url='https://www.bitstamp.net/api/v2/'+endpoint+'/'
    if params: url+='?'+urllib.parse.urlencode(params)
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-paper-lab/1.0'}),timeout=25) as r:
                return json.load(r)
        except (OSError,ValueError):
            if k==2: raise
            time.sleep(2**k)

def valid_bar(b):
    t,o,h,l,c,v=b
    return t%DAY==0 and all(math.isfinite(x) for x in b) and 0<l<=min(o,c)<=max(o,c)<=h and v>=0

def refresh(bars, now):
    end=now//DAY*DAY-DAY
    old={b[0]:b for b in bars}
    if old and (max(old)>end or any(not valid_bar(b) for b in bars)):
        raise ValueError('invalid saved candle history')
    start=max(FIRST,max(old)-DAY) if old else FIRST
    while start<=end:
        stop=min(end,start+999*DAY)
        raw=get_json('ohlc/btcusd',{'step':DAY,'limit':1000,'start':start,'end':stop+DAY-1,'exclude_current_candle':'true'})['data']['ohlc']
        received={}
        for x in raw:
            t=int(x['timestamp']); b=[t,*[float(x[k]) for k in ('open','high','low','close','volume')]]
            if not start<=t<=stop: continue
            if not valid_bar(b): raise ValueError('invalid OHLC')
            if t in received and received[t]!=b: raise ValueError('conflicting duplicate OHLC')
            received[t]=b
        if set(received)!=set(range(start,stop+1,DAY)): raise ValueError(f'OHLC gap {iso(start)}–{iso(stop)}')
        for t,b in received.items():
            if t in old and old[t]!=b: raise ValueError('completed candle revision: '+iso(t))
            old[t]=b
        start=stop+DAY
    if not old or min(old)!=FIRST or max(old)!=end or len(old)!=(end-FIRST)//DAY+1:
        raise ValueError('incomplete daily history')
    return [old[t] for t in sorted(old)]

def quote(now):
    q=get_json('ticker/btcusd'); bid,ask=float(q['bid']),float(q['ask']); stamp=int(q['timestamp'])
    if not (0<bid<=ask and math.isfinite(bid) and math.isfinite(ask) and -10<=now-stamp<=180 and (ask-bid)/((ask+bid)/2)<=.005):
        raise ValueError('stale or abnormal quote')
    return stamp,bid,ask

def mean(x): return st.fmean(x)
def popsd(x): return st.pstdev(x)
def sign(x): return (x>0)-(x<0)

def features(bars, today):
    rows=[]; peak=0; peak_t=0; arm=False
    for i in range(125,len(bars)+1):
        t=bars[i][0] if i<len(bars) else today
        if i==125:
            for b in bars[:i-1]:
                if b[4]>peak: peak,peak_t=b[4],b[0]
        p=bars[i-1]
        if p[4]>peak: peak,peak_t=p[4],p[0]
        j=i-2; z=bars[j]; close=z[4]
        h=bars[j-30:j+1]; logs=[math.log(h[k][4]/h[k-1][4]) for k in range(1,len(h))]
        vol=max(popsd(logs),.005); mom=mean(logs)*math.sqrt(30)/vol
        trend=close>mean([b[4] for b in bars[j-89:j+1]])
        arm=(mom>=0 and trend) if arm else (mom>.5 and trend)
        d=date(t); bear=d.year%4==2
        half=max((x for x in [dt.date(2012,11,28),dt.date(2016,7,9),dt.date(2020,5,11),dt.date(2024,4,20)] if x<=d),default=dt.date(2012,11,28))
        age=(d-half).days; pkage=(t-peak_t)/DAY
        cycle=not bear and (age<540 or age>=905) and not(age>=540 and p[4]/peak<=.8 and pkage<364)
        core=-.25 if bear else .5 if cycle and arm else 0.
        r7=math.log(close/bars[j-7][4])/vol/math.sqrt(7); r14=math.log(close/bars[j-14][4])/vol/math.sqrt(14)
        recent=bars[j-6:j+1]; loc=(close-min(b[3] for b in recent))/max(1e-9,max(b[2] for b in recent)-min(b[3] for b in recent))
        f=[r7>0,r14>0,r7<-1.5,r7>1.5,close>mean([b[4] for b in bars[j-19:j+1]]),mom>.5,vol>.035,loc>.75,loc<.25]
        rows.append({'ts':t,'year':d.year,'open':bars[i][1] if i<len(bars) else None,'core':core,'arm':arm,'cycle':cycle,'bear':bear,'f':f})
    return rows

def wco(rows):
    """7-day price-only add replica. Previous completed calendar years only."""
    cur=rows[-1]; yr=cur['year']; labels=[]
    for i,r in enumerate(rows[:-7]):
        if date(r['ts']).weekday()!=0 or not r['core'] or r['year']<yr-8: continue
        j=i+1
        while j<i+7 and rows[j]['core']==r['core']: j+=1
        end=rows[j]
        if end['year']>=yr or end['open'] is None: continue
        ratio=end['open']/r['open']; s=sign(r['core'])
        y=s*(ratio-1)-.008*(1+ratio)-(.0003*(j-i) if s<0 else 0)
        labels.append((r,y,s))
    monday=next((r for r in reversed(rows[-7:]) if date(r['ts']).weekday()==0),None)
    if monday is None or not cur['core'] or monday['core']!=cur['core']: return cur['core']
    if any(r['core']!=cur['core'] for r in rows if monday['ts']<=r['ts']<=cur['ts']): return cur['core']
    s=sign(cur['core']); tr=[(r,y) for r,y,v in labels if v==s]
    for k in range(-1,9):
        a=[(r,y) for r,y in tr if k<0 or r['f'][k]==monday['f'][k]]
        if len(a)<25: continue
        ar=[max(-.3,min(.3,y)) for r,y in a]; groups={}
        for r,y in a: groups.setdefault(r['year'],[]).append(y)
        qualifying=[mean(v) for v in groups.values() if len(v)>=5]
        if len(qualifying)>=2 and sum(x>0 for x in qualifying)/len(qualifying)>=.67 and mean(ar)-1.645*popsd(ar)/math.sqrt(len(ar))>0:
            return cur['core']+.125*s
    return cur['core']

def signals(bars,today):
    rows=features(bars,today); r=rows[-1]
    return {'core':r['core'],'wco':wco(rows),'arm':.5 if r['arm'] else 0.,'cycle':.5 if r['cycle'] else 0.,'short':-.25 if r['bear'] else 0.,'hold':1.,'cash':0.}

def new_account():
    return {'cash':INITIAL,'units':0.,'target':None,'pending':None,'fees':0.,'funding':0.,'peak':INITIAL,'dd':0.,'fills':0,'halted':False,'last_day':None}

def equity(a,mid): return a['cash']+a['units']*mid

def fill(a,nu,bid,ask,fee,ts,why,events,name):
    # Spot long purchases may never borrow cash for execution fees.
    if a['units']>=0 and nu>a['units']:
        nu=min(nu,a['units']+max(0.,a['cash'])/(ask*(1+fee)))
    delta=nu-a['units']; px=ask if delta>0 else bid; nt=abs(delta)*px
    if nt<1e-8:return
    cost=nt*fee; a['cash']-=delta*px+cost; a['units']=nu; a['fees']+=cost; a['fills']+=1
    events.append({'ts':ts,'account':name,'kind':'simulated_fill','reason':why,'units':delta,'price':px,'fee':cost})

def observe(state,ts,bid,ask,targets):
    if not(0<bid<=ask and all(math.isfinite(v) for v in (bid,ask))): raise ValueError('bad quote')
    if state.get('last_ts') is not None and ts<=state['last_ts']: return False
    mid=(bid+ask)/2; today=ts//DAY*DAY; last=state.get('last_ts'); elapsed=0 if last is None else ts-last
    events=state['events']; gap=elapsed>3*3600
    if gap: events.append({'ts':ts,'kind':'observation_gap','seconds':elapsed})
    for name,(key,fee,band,etx) in MODELS.items():
        a=state['accounts'][name]; desired=targets[key]
        if not math.isfinite(desired) or not -.5<=desired<=1: raise ValueError('invalid target')
        if a['units']<0 and elapsed:
            carry=abs(a['units'])*(mid+state['last_mid'])/2*.0003*elapsed/DAY
            a['cash']-=carry; a['funding']+=carry
        e=equity(a,mid)
        if e<=0: a['halted']=True; a['pending']=None
        if a['halted']: continue
        if name=='BTC-buy-hold' and a['cash']<-1e-8 and a['units']>0:
            # Correct legacy deficit at this actual observed bid, never at an old quote.
            q=min(a['units'],(-a['cash']+1e-7)/(bid*(1-fee)))
            before=a['cash']
            fill(a,a['units']-q,bid,ask,fee,ts,'legacy_cash_deficit_repair',events,name)
            a['legacy_accounting_repair']={'ts':ts,'prior_cash':before,'post_cash':a['cash'],'prior_performance_not_valid_for_unlevered_benchmark':True}
        old=a['target']; changed=old is None or desired!=old; daily=a['last_day']!=today
        if changed:
            if a['pending']: events.append({'ts':ts,'account':name,'kind':'cancel','reason':'target_changed'})
            a['pending']=None; a['target']=desired
            nu=e*desired/mid; delta=nu-a['units']; old=0. if old is None else old
            kind='entry' if abs(desired)>abs(old) and old*desired>=0 else 'exit' if abs(desired)<abs(old) and old*desired>=0 else 'flip'
            if etx and kind!='flip' and abs(delta)*mid>1e-8:
                hours,off=(12,.01) if kind=='entry' else (24,.0025)
                a['pending']={'units':nu,'limit':mid*(1-sign(delta)*off),'deadline':ts+hours*3600,'created':ts,'side':sign(delta),'kind':kind}
                events.append({'ts':ts,'account':name,'kind':'limit_intent',**a['pending']})
            else: fill(a,nu,bid,ask,fee,ts,'target_change',events,name)
        p=a['pending']
        if p and ts>p['created']:
            crossed=(p['side']>0 and ask<=p['limit']*.999) or (p['side']<0 and bid>=p['limit']*1.001)
            if ts>=p['deadline'] or crossed:
                if crossed and ts<p['deadline']:
                    px=p['limit']; fill(a,p['units'],px,px,fee,ts,'observed_limit',events,name)
                else:
                    fill(a,p['units'],bid*.999,ask*1.001,fee,ts,'deadline_market',events,name)
                a['pending']=None
        if band and daily and not changed and not a['pending'] and abs(a['units']*mid/equity(a,mid)-desired)>.1:
            fill(a,equity(a,mid)*desired/mid,bid,ask,fee,ts,'R10',events,name)
        a['last_day']=today
        e=equity(a,mid); a['peak']=max(a['peak'],e); a['dd']=max(a['dd'],1-e/a['peak'])
    state['last_ts']=ts; state['last_mid']=mid
    state['marks'].append({'ts':ts,'bid':bid,'ask':ask,'targets':targets,'equity':{n:equity(a,mid) for n,a in state['accounts'].items()}})
    return True

def new_state(): return {'version':VERSION,'accounts':{n:new_account() for n in MODELS},'events':[],'marks':[],'bars':[],'last_ts':None,'last_mid':None,'code_sha':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

def atomic(path,data):
    tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(data); os.replace(tmp,path)

def metrics(state,name):
    daily={m['ts']//DAY:m for m in state['marks']}
    keys=sorted(daily)[:-1]; pairs=[]
    for a,b in zip(keys,keys[1:]):
        if b!=a+1: continue
        u,v=daily[a],daily[b]; e0=u['equity'][name]; e1=v['equity'][name]
        if e0<=0: continue
        pairs.append((e1/e0-1,(v['bid']+v['ask'])/(u['bid']+u['ask'])-1))
    if len(pairs)<30: return None
    y,x=map(list,zip(*pairs)); m=mean(y); sig=popsd(y); down=math.sqrt(mean([min(0,r)**2 for r in y])); xm=mean(x); var=sum((v-xm)**2 for v in x)
    beta=sum((v-xm)*(r-m) for v,r in pairs)/var if var else None
    alpha=(m-beta*xm)*365 if beta is not None else None
    first,last=state['marks'][0],state['marks'][-1]; days=(last['ts']-first['ts'])/DAY; eq=last['equity'][name]; cagr=(eq/INITIAL)**(365/days)-1 if eq>0 and days>=30 else None
    dd=state['accounts'][name]['dd']
    return [len(pairs),cagr,m/sig*math.sqrt(365) if sig else None,m/down*math.sqrt(365) if down else None,alpha,beta,cagr/dd if cagr is not None and dd else None,cagr*(1-dd) if cagr is not None else None]

def report(state):
    lines=['# BTC prospective paper tournament','',f'Last observed quote: {iso(state["last_ts"])} UTC (timestamp)','', 'All balances simulated; no real orders. Marks use observed bid/ask midpoint. Short funding is a stress proxy.','', '| Account | Equity | Return | Observed max DD | Fills | Fees | Funding | Target | Pending |','|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for n,a in sorted(state['accounts'].items(),key=lambda x:equity(x[1],state['last_mid']),reverse=True):
        e=equity(a,state['last_mid']); lines.append(f'| {n} | ${e:,.2f} | {e/INITIAL-1:.2%} | {a["dd"]:.2%} | {a["fills"]} | ${a["fees"]:.2f} | ${a["funding"]:.2f} | {a["target"]:.1%} | {"yes" if a["pending"] else "no"} |')
    lines+=['','## Descriptive forward metrics','', 'At least 30 daily return pairs required; annualized estimates are descriptive and not validation.','', '| Account | Pairs | CAGR | Sharpe | Sortino | Alpha | Beta | Calmar | DD-aware CAGR |','|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for n in MODELS:
        m=metrics(state,n)
        if m is None: continue
        def fmt(v,i): return '—' if v is None else f'{v:.2%}' if i in (1,4,7) else str(v) if i==0 else f'{v:.3f}'
        lines.append('| '+n+' | '+' | '.join(fmt(v,i) for i,v in enumerate(m))+' |')
    if state['accounts']['BTC-buy-hold'].get('legacy_accounting_repair'):
        lines+=['','**Benchmark audit:** legacy negative cash was repaired at a newly observed bid. Pre-repair history is not a valid unlevered buy-and-hold benchmark; original events are preserved.','']
    lines+=['','## Evidence' ,'',f'Observed quotes: {len(state["marks"])}; gaps over 3 hours: {sum(e["kind"]=="observation_gap" for e in state["events"])}.', 'No historical paper fills, no automatic live promotion. Full observed records: state.json.','']
    return '\n'.join(lines)

def migrate_accounting(state):
    current=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if state['code_sha']==current: return
    if state['code_sha']!='d2a62efb0f4139498dfb034c7e3048e0950d92aae077e899b94513e5dd880b44': raise ValueError('unknown previous code; no automatic migration')
    state.setdefault('code_migrations',[]).append({'from':state['code_sha'],'to':current,'observed_utc':int(time.time()),'reason':'cash-funded spot purchase cap and observed-quote repair of legacy buy-hold deficit; historic fills and marks preserved'})
    state['code_sha']=current

def main():
    if os.environ.get('TRADING_MODE','paper')!='paper': raise SystemExit('Only paper mode is implemented')
    path=ROOT/'state.json'; state=json.loads(path.read_text()) if path.exists() else new_state()
    if state['version']!=VERSION or set(state['accounts'])!=set(MODELS): raise ValueError('protocol/model drift; start a new experiment')
    migrate_accounting(state)
    now=int(time.time()); state['bars']=refresh(state['bars'],now); targets=signals(state['bars'],now//DAY*DAY)
    ts,bid,ask=quote(int(time.time()))
    if ts//DAY!=now//DAY: raise ValueError('UTC day changed during refresh')
    if observe(state,ts,bid,ask,targets):
        atomic(path,json.dumps(state,allow_nan=False,separators=(',',':'))+'\n'); atomic(ROOT/'REPORT.md',report(state))
    print(report(state))

if __name__=='__main__': main()
