"""Predict.fun real free sample: one UTC day, BTC 5m only. No prediction wagers.
Predict underlying BTC futures via observed UP-book midpoint; no invented 15m/1h inputs.
Source: outcometick.com CC BY 4.0, pinned manifest.
"""
import urllib.request,hashlib,gzip,json,csv,io,math,pathlib,statistics as st,tempfile,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
DAY='2026-12-09'
BASE='https://github.com/outcometick/predict.fun-data-samples/releases/latest/download/'
FILES={'BTC-5M-predict-orderbook-2026-12-09.jsonl.gz':'5cac9cd7b0e6577ea12ff2241079e0677561c3d0d97b5d76c31f739d5e2d1599','predict-markets-2026-12-09.jsonl.gz':'57e8148c926759997630cb893798317bb722c0162118a0d8eeafcb0fafe2bbca'}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-research/1.0'}),timeout=120) as f:return f.read()
def main():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)
        for n,h in FILES.items():
            raw=get(BASE+n)
            if hashlib.sha256(raw).hexdigest()!=h:raise ValueError('sample hash mismatch; latest release changed')
            (p/n).write_bytes(raw)
        m={}
        with gzip.open(p/'predict-markets-2026-12-09.jsonl.gz','rt') as f:
            for line in f:
                r=json.loads(line)
                if r.get('asset')=='btc' and int(r['end_sec'])-int(r['start_sec'])==300 and r.get('end_price') is not None and r.get('start_price') is not None:
                    m[str(r['market_id'])]=r
        # Latest book strictly before each minute, within same contract. In-sample sample only.
        snapshots={};count=0;valid=0;brier=0.;resolved=0;ties=0
        with gzip.open(p/'BTC-5M-predict-orderbook-2026-12-09.jsonl.gz','rt') as f:
            for line in f:
                count+=1;r=json.loads(line);key=str(r['market_id']);z=m.get(key)
                if not z:continue
                sec=int(r['recv_ms'])/1000;start=int(z['start_sec']);end=int(z['end_sec'])
                if not start<=sec<end:continue
                ob=r['payload']
                if not ob.get('bids') or not ob.get('asks'):continue
                bid=max(float(x[0]) for x in ob['bids']);ask=min(float(x[0]) for x in ob['asks'])
                if not 0<=bid<=ask<=1:continue
                prob=(bid+ask)/2;valid+=1
                outcome=(float(z['end_price'])>float(z['start_price']))
                if float(z['end_price'])==float(z['start_price']):ties+=1
                else:brier+=(prob-outcome)**2;resolved+=1
                t=(int(sec)//60+1)*60
                if t>=end or t-sec>30:continue
                k=(key,t)
                if k not in snapshots or sec>snapshots[k][0]:snapshots[k]=(sec,prob,bid,ask)
        # Official one-minute futures candles; no prediction-market trades are assumed.
        url='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1m/BTCUSDT-1m-'+DAY+'.zip'
        raw=get(url);checksum=get(url+'.CHECKSUM').decode().split()[0]
        if hashlib.sha256(raw).hexdigest()!=checksum:raise ValueError('futures hash mismatch')
        bars={}
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for row in csv.reader(io.StringIO(z.read(z.namelist()[0]).decode('utf-8-sig'))):
                if row and row[0].isdigit():bars[int(row[0])//1000]=tuple(map(float,row[1:5]))
        if len(bars)!=1440 or any(y-x!=60 for x,y in zip(sorted(bars),sorted(bars)[1:])):raise ValueError('minute coverage gap')
        rules=('direction','confidence70','shift10','direction_shift_agree')
        out={}
        for rule in rules:
            for hold in (5,15,60):
                for tp,sl in ((.015,.01),(.025,.01),(None,None)):
                    for cost in (.004,.008):
                        trades=[];last=-1;eq=peak=1.;dd=0.;used=set()
                        for (k,t),(sec,prob,bid,ask) in sorted(snapshots.items(),key=lambda x:x[0][1]):
                            prev=snapshots.get((k,t-60));shift=prob-prev[1] if prev else None
                            direction=1 if prob>.5 else -1 if prob<.5 else 0
                            if rule=='confidence70' and max(prob,1-prob)<.7:continue
                            if rule=='shift10':
                                if shift is None or abs(shift)<.1:continue
                                direction=1 if shift>0 else -1
                            if rule=='direction_shift_agree' and (shift is None or abs(shift)<.1 or direction*shift<=0):continue
                            if not direction or t<last or k in used or any(t+j*60 not in bars for j in range(hold)):continue
                            # Signal known before minute open. No overlapping positions. Worst path on ambiguous TP/SL.
                            entry=bars[t][0];exit=None;end=t+hold*60
                            for j in range(hold):
                                u=t+j*60;o,h,l,c=bars[u]
                                if tp is not None:
                                    stop=entry*(1-direction*sl);take=entry*(1+direction*tp)
                                    hitstop=l<=stop if direction>0 else h>=stop
                                    hittake=h>=take if direction>0 else l<=take
                                    if hitstop:exit=min(o,stop) if direction>0 else max(o,stop);end=u+60;break
                                    if hittake:exit=take;end=u+60;break
                                if j==hold-1:exit=c
                            ret=direction*(exit/entry-1)-cost*(1+exit/entry)-(.0003*(end-t)/86400 if direction<0 else 0)
                            trades.append(ret);used.add(k);last=end;eq*=1+.25*ret;peak=max(peak,eq);dd=max(dd,1-eq/peak)
                        n=len(trades);name=f'{rule}-{hold}m-tp{tp}-sl{sl}-{int(cost*10000)}bp'
                        out[name]={'trades':n,'mean_net_notional':st.fmean(trades) if n else None,'win_rate':sum(x>0 for x in trades)/n if n else None,'equity_return_25pct':eq-1,'max_closed_trade_dd':dd}
        result={'source':'outcometick.com CC BY 4.0, checksum-pinned sample 2026-12-09; Binance USD-M official 1m data','rows':count,'valid_in_window_book_rows':valid,'resolved_nonpush_rows':resolved,'push_rows':ties,'book_mid_brier_snapshot_weighted':brier/resolved if resolved else None,'markets':len(m),'minute_readings':len(snapshots),'note':'Only 5m market order books in public sample; 15m and 60m refer to UNDERLYING BTC holding horizon, not prediction readings. No cross-horizon agreement tested. Midpoint probability assumes UP book, verify orientation against source market definitions; no actual prediction wagers. Fee stress is futures not venue betting fees. One day cannot establish alpha. Every valid book row included in descriptive calibration; trading uses minute grid and one entry per market. No historical orderbook fills.','results':out}
        (ROOT/'prediction_sample_results.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n');print(json.dumps(result,indent=2,allow_nan=False))
if __name__=='__main__':main()
