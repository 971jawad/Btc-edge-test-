"""BACM independent immutable source capture; not a decision or fill."""
import datetime as dt, hashlib, json, os, pathlib, urllib.request, urllib.parse, csv, io
UTC=dt.timezone.utc
def now():return dt.datetime.now(UTC)
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BACM-source-evidence/1'}),timeout=15) as r:return r.read()
def collect():
    start=now(); day=start.date()
    begin=day-dt.timedelta(days=730)
    end=day-dt.timedelta(days=1)
    next_mark=dt.datetime.combine(day+dt.timedelta(days=1),dt.time(8),UTC)
    candidates={s:[f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}&cosd={begin}',f'https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={s}&cosd={begin}&vintage_date={end}'] for s in ('GS10','CPIAUCSL')}
    candidates['CapMVRVCur']=['https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?'+urllib.parse.urlencode(dict(assets='btc',metrics='CapMVRVCur',frequency='1d',start_time=str(end-dt.timedelta(days=45)),end_time=str(end),page_size=100))]
    out={'purpose':'prospective source evidence only; not eligible by itself; no signal or fill','captured_for_mark':next_mark.isoformat(),'started_utc':start.isoformat(),'sources':{},'errors':{}}
    for series,urls in candidates.items():
        errors=[]
        for url in urls:
            try:
                raw=fetch(url); received=now()
                if series=='CapMVRVCur':
                    rows=json.loads(raw)['data']
                    if not any(float(x.get(series,'0'))>0 for x in rows if x.get(series)):raise ValueError('no usable data')
                else:
                    rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
                    if not rows or not rows[0][1].startswith(series):raise ValueError('unexpected series')
                    if len(rows)<18:raise ValueError('insufficient history')
                out['sources'][series]={'url':url,'observed_utc':received.isoformat(),'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_response':raw.decode('utf-8')}
                break
            except Exception as e:errors.append({'url':url,'error':str(e)[:200]})
        if errors:out['errors'][series]=errors
    out['completed_utc']=now().isoformat()
    p=pathlib.Path('bacm-input-evidence');p.mkdir(exist_ok=True)
    name=f"{day}-{os.environ['RUN_ID']}-{os.environ['RUN_ATTEMPT']}.json"
    with (p/name).open('x') as f:json.dump(out,f,indent=2);f.write('\n')
    print('BACM inputs captured: '+', '.join(out['sources']),flush=True)
if __name__=='__main__':collect()
