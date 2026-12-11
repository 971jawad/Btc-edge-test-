"""Capture only FINAL official public Binance USD-M BTCUSDT hourly klines.
No authenticated API, order operations or unfinished candles. Missing hours stay missing.
"""
import datetime as dt, hashlib, json, math, os, pathlib, time, websocket
P=pathlib.Path(__file__).resolve().parent/'cao50-feed'
URL='wss://fstream.binance.com/market/ws/btcusdt@kline_1h'
UTC=dt.timezone.utc
def iso(t):return dt.datetime.fromtimestamp(t,UTC).isoformat()
def valid(z,received):
    k=z['k']; t=int(k['t']); end=int(k['T']); event=int(z['E'])
    if z['e']!='kline' or z['s']!='BTCUSDT' or k['s']!='BTCUSDT' or k['i']!='1h' or k['x'] is not True:raise ValueError('not a final BTCUSDT hourly kline')
    if t%3600000 or end!=t+3599999 or event<end or event>received*1000+5000 or received*1000-event>120000:raise ValueError('invalid or stale final candle timing')
    o,h,l,c,v,q,b=map(float,(k['o'],k['h'],k['l'],k['c'],k['v'],k['q'],k['Q']))
    if not all(math.isfinite(x) for x in (o,h,l,c,v,q,b)) or not 0<l<=min(o,c)<=max(o,c)<=h or not 0<=b<=q or v<0:raise ValueError('invalid final candle')
    return t//1000
def capture():
    t=time.time(); elapsed=t%3600
    # Start early enough to tolerate hosted-runner queue delays. If a run starts
    # after a boundary, stay connected for the next real close rather than invent a missed candle.
    if elapsed<2100:
        print('Early start: waiting for the next actual hourly close; no historical capture or fill',flush=True)
    deadline=(int(t)//3600+1)*3600+95
    P.mkdir(exist_ok=True)
    while time.time()<deadline:
        started=time.time()
        try:
            ws=websocket.create_connection(URL,timeout=15)
            try:
                while time.time()<deadline:
                    raw=ws.recv(); received=time.time(); z=json.loads(raw)
                    if z.get('k',{}).get('x') is not True:continue
                    opening=valid(z,received)
                    if opening!=int(t)//3600*3600:raise ValueError('unexpected closed candle hour')
                    r={'source':URL,'request_utc':iso(started),'received_utc':iso(received),'received_ts':received,'open_ts':opening,'raw_sha256':hashlib.sha256(raw.encode()).hexdigest(),'raw_message':raw}
                    path=P/(str(opening)+'.json')
                    if path.exists():
                        old=json.loads(path.read_text())
                        if json.loads(old['raw_message'])['k']!=z['k']:raise ValueError('existing candle differs')
                        print('Already recorded final candle; no overwrite');return
                    with path.open('x') as f:
                        json.dump(r,f,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
                    print(json.dumps({'status':'FINAL_KLINE_CAPTURED','opening_utc':iso(opening),'received_utc':iso(received),'path':str(path),'sha256':r['raw_sha256']}))
                    return
            finally:ws.close()
        except Exception as e:
            print(json.dumps({'status':'connection_attempt_failed','time':iso(time.time()),'error':str(e)}),flush=True)
            time.sleep(2)
    raise SystemExit('No final candle observed; preserve missing hour')
if __name__=='__main__':capture()
