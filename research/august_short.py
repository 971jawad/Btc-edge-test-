"""August 16 short framework: documented mechanical interpretations, not an exact recovered executable.
150-day ending at original request and recent complete funding window; no leverage optimization.
Uses official USD-M futures data, adverse same-bar path and archived funding rates.
"""
import datetime as dt, json, math, pathlib, statistics as st
import interrupted_replay as ir
from intraday_funding_audit import funding
ROOT=pathlib.Path(__file__).resolve().parent
H=3600
def ts(d):return int(dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc).timestamp())
def signals(b):
    # Hourly close observed before next-hour entry; last completed UTC 4h and daily only.
    out={}; four=[]; days=[]; pending=None
    for i,r in enumerate(b):
        t,o,h,l,c,*_=r; end=t+H
        if end%(24*H)==0 and i>=23:
            days.append(c)
        if end%(4*H)==0 and i>=3:
            block=b[i-3:i+1]
            if len(four)>=6:
                level=min(x[2] for x in four[-6:])
                if c<level:
                    pending=(level,end)
            four.append((end,max(x[2] for x in block),min(x[3] for x in block),c))
        if len(days)<30 or len(four)<7:continue
        bear=days[-1]<st.fmean(days[-30:]) and days[-1]<days[-8]
        trend=four[-1][3]<st.fmean(x[3] for x in four[-6:])
        retest=False
        if pending:
            level,when=pending
            if end-when>12*H or c>level*1.003:pending=None
            elif end>when and h>=level*.997 and c<level and c<o:
                retest=True
        out[end]={'bear':bear,'trend':trend,'retest':retest,'breakdown':pending is not None,'level':pending[0] if pending else None,'flow':sum(2*x[6]-x[5] for x in b[max(0,i-23):i+1])<0}
    return out
def run(b,rates,sig,start,end,fee,gates,stop_mode,hold=24):
    eq=1.;peak=1.;dd=0.;trades=[];pos=None;returns=[];fees=0.;fund=0.
    for i in range(1,len(b)):
        t,o,h,l,c,*_=b[i]
        if not start<=t<end:continue
        before=eq if pos is None else eq+pos['q']*(pos['entry']-o)
        if pos is not None:
            f=-pos['q']*o*rates.get(t,0.);eq-=f;fund+=f;pos['net']-=f
        s=sig.get(t,{})
        if pos is None and s and s['retest' if 'retest' in gates else 'breakdown'] and all(s[g] for g in gates if g!='retest'):
            # Fixed 25% notional; leverage not assumed. Stop either 1% from fill or above invalidation,
            # reject level-stop entries with distance outside original 0.8–1.2% range.
            stop=o*1.01 if stop_mode=='fixed' else s['level']*1.001
            dist=stop/o-1
            if .008<=dist<=.012:
                q=.25*eq/o;entry_cost=q*o*fee;eq-=entry_cost;fees+=entry_cost
                pos={'entry':o,'q':q,'initial_q':q,'stop':stop,'start':t,'net':-entry_cost,'before':before,'first':False}
        if pos:
            p=pos
            # Adverse ordering when both stop and profit levels touched; gaps paid at open.
            exits=[]
            if h>=p['stop']:exits=[(p['q'],max(o,p['stop']),'stop')]
            else:
                if not p['first'] and l<=p['entry']*.985:
                    exits.append((p['initial_q']/2,p['entry']*.985,'tp1'));p['first']=True
                remaining=p['q']-sum(x[0] for x in exits)
                if l<=p['entry']*.975 and remaining>0:exits.append((remaining,p['entry']*.975,'tp2'))
                elif (t+H-p['start']>=hold*H or t+H>=end) and remaining>0:exits.append((remaining,c,'time'))
            adverse=eq+p['q']*(p['entry']-h);dd=max(dd,1-adverse/peak)
            for q,price,why in exits:
                pnl=q*(p['entry']-price)-q*price*fee;eq+=pnl;fees+=q*price*fee;p['net']+=pnl;p['q']-=q
            if p['q']<1e-12:
                trades.append({'start':p['start'],'end':t+H,'net':p['net']/p['before'],'reason':exits[-1][2]});pos=None
        mark=eq if pos is None else eq+pos['q']*(pos['entry']-c)
        peak=max(peak,mark);dd=max(dd,1-mark/peak)
        # Mark-to-market hourly returns, including changes in equity since prior close.
        prior=returns[-1]['equity'] if returns else 1.
        returns.append({'t':t,'ret':mark/prior-1,'benchmark':c/b[i-1][4]-1,'trade':0,'target':0.,'equity':mark})
    vals=[x['net'] for x in trades];m=ir.metrics(returns)
    return {'trades':len(vals),'win_rate':sum(x>0 for x in vals)/len(vals) if vals else None,'mean_net_trade':st.fmean(vals) if vals else None,'total_return':returns[-1]['equity']-1,'max_dd_conservative':dd,'funding_paid':fund,'fees':fees,'metrics':m}
def main():
    b=ir.load();rates,months=funding();s=signals(b)
    variants={'original-fixed':(('bear','trend','retest'),'fixed'),'original-invalidation':(('bear','trend','retest'),'level'),'no-daily-gate':(('trend','retest'),'fixed'),'no-retest':(('bear','trend'),'fixed'),'with-flow':(('bear','trend','retest','flow'),'fixed')}
    windows={'original_150d':(ts('2026-08-16')-150*86400,ts('2026-08-16')),'recent_150d':(ts('2026-12-01')-150*86400,ts('2026-12-01')),'development':(ts('2020-05-01'),ts('2022-12-25')),'validation':(ts('2023-01-08'),ts('2024-12-25')),'retrospective':(ts('2025-01-08'),ts('2026-12-01'))}
    out={'note':'Recovered daily bearish + 4h breakdown + hourly failed retest, TP1 1.5% half, TP2 2.5% remainder, 1% stop or structural invalidation, 24h timeout. Support prior six completed 4h lows; 0.3% retest tolerance and 12h expiry are new explicit assumptions. 25% notional, actual funding rate with open price proxy. Historical next-open fills not real execution. Windows overlap; recent two are descriptive. No global correction.','results':{}}
    for name,(g,mode) in variants.items():
        out['results'][name]={str(int(f*10000))+'bp':{k:run(b,rates,s,*w,f,g,mode) for k,w in windows.items()} for f in (.004,.008)}
    (ROOT/'august_short_results.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':main()
