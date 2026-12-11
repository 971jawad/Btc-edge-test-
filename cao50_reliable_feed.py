"""Redundant, append-only public Binance final-candle collector.
Only public market data. Every completed candle is published immediately.
Runs exclusively on an ephemeral GitHub Actions checkout, never on user files.
"""
import argparse, datetime as dt, hashlib, json, os, pathlib, subprocess, time
import websocket
from cao50_capture import URL, valid, iso
ROOT=pathlib.Path(__file__).resolve().parent
def run_git(*args,check=True):
    p=subprocess.run(['git',*args],cwd=ROOT,text=True,capture_output=True,timeout=35)
    if check and p.returncode: raise RuntimeError('git '+args[0]+': '+p.stderr[-600:])
    return p
def make_record(raw,received,started):
    z=json.loads(raw); opening=valid(z,received)
    return {'source':URL,'request_utc':iso(started),'received_utc':iso(received),
            'received_ts':received,'open_ts':opening,'raw_sha256':hashlib.sha256(raw.encode()).hexdigest(),'raw_message':raw}
def validate_record(r):
    raw=r['raw_message']
    if r['source']!=URL or hashlib.sha256(raw.encode()).hexdigest()!=r['raw_sha256']:raise ValueError('record hash/source mismatch')
    if valid(json.loads(raw),float(r['received_ts']))!=r['open_ts']:raise ValueError('record opening mismatch')
    if r['received_utc']!=iso(float(r['received_ts'])):raise ValueError('record timestamp mismatch')
    return json.loads(raw)['k']
def equivalent(a,b):
    return a['open_ts']==b['open_ts'] and validate_record(a)==validate_record(b)
def publish(r):
    if os.environ.get('GITHUB_ACTIONS')!='true':raise RuntimeError('publication requires ephemeral Actions checkout')
    validate_record(r); rel='cao50-feed/'+str(r['open_ts'])+'.json'
    for attempt in range(5):
        try:
            run_git('fetch','origin','main')
            existing=run_git('show','origin/main:'+rel,check=False)
            if existing.returncode==0:
                if not equivalent(json.loads(existing.stdout),r):raise ValueError('conflicting final candle; never overwrite')
                return 'already_present'
            # Only the temporary Actions checkout is switched; original evidence is retained in runner temp.
            run_git('checkout','--detach','origin/main')
            path=ROOT/rel; path.parent.mkdir(exist_ok=True)
            if path.exists():raise ValueError('untracked local evidence conflict')
            with path.open('x') as f:json.dump(r,f,sort_keys=True);f.write('\n')
            run_git('add','--',rel)
            run_git('commit','-m','CAO50: append verified final Binance kline '+iso(r['open_ts']))
            p=run_git('push','origin','HEAD:main',check=False)
            if p.returncode==0:return 'published'
            print('Publication contention; retry against current remote head',flush=True)
        except ValueError:raise
        except Exception as e:print('Publication retry: '+str(e),flush=True)
        time.sleep(min(16,2**attempt))
    raise RuntimeError('publication failed after retries; evidence retained in runner temp')
def flush_pending(pending):
    for p in sorted(pending.glob('*.json')):
        try:
            r=json.loads(p.read_text()); status=publish(r)
            print(json.dumps({'status':status,'open_utc':iso(r['open_ts']),'received_utc':r['received_utc'],'sha256':r['raw_sha256']}),flush=True)
            p.unlink()
        except Exception as e:print(json.dumps({'status':'publication_pending','path':p.name,'error':str(e)}),flush=True)
def capture_session(hours):
    if os.environ.get('GITHUB_ACTIONS')!='true':raise RuntimeError('Actions only')
    pending=pathlib.Path(os.environ['RUNNER_TEMP'])/'cao50-pending';pending.mkdir(exist_ok=True)
    start=time.time(); deadline=start+hours*3600 if hours else (int(start)//3600+1)*3600+95
    captured=0; seen=set()
    while time.time()<deadline:
        flush_pending(pending); began=time.time()
        try:
            ws=websocket.create_connection(URL,timeout=15)
            try:
                while time.time()<deadline:
                    raw=ws.recv(); received=time.time(); z=json.loads(raw)
                    if z.get('k',{}).get('x') is not True:continue
                    r=make_record(raw,received,began); t=r['open_ts']
                    if t in seen:continue
                    if t+3600<start-120:raise ValueError('stale candle')
                    seen.add(t);captured+=1
                    p=pending/(str(t)+'.json')
                    with p.open('x') as f:json.dump(r,f,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
                    flush_pending(pending)
                    if not hours:
                        if list(pending.glob('*.json')):raise RuntimeError('single capture not published')
                        return
            finally:ws.close()
        except Exception as e:
            print(json.dumps({'status':'stream_retry','utc':iso(time.time()),'error':str(e)}),flush=True)
            time.sleep(3)
    flush_pending(pending)
    if list(pending.glob('*.json')):raise RuntimeError('unpublished evidence remains')
    if not captured:raise RuntimeError('no final candles captured')
    print(json.dumps({'status':'session_complete','captured':captured}),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--hours',type=float,default=0);a=p.parse_args()
    if not 0<=a.hours<=4:raise ValueError('session must be 0 to 4 hours')
    capture_session(a.hours)
