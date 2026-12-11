"""Cross-horizon probability agreement on a separate Polymarket sample (Marketlens CC BY 4.0).
One UTC day, snapshot summaries, not full L2 replay; no prediction-market wagers.
"""
import csv,datetime as dt,hashlib,io,json,pathlib,statistics as st,urllib.request,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
BASE='https://raw.githubusercontent.com/marketlenstrade/polymarket-historical-data/main/bitcoin-5m-15m-hourly-2026-06-15/'
D=dt.date(2026,6,15)
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-research/1.0'}),timeout=120) as r:return r.read()
def stamp(x):return int(dt.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp())
def main():
    hashes={};markets={}
    raw=get(BASE+'markets.csv');hashes['markets.csv']=hashlib.sha256(raw).hexdigest()
    for r in csv.DictReader(io.StringIO(raw.decode())):
        if r['outcomes']!='Up|Down':continue
        a,b=stamp(r['open_time']),stamp(r['close_time']);h=(b-a)//60
        if h in (5,15,60):markets[r['market_id']]=(a,b,h)
    raw=get(BASE+'snapshots.csv');hashes['snapshots.csv']=hashlib.sha256(raw).hexdigest()
    grid={};counts={5:0,15:0,60:0}
    for r in csv.DictReader(io.StringIO(raw.decode())):
        if r['market_id'] not in markets:continue
        a,b,h=markets[r['market_id']]
        try:ms=int(r['t_ms']);p=float(r['midpoint']);bid=float(r['best_bid']);ask=float(r['best_ask'])
        except (ValueError,TypeError):continue
        if not a*1000<=ms<b*1000 or not 0<=bid<=p<=ask<=1:continue
        counts[h]+=1
        # Two-second conservative delay; no reading older than 90 seconds.
        first=((ms+2000+59999)//60000)*60
        for t in (first,first+60):
            if t>=b or t-ms/1000>90:continue
            k=(h,t)
            if k not in grid or ms>grid[k][0]:grid[k]=(ms,p,r['market_id'])
    bars={}
    for d in (D-dt.timedelta(days=1),D):
        u='https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1m/BTCUSDT-1m-'+d.isoformat()+'.zip'
        b=get(u);sha=get(u+'.CHECKSUM').decode().split()[0]
        if hashlib.sha256(b).hexdigest()!=sha:raise ValueError('official minute hash mismatch')
        hashes[d.isoformat()]=sha
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            for r in csv.reader(io.StringIO(z.read(z.namelist()[0]).decode('utf-8-sig'))):
                if r and r[0].isdigit():bars[int(r[0])//1000]=tuple(map(float,r[1:5]))
    times=sorted({t for h,t in grid if dt.datetime.fromtimestamp(t,dt.timezone.utc).date()==D})
    def sign(v):return (v>0)-(v<0)
    def delta(h,t):
        z=grid.get((h,t));q=grid.get((h,t-60))
        return z[1]-q[1] if z and q and z[2]==q[2] else None
    def target(rule,t):
        z=[grid.get((h,t)) for h in (5,15,60)]
        s=[sign(x[1]-.5) if x else 0 for x in z]
        if rule.startswith('single'):return s[(5,15,60).index(int(rule[6:]))]
        if not all(z):return 0
        if rule=='majority':return sign(sum(s))
        if rule=='agreement':return s[0] if s[0]==s[1]==s[2] else 0
        if rule=='agreement70':return s[0] if s[0]==s[1]==s[2] and all(abs(x[1]-.5)>=.2 for x in z) else 0
        if rule=='agreement_shift':
            d=[delta(h,t) for h in (5,15,60)]
            return s[0] if s[0]==s[1]==s[2] and all(x is not None and x*s[0]>=.03 for x in d) else 0
        if rule=='agreement_trend':
            return s[0] if s[0]==s[1]==s[2] and t-60 in bars and t-4*3600 in bars and sign(bars[t-60][3]/bars[t-4*3600][0]-1)==s[0] else 0
        return 0
    out={}
    for rule in ('single5','single15','single60','majority','agreement','agreement70','agreement_shift','agreement_trend'):
        for hold in (5,15,60):
            for exits in ('time','tp1.5-sl1','tp2.5-sl1'):
                for fee in (.004,.008):
                    last=0;eq=peak=1.;dd=0.;vals=[]
                    for t in times:
                        direction=target(rule,t)
                        if not direction or t<last or any(t+j*60 not in bars for j in range(hold)):continue
                        entry=bars[t][0];end=t+hold*60;price=bars[end-60][3]
                        if exits!='time':
                            tp=.015 if exits=='tp1.5-sl1' else .025;sl=.01
                            stop=entry*(1-direction*sl);take=entry*(1+direction*tp)
                            for j in range(hold):
                                o,h,l,c=bars[t+j*60]
                                if (l<=stop if direction>0 else h>=stop):
                                    price=min(o,stop) if direction>0 else max(o,stop);end=t+(j+1)*60;break
                                if (h>=take if direction>0 else l<=take):price=take;end=t+(j+1)*60;break
                        ret=direction*(price/entry-1)-fee*(1+price/entry)-(.0003*(end-t)/86400 if direction<0 else 0)
                        vals.append(ret);last=end;eq*=1+.25*ret;peak=max(peak,eq);dd=max(dd,1-eq/peak)
                    out[f'{rule}-{hold}m-{exits}-{int(fee*10000)}bp']={'n':len(vals),'mean_net':st.fmean(vals) if vals else None,'win_rate':sum(x>0 for x in vals)/len(vals) if vals else None,'return_25pct':eq-1,'dd':dd}
    result={'source':'Marketlens (https://marketlens.trade), CC BY 4.0; Polymarket 2026-06-15 snapshot summaries, separate from Predict.fun. Official Binance USD-M 1m underlying price. Assumes Up book orientation from outcomes order; event time plus 2s not verified arrival time; no L2 fills or actual funding. One day descriptive only.','hashes':hashes,'markets':len(markets),'snapshot_counts':counts,'grid_readings':{h:sum(k[0]==h for k in grid) for h in (5,15,60)},'synchronized_minutes':sum(all((h,t) in grid for h in (5,15,60)) for t in times),'results':out}
    (ROOT/'prediction_three_horizon_sample.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n');print(json.dumps(result,indent=2,allow_nan=False))
if __name__=='__main__':main()
