"""Read-only attribution of all paper ledgers. Never changes strategy states or sends orders."""
import csv
import io
import json
import math
import random
import statistics as st
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parent
INITIAL=10000.
DAY=86400
EPS=1e-9
SOURCES={'core':'state.json','frozen':'frozen_state.json','recovered':'recovered_state.json'}

def iso(t): return datetime.fromtimestamp(t,timezone.utc).isoformat()
def avg(x): return st.fmean(x)
def ratio(a,b): return a/b if b else None
def finite(x): return x if x is not None and math.isfinite(x) else None
def atomic(p,txt):
    q=p.with_suffix(p.suffix+'.tmp'); q.write_text(txt); q.replace(p)

def daily_pairs(marks,name):
    # Last observed mark in each completed UTC day, not invented midnight fills.
    if not marks:return []
    last=marks[-1]['ts']//DAY
    by={m['ts']//DAY:m for m in marks if m['ts']//DAY<last}
    out=[]
    for d in sorted(by):
        if d-1 not in by: continue
        a,b=by[d-1],by[d]
        e0,e1=a['equity'][name],b['equity'][name]
        if e0<=0:continue
        out.append((d,e1/e0-1,(b['bid']+b['ask'])/(a['bid']+a['ask'])-1))
    return out

def hac(y,x,lag):
    n=len(y); xm,ym=avg(x),avg(y); v=sum((z-xm)**2 for z in x)
    if v<=EPS:return None
    beta=sum((a-xm)*(b-ym) for a,b in zip(x,y))/v
    alpha=ym-beta*xm
    # Intercept influence, equivalent to two-regressor sandwich with Bartlett kernel.
    g=[(1/n-xm*(a-xm)/v)*(b-alpha-beta*a) for a,b in zip(x,y)]
    var=sum(z*z for z in g)
    for k in range(1,lag+1):
        var+=2*(1-k/(lag+1))*sum(g[i]*g[i-k] for i in range(k,n))
    var*=n/(n-2)
    return {'alpha_annual':365*alpha,'beta':beta,'t':alpha/math.sqrt(var) if var>EPS*EPS else None,'lag':lag}

def risk(marks,name,eq,dd):
    pairs=daily_pairs(marks,name); n=len(pairs)
    result={'daily_pairs':n,'elapsed_days':(marks[-1]['ts']-marks[0]['ts'])/DAY if marks else 0,
            'cagr':None,'sharpe':None,'sortino':None,'calmar':None,'annual_return':None,'annual_volatility':None,
            'beta':None,'alpha_annual':None,'treynor':None,'hac7':None,'hac30':None,
            'drawdown_aware_cagr':None,'alpha_ci_95':None,'robust_quarter_kelly':None,
            'deflated_sharpe':None,'deflated_sharpe_reason':'Complete research-wide independent trial registry and selection benchmark unavailable',
            'kelly_reason':'Requires at least 365 contiguous daily returns; research diagnostic only, no allocation changes'}
    elapsed=result['elapsed_days']
    if n<30 or elapsed<30:return result
    y=[p[1] for p in pairs]; x=[p[2] for p in pairs]
    mu=avg(y); sd=st.stdev(y); down=math.sqrt(avg([min(0,z)**2 for z in y]))
    # CAGR includes opening costs via initial capital; annual arithmetic return uses daily pairs.
    cagr=math.expm1(math.log(eq/INITIAL)*365/elapsed) if eq>0 else -1.
    result.update(cagr=finite(cagr),annual_return=365*mu,annual_volatility=sd*math.sqrt(365),
                  sharpe=ratio(mu*math.sqrt(365),sd),sortino=ratio(mu*math.sqrt(365),down),
                  calmar=ratio(cagr,dd),drawdown_aware_cagr=cagr*(1-dd))
    h=hac(y,x,0)
    if h:
        result.update(beta=h['beta'],alpha_annual=h['alpha_annual'],treynor=365*mu/h['beta'] if abs(h['beta'])>1e-6 else None)
    contiguous=all(b[0]==a[0]+1 for a,b in zip(pairs,pairs[1:]))
    if contiguous and n>=90:result['hac7']=hac(y,x,7)
    if contiguous and n>=180:
        result['hac30']=hac(y,x,30)
        rng=random.Random(20261208); alphas=[]; means=[]
        # Paired circular 30-day block bootstrap, 2000 draws; no independence claim.
        for _ in range(2000):
            idx=[]
            while len(idx)<n:
                j=rng.randrange(n); idx.extend((j+k)%n for k in range(30))
            yy=[y[i] for i in idx[:n]]; xx=[x[i] for i in idx[:n]]
            h=hac(yy,xx,0)
            if h:alphas.append(h['alpha_annual'])
            if n>=365:means.append(avg(yy))
        if len(alphas)>=1900:
            alphas.sort(); result['alpha_ci_95']=[alphas[int(.025*len(alphas))],alphas[int(.975*len(alphas))-1]]
        if n>=365 and means:
            means.sort(); lower=means[int(.05*len(means))]
            # Conservative quarter-Kelly approximation for scaling this portfolio's daily returns.
            result['robust_quarter_kelly']=max(0.,min(1.,.25*lower/(sd*sd))) if sd>EPS else None
            result['kelly_reason']='5th percentile block-bootstrap mean / sample variance × 0.25; clipped [0,1]; descriptive only, not approved sizing'
    return result

def exit_plan(state, name, position):
    """Explain the current holding from its ledger. A review never creates a fill."""
    account = state['accounts'][name]
    pending = account.get('pending') or {}

    def plan(kind, label, rule, review_ts=None):
        return dict(kind=kind, label=label, rule=rule, review_ts=review_ts)

    if account.get('halted'):
        return plan('halted', 'Trading halted', 'Trading is halted. Only an actual exit fill can close a position.')
    if position == 'cash':
        if pending.get('kind') == 'entry':
            return plan('cash', 'Entry pending', 'The entry has not filled. There is no position to close.')
        return plan('cash', 'No position', 'This account holds cash. There is no open position to close.')
    if pending.get('kind') == 'exit':
        return plan('pending', 'Exit deadline',
                    'A qualifying quote can fill the limit early. Otherwise the first quote at or after the deadline executes the exit unless the target changes.',
                    pending['deadline'])
    if name.startswith('OFAC-7-'):
        return plan('hold', 'OFAC-7 hold expires',
                    'The hold lasts seven days from the observed signal. The first valid quote at or after expiry closes the long unless a fresh signal renews the hold.',
                    state.get('ofac_until'))
    if name in ('BTC-buy-hold', 'BACM-buy-hold'):
        return plan('no_exit', 'Buy and hold', 'This benchmark has no scheduled exit. A partial sale leaves the position open.')
    if name == 'BACM-halving':
        return plan('signal', 'Halving rule',
                    'This account exits only on days 540 through 904 after a listed halving, at the first eligible quote from 00:00 to 02:00 UTC. The current calendar has no upcoming exit window.')
    if name.startswith('BACM-'):
        return plan('signal', 'Daily decision',
                    'The first eligible quote from 00:00 to 02:00 UTC closes the position if the daily target falls to zero. A missed window rolls to the next day.')
    if name.startswith('OFREV-'):
        return plan('signal', 'Weekly decision',
                    'The first verified inactive Monday signal closes the position at an observed quote. Missing inputs leave holdings unchanged.')

    # The core, WCO, Short25 and recovered UDS engines all apply the same
    # calendar short in years congruent to 2 modulo 4. Use the mark's UTC year.
    year = datetime.fromtimestamp(state['last_ts'], timezone.utc).year
    if (position == 'short' and year % 4 == 2 and
            name.startswith(('CA-LS25-', 'ETX-1-', 'WCO-7-', 'Short25-', 'UDS-LS25-'))):
        boundary = int(datetime(year + 1, 1, 1, tzinfo=timezone.utc).timestamp())
        if name.startswith('ETX-1-'):
            rule = ('At the first valid quote after the calendar change, a long target reverses the short immediately. '
                    'A cash target places a limit exit with a 24-hour deadline. It can fill earlier, or at the first quote at or after the deadline.')
        elif name == 'Short25-calendar':
            rule = 'The first valid quote in the new UTC year closes the calendar short and moves this account to cash.'
        else:
            rule = 'The first valid quote in the new UTC year closes the short. The new signal determines whether the account holds cash or goes long.'
            if name.startswith('WCO-7-'):
                rule += ' The seven-day rule adjusts size and does not set an exit date.'
        return plan('calendar', 'Calendar short ends', rule, boundary)
    if name.startswith('ETX-1-'):
        return plan('signal', 'Target change', 'A reversal closes the position immediately. A cash target starts a limit exit with a 24-hour deadline.')
    return plan('signal', 'Target change',
                'The position closes when the target goes to cash or reverses direction. A change in size alone keeps it open.')


def position_effect(before, after):
    if not before:
        return 'open'
    if not after:
        return 'close'
    if before * after < 0:
        return 'reverse'
    return 'reduce' if abs(after) < abs(before) else 'add'


def attribute(s,name,group):
    a=s['accounts'][name]; marks=s['marks']
    fills=[e for e in s['events'] if e.get('account')==name and e.get('kind')=='simulated_fill']
    # Preserve event order for multiple fills on the same quote.
    fills.sort(key=lambda e:e['ts'])
    cash=INITIAL; qty=0.; basis=0.; gross_realized=0.; fees=0.; funding=0.; opening_fee=0.; closed_fees=0.
    closed=[]; audit=[]; episode=None; i=0; prior=None; max_error=0.
    def close_episode(t, price, reason):
        nonlocal episode
        if episode is not None:
            episode.update(exit_price=price, exit_reason=reason, held_seconds=t-episode['entry_ts'])
            episode['exit_ts']=t; episode['net_pnl']=episode['gross_realized']-episode['fees']-episode['funding']
            closed.append(episode);episode=None
    def excursion(mid):
        if episode is not None:
            p=episode['gross_realized']+qty*(mid-basis)-episode['fees']-episode['funding']
            episode['mfe_usd']=max(episode['mfe_usd'],p)
            episode['mae_usd']=min(episode['mae_usd'],p)
    for m in marks:
        t=m['ts']; mid=(m['bid']+m['ask'])/2
        # Both short-capable engines accrue the same adverse carry before each mark.
        if prior and qty<0 and group in ('core','recovered'):
            prev_mid=(prior['bid']+prior['ask'])/2
            carry=abs(qty)*(mid+prev_mid)/2*.0003*(t-prior['ts'])/DAY
            cash-=carry;funding+=carry
            if episode:episode['funding']+=carry
        excursion(mid)
        while i<len(fills) and fills[i]['ts']<=t:
            e=fills[i];i+=1
            if e['ts']!=t:raise ValueError(name+': fill lacks matching mark')
            delta=float(e['units']); px=float(e['price']); fee=float(e['fee'])
            if not all(math.isfinite(z) for z in (delta,px,fee)) or px<=0 or fee<0 or abs(delta)<=EPS:raise ValueError(name+': invalid fill')
            before=qty; remain=delta; realized=0.; closed_fee=0.; allocated_open=0.
            # Average-cost accounting with proportional opening/closing fees. Reversal splits the fill.
            if qty*delta<0:
                amount=min(abs(qty),abs(delta)); signed=math.copysign(amount,qty)
                realized=signed*(px-basis);gross_realized+=realized
                closed_fee=fee*amount/abs(delta);allocated_open=opening_fee*amount/abs(qty)
                opening_fee-=allocated_open;closed_fees+=closed_fee+allocated_open
                if episode is None:raise ValueError('missing open episode')
                episode['gross_realized']+=realized;episode['fees']+=closed_fee
                qty-=signed;remain+=signed
                if abs(qty)<EPS:
                    qty=0.;basis=0.;opening_fee=0.
                    excursion(mid);close_episode(t,px,e.get('reason','scheduled'))
            if abs(remain)>EPS:
                if qty==0.:
                    episode={'entry_ts':t,'direction':'long' if remain>0 else 'short','entry_price':px,'gross_realized':0.,'fees':0.,'funding':0.,'mfe_usd':0.,'mae_usd':0.}
                newqty=qty+remain
                basis=(abs(qty)*basis+abs(remain)*px)/abs(newqty)
                qty=newqty;entry_fee=fee-closed_fee;opening_fee+=entry_fee;episode['fees']+=entry_fee
            cash-=delta*px+fee;fees+=fee
            eq=cash+qty*mid
            excursion(mid)
            audit.append({'account':name,'group':group,'ts':t,'side':'buy' if delta>0 else 'sell','reason':e.get('reason','scheduled'),
                          'position_effect':position_effect(before,qty),
                          'quantity':delta,'price':px,'fee':fee,'notional':abs(delta)*px,'quote_mid':mid,
                          'execution_vs_mid_bps':math.copysign(1,delta)*(px/mid-1)*10000,
                          'decision_latency_seconds':e.get('latency_seconds'),
                          'gross_realized_on_fill':realized,'net_realized_on_fill':realized-closed_fee-allocated_open,
                          'quantity_before':before,'quantity_after':qty,'equity_after_fill':eq,'pnl_after_fill':eq-INITIAL})
        eq=cash+qty*mid; error=abs(eq-m['equity'][name]);max_error=max(max_error,error)
        excursion(mid);prior=m
    if i!=len(fills):raise ValueError(name+': unprocessed fills')
    mid=s['last_mid']; eq=a['cash']+a['units']*mid
    unreal=qty*(mid-basis);net_realized=gross_realized-closed_fees-funding
    net_unreal=unreal-opening_fee
    checks={'quantity_error':abs(qty-a['units']),'cash_error':abs(cash-a['cash']),
            'fees_error':abs(fees-a['fees']),'funding_error':abs(funding-a.get('funding',0.)),
            'equity_error':abs(eq-INITIAL-net_realized-net_unreal),'max_mark_error':max_error}
    ok=all(v<1e-5 for v in checks.values())
    outcomes=[e['net_pnl'] for e in closed]; wins=[v for v in outcomes if v>EPS];losses=[v for v in outcomes if v<-EPS]
    pos='long' if qty>EPS else 'short' if qty<-EPS else 'cash'
    if episode is not None:
        episode['held_seconds']=s['last_ts']-episode['entry_ts']
    volume=sum(e['notional'] for e in audit)
    result={'account':name,'group':group,'asof':s['last_ts'],'initial':INITIAL,'equity':eq,'net_pnl':eq-INITIAL,'return':eq/INITIAL-1,
            'cash':a['cash'],'position':pos,'units':qty,'target':a.get('target'),'pending':a.get('pending'),
            'average_entry':basis if qty else None,'gross_realized':gross_realized,'gross_unrealized':unreal,'net_realized':net_realized,'net_unrealized':net_unreal,
            'fees':fees,'funding':funding,'open_entry_fees':opening_fee,'max_dd':a['dd'],'fills':len(audit),'turnover_notional':volume,
            'closed_trades':len(outcomes),'wins':len(wins),'losses':len(losses),'flat_trades':len(outcomes)-len(wins)-len(losses),
            'win_rate':ratio(len(wins),len(outcomes)),'profit_factor':ratio(sum(wins),-sum(losses)),
            'average_win':avg(wins) if wins else None,'average_loss':avg(losses) if losses else None,
            'average_trade':avg(outcomes) if outcomes else None,'average_mfe':avg([e['mfe_usd'] for e in closed]) if closed else None,
            'average_mae':avg([e['mae_usd'] for e in closed]) if closed else None,
            'open_episode':episode,'exit_plan':exit_plan(s,name,pos),'reconciled':ok,'reconciliation_errors':checks,
            'average_execution_vs_mid_bps':sum(e['execution_vs_mid_bps']*e['notional'] for e in audit)/volume if volume else None,
            'risk':risk(marks,name,eq,a['dd'])}
    return result,audit,[dict(account=name,group=group,**e) for e in closed]

def build(states):
    accounts=[];fills=[];closed=[]
    for group,s in states.items():
        for n in s['accounts']:
            a,f,c=attribute(s,n,group);accounts.append(a);fills.extend(f);closed.extend(c)
    return {'version':'BTC-ATTRIBUTION-v1','generated_utc':max(s['last_ts'] for s in states.values()),
            'accounts':accounts,'fills':sorted(fills,key=lambda e:e['ts']),'closed_trades':sorted(closed,key=lambda e:e['exit_ts']),
            'reconciled':all(a['reconciled'] for a in accounts),
            'method':('A position closes when a fill takes its BTC quantity to zero or reverses direction. '
                      'A reversal also opens a new position. Partial reductions and posted funding can realize P&L while the position stays open. '
                      'Exit reviews are conditional. Only observed fills count toward closed trades and win rate. '
                      'The audit uses average cost, observed marks, a zero risk-free rate and a raw BTC midpoint benchmark. All fills are simulated.')}

def csv_text(rows,fields):
    f=io.StringIO();w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows);return f.getvalue()

def position_report(out):
    opened = [a for a in out['accounts'] if a['open_episode']]
    opened.sort(key=lambda a: (a['exit_plan']['review_ts'] or math.inf, a['account']))
    lines = [
        '## Open positions and exit reviews', '',
        f"{len(opened)} open positions and {len(out['accounts'])-len(opened)} cash accounts. "
        'Review times are UTC. The trade history changes only when the strategy records a fill.', '',
        '| Strategy | Side | Opened (UTC) | Review (UTC) | Exit rule |',
        '|---|---|---|---|---|',
    ]
    for a in opened:
        plan = a['exit_plan']
        review = iso(plan['review_ts']) if plan['review_ts'] is not None else 'No fixed date'
        lines.append(f"| {a['account']} | {a['position']} | {iso(a['open_episode']['entry_ts'])} | {review} | {plan['rule']} |")
    lines += ['', '## Closed trades', '']
    if not out['closed_trades']:
        return lines + ['No position has fully closed or reversed yet.']
    lines += ['| Strategy | Side | Opened (UTC) | Closed (UTC) | Final fill price | Reason | Net P&L |',
              '|---|---|---|---|---:|---|---:|']
    for e in reversed(out['closed_trades']):
        lines.append(f"| {e['account']} | {e['direction']} | {iso(e['entry_ts'])} | {iso(e['exit_ts'])} | "
                     f"${e['exit_price']:,.2f} | {e['exit_reason']} | ${e['net_pnl']:,.2f} |")
    return lines

def main():
    states={k:json.loads((ROOT/p).read_text()) for k,p in SOURCES.items()}
    out=build(states);atomic(ROOT/'analytics.json',json.dumps(out,allow_nan=False,separators=(',',':'))+'\n')
    atomic(ROOT/'fills.csv',csv_text(out['fills'],['account','group','ts','side','reason','quantity','price','fee','notional','quote_mid','execution_vs_mid_bps','decision_latency_seconds','gross_realized_on_fill','net_realized_on_fill','quantity_before','quantity_after','equity_after_fill','pnl_after_fill','position_effect']))
    atomic(ROOT/'closed_trades.csv',csv_text(out['closed_trades'],['account','group','entry_ts','exit_ts','direction','entry_price','gross_realized','fees','funding','net_pnl','mfe_usd','mae_usd','exit_price','exit_reason','held_seconds']))
    lines=['# Paper performance and reconciliation','', 'Quote timestamp: '+iso(out['generated_utc']), '', f"Accounts: {len(out['accounts'])}; fills: {len(out['fills'])}; closed trades: {len(out['closed_trades'])}; reconciled: {out['reconciled']}", '', '| Strategy | Net P&L | Realized net | Unrealized net | Closed | Win rate | PF | Reconciled |','|---|---:|---:|---:|---:|---:|---:|---|']
    def fmt(x,style='.2f'):return '—' if x is None else format(x,style)
    for a in out['accounts']:
        lines.append('| '+' | '.join([a['account'],fmt(a['net_pnl']),fmt(a['net_realized']),fmt(a['net_unrealized']),str(a['closed_trades']),fmt(a['win_rate'],'.1%'),fmt(a['profit_factor']),str(a['reconciled'])])+' |')
    lines += [''] + position_report(out)
    lines += ['', '## Methodology', '', out['method'], '',
              'Realized net includes funding and fees allocated to the closed quantity. Unrealized net includes remaining opening fees. '
              'Their sum reconciles to total P&L. The entry and final exit prices are the first and last fills of a position. '
              'Net P&L includes all intervening fills, fees and funding. MFE and MAE use observed marks and fills. Execution cost versus midpoint is modeled.', '',
              'Basic ratios require 30 completed daily pairs and 30 elapsed days. HAC7 requires 90 contiguous pairs, HAC30 and the bootstrap interval require 180, '
              'and conservative quarter Kelly requires 365. Deflated Sharpe requires a complete trial registry. These statistics do not establish predictive performance.', '',
              '[Machine-readable audit](analytics.json) · [Fill audit](fills.csv) · [Closed trades](closed_trades.csv)']
    atomic(ROOT/'ANALYTICS.md','\n'.join(lines)+'\n')
    print(lines[4])
    if not out['reconciled']: print('WARNING: attribution reconciliation failed; see per-account errors. Trading state is unchanged.')

if __name__=='__main__':main()
