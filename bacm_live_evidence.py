"""BACM-v3 independent live Bitstamp evidence; no strategy or fills."""
import datetime as dt, hashlib, json, math, os, pathlib, tempfile, time, urllib.request
UTC=dt.timezone.utc
URL='https://www.bitstamp.net/api/v2/ticker/btcusd/'
def mark_at(now):
    mark=now.replace(hour=8,minute=0,second=0,microsecond=0)
    return mark if 0 <= (now-mark).total_seconds() <= 300 else None
def now_utc():
    return dt.datetime.now(UTC)
def acquire(mark,now=now_utc,fetch=urllib.request.urlopen):
    start=now()
    if mark_at(start)!=mark:return None
    with fetch(urllib.request.Request(URL,headers={'User-Agent':'BACM-paper-evidence/2'}),timeout=10) as response:
        raw=response.read()
    received=now(); q=json.loads(raw)
    tick=dt.datetime.fromtimestamp(int(q['timestamp']),UTC)
    bid,ask=float(q['bid']),float(q['ask'])
    if not math.isfinite(bid) or not math.isfinite(ask) or not 0<bid<=ask:raise ValueError('invalid quote')
    if not (mark_at(received)==mark and 0<=(received-tick).total_seconds()<=90 and abs((tick-mark).total_seconds())<=300):
        return None
    return {'protocol':'BACM-v3-prospective-1','purpose':'quote evidence only; no trade or signal',
            'mark_utc':mark.isoformat(),'request_utc':start.isoformat(),'received_utc':received.isoformat(),
            'source':URL,'source_timestamp':tick.isoformat(),'bid':bid,'ask':ask,
            'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_response':raw.decode('utf-8'),
            'eligible':True,'status':'CONTEMPORANEOUS_QUOTE_EVIDENCE','capture':'hourly live collector'}
def publish(r,git):
    rel='bacm-0800-evidence/'+r['mark_utc'][:10]+'-hourly-live.json'
    for attempt in range(4):
        git('fetch','origin','main')
        head=git('rev-parse','origin/main').stdout.strip()
        existing=git('show',head+':'+rel,check=False)
        if existing.returncode==0:
            old=json.loads(existing.stdout)
            if old.get('eligible') is not True or old.get('mark_utc')!=r['mark_utc']:
                raise ValueError('conflicting evidence; never overwrite')
            return 'already_present'
        blob=git('hash-object','-w','--stdin',stdin=json.dumps(r,sort_keys=True)+'\n').stdout.strip()
        with tempfile.TemporaryDirectory(prefix='bacm-index-') as d:
            env=dict(os.environ,GIT_INDEX_FILE=str(pathlib.Path(d)/'index'))
            git('read-tree',head,env=env)
            git('update-index','--add','--cacheinfo','100644,'+blob+','+rel,env=env)
            tree=git('write-tree',env=env).stdout.strip()
        commit=git('commit-tree',tree,'-p',head,'-m','BACM: append observed 08 UTC quote evidence').stdout.strip()
        if git('push','origin',commit+':refs/heads/main',check=False).returncode==0:return 'published'
        time.sleep(2**attempt)
    raise RuntimeError('evidence publication failed')
def capture_if_due(git,now=now_utc,fetch=urllib.request.urlopen):
    mark=mark_at(now())
    if mark is None:return 'outside_window'
    # Capture before Git operations; never fetch or backfill a historical quote.
    for _ in range(3):
        try:
            r=acquire(mark,now,fetch)
            if r is None:return 'ineligible'
            return publish(r,git)
        except Exception as e:
            print('BACM independent capture retry: '+str(e),flush=True)
    return 'failed'
