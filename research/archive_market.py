"""Persistent official futures research archive; paper only, no keys.
Monthly USD-M BTCUSDT 1h klines and daily partial-month files; verify published checksums.
Raw ZIP files are kept in git, immutable once accepted. Missing files are explicit.
"""
import concurrent.futures as cf, datetime as dt, hashlib, io, json, os, pathlib, re, time, urllib.request, zipfile, csv, math
ROOT=pathlib.Path(__file__).resolve().parent
RAW=ROOT/'archive'; RAW.mkdir(exist_ok=True)
BASE='https://data.binance.vision/data/futures/um'
START=dt.date(2020,1,1)
def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'BTC-public-research/1.0'}),timeout=25) as f: return f.read()
        except Exception:
            if i==2: raise
            time.sleep(2**i)
def sha(b): return hashlib.sha256(b).hexdigest()
def month_after(d): return (d.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
def jobs(today):
    d=START
    while month_after(d)<=today:
        n=month_after(d); tag=d.strftime('%Y-%m')
        for kind,interval in [('klines','1h'),('markPriceKlines','1h'),('fundingRate','')]:
            sub=f'{kind}/BTCUSDT'+('/'+interval if interval else '')
            name='BTCUSDT-'+(interval+'-' if interval else 'fundingRate-')+tag+'.zip'
            yield (kind+'-'+tag,BASE+'/monthly/'+sub+'/'+name,d,n)
        d=n
    while d<today:
        n=d+dt.timedelta(days=1); tag=d.isoformat()
        for kind in ('klines','markPriceKlines','metrics'):
            sub=kind+'/BTCUSDT'+('/1h' if kind!='metrics' else '')
            name='BTCUSDT-'+('1h-' if kind!='metrics' else 'metrics-')+tag+'.zip'
            yield (kind+'-'+tag,BASE+'/daily/'+sub+'/'+name,d,n)
        d=n
def verify(raw,kind,start,end):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files=z.namelist()
        if len(files)!=1 or not files[0].endswith('.csv'): raise ValueError('unexpected archive members')
        if kind not in ('klines','markPriceKlines'): return
        seen=set()
        with z.open(files[0]) as f:
            for row in csv.reader(io.TextIOWrapper(f,encoding='utf-8-sig')):
                if not row or not row[0].isdigit(): continue
                ts=int(row[0])//1000
                if ts%3600 or ts in seen: raise ValueError('duplicate/off-grid timestamp')
                o,h,l,c=map(float,row[1:5])
                if not all(map(math.isfinite,(o,h,l,c))) or not 0<l<=min(o,c)<=max(o,c)<=h: raise ValueError('invalid OHLC')
                seen.add(ts)
        a=int(dt.datetime.combine(start,dt.time(),dt.timezone.utc).timestamp())
        b=int(dt.datetime.combine(end,dt.time(),dt.timezone.utc).timestamp())
        if seen!=set(range(a,b,3600)): raise ValueError('hourly coverage gap')
def one(job):
    name,url,start,end=job
    kind=name.split('-')[0]; p=RAW/(name+'.zip'); side=RAW/(name+'.json')
    try:
        if p.exists() and side.exists():
            meta=json.loads(side.read_text())
            if sha(p.read_bytes())!=meta['sha256'] or meta['url']!=url: raise ValueError('local archive integrity mismatch')
            return meta
        checksum=get(url+'.CHECKSUM').decode().split()[0].lower()
        if not re.fullmatch('[a-f0-9]{64}',checksum): raise ValueError('invalid checksum')
        raw=get(url)
        if sha(raw)!=checksum: raise ValueError('checksum mismatch')
        verify(raw,kind,start,end)
        meta={'name':name,'url':url,'sha256':checksum,'bytes':len(raw),'observed_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'status':'verified'}
        tmp=p.with_suffix('.tmp');tmp.write_bytes(raw);os.replace(tmp,p)
        tmp=side.with_suffix('.tmp');tmp.write_text(json.dumps(meta,sort_keys=True)+'\n');os.replace(tmp,side)
        return meta
    except Exception as e: return {'name':name,'url':url,'status':'missing','error':str(e)[:180]}
def main():
    today=dt.datetime.now(dt.timezone.utc).date()
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        rows=list(pool.map(one,jobs(today)))
    missing=[r for r in rows if r['status']!='verified']
    out={'date_utc':today.isoformat(),'verified':len(rows)-len(missing),'missing':len(missing),'sources':rows,'scope':'futures hourly OHLC, mark OHLC, monthly funding and current-month daily metrics; not historical executable order books or full historical OI'}
    (ROOT/'archive_manifest.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps({k:v for k,v in out.items() if k!='sources'}),flush=True)
if __name__=='__main__':main()
