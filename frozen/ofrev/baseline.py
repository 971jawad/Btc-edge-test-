"""Frozen reference replay. Inputs: standard Binance hourly kline CSV and Bitstamp date,open CSV.
No dependencies. Replay ends at end date's opening mark, before its decision.
"""
import argparse, csv, json, math
from datetime import datetime, timezone
from pathlib import Path

SPEC = json.loads(Path(__file__).with_name('spec.json').read_text())
H = 3600000
D = 24 * H
FEE = SPEC['execution']['one_way_cost_fraction']

def ts(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()*1000)

def date(t):
    return datetime.fromtimestamp(t/1000, timezone.utc).date().isoformat()

def read_hourly(path):
    out = {}
    with open(path, newline='') as f:
        for row in csv.reader(f):
            if not row or not row[0].isdigit():
                continue
            t, v, b = int(row[0]), float(row[7]), float(row[10])
            if t in out or t % H or not (math.isfinite(v) and math.isfinite(b) and 0 <= b <= v):
                raise ValueError(f'Invalid or duplicate futures bar: {t}')
            out[t] = (v, b)
    return out

def read_spot(path):
    out = {}
    with open(path, newline='') as f:
        for row in csv.reader(f):
            if not row or len(row[0]) != 10 or row[0][4] != '-':
                continue
            t, p = ts(row[0]), float(row[1])
            if t in out or not math.isfinite(p) or p <= 0:
                raise ValueError(f'Invalid or duplicate spot price: {row[0]}')
            out[t] = p
    return out

def signal(hourly, t):
    bars = [hourly[t + k*H] for k in range(-168, -1)]
    def imbalance(rows):
        vol = sum(v for v, b in rows)
        if vol <= 0:
            raise ValueError('Zero total volume')
        return 2 * sum(b for v, b in rows)/vol - 1
    short, long = imbalance(bars[-23:]), imbalance(bars)
    return short, long, short < 0 and long > 0

def replay(hourly, spot, start, end, terminal_liquidation=False):
    if end <= start or start % D or end % D:
        raise ValueError('Use an increasing UTC date range')
    equity, qty = 1., 0.
    ledger, daily = [], []
    for t in range(start, end, D):
        price, next_price = spot[t], spot[t+D]
        before = equity
        if t == start or datetime.fromtimestamp(t/1000, timezone.utc).weekday() == 0:
            short, long, on = signal(hourly, t)
            target = equity / (price * (1+FEE)) if on else 0.
            fee = FEE * abs(target-qty) * price
            action = 'entry' if qty == 0 and target > 0 else 'exit' if qty > 0 and target == 0 else 'rebalance' if target != qty else 'none'
            ledger.append(dict(date=date(t), short_imbalance=short, long_imbalance=long, active=on, action=action, price=price, quantity_before=qty, quantity_after=target, fee=fee))
            equity -= fee
            qty = target
        equity += qty * (next_price-price)
        if t+D == end and terminal_liquidation:
            equity -= FEE * qty * next_price
            qty = 0.
        daily.append(dict(date=date(t), equity_start=before, equity_end=equity, return_fraction=equity/before-1, quantity=qty))
    return dict(strategy_id=SPEC['strategy_id'], start=date(start), end_mark=date(end), terminal_liquidation=terminal_liquidation, starting_equity=1., ending_equity=equity, return_fraction=equity-1, entries=sum(z['action']=='entry' for z in ledger), exits=sum(z['action']=='exit' for z in ledger), ledger=ledger, daily=daily)

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--futures',required=True); p.add_argument('--spot',required=True)
    p.add_argument('--start',required=True); p.add_argument('--end',required=True)
    p.add_argument('--terminal-liquidation',action='store_true')
    args=p.parse_args()
    print(json.dumps(replay(read_hourly(args.futures),read_spot(args.spot),ts(args.start),ts(args.end),args.terminal_liquidation),indent=2,allow_nan=False))
