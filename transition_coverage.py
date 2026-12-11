"""Independent finalized Binance USD-M hourly coverage auditor.
Uses original exchange archives and verified public final stream only.
Never places, backdates, or changes paper trades.
"""
import json, pathlib, time, os
import numpy as np
import transition_paper as p
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'transition-coverage'
def main():
    p.OUT=OUT
    now=time.time();slot=int(now)//p.H*p.H;ev=[]
    b=p.candles(slot,ev)
    audit=next(x for x in reversed(ev) if 'expected_closed_hours' in x)
    start=int(b[0,0]);expected=audit['expected_closed_hours'];missing=audit['missing_hours_utc']
    oldpath=OUT/'summary.json';old=json.loads(oldpath.read_text()) if oldpath.exists() else {}
    prior=set(old.get('missing_hours_utc',[]));current=set(missing)
    repaired=sorted(prior-current)
    # Explicitly distinguish verified historical coverage from actually timely observation.
    observed=[]
    from cao50_reliable_feed import validate_record
    for f in sorted((ROOT/'cao50-feed').glob('*.json')):
        try:
            rec=json.loads(f.read_text());k=validate_record(rec)
            t=int(rec['open_ts'])
            if start<=t<slot:observed.append(t)
        except Exception as e:ev.append({'invalid_stream_record':f.name,'error':str(e)[:200]})
    observed=set(observed)
    # Last seven UTC days, plus separate deployment-period record. A gap recovered
    # from an archive never counts as a live observation made at its boundary.
    launch=1797015600 # 2026-12-11 19:00 UTC, first recorded paper observation slot
    recent_start=max(start,launch)
    due=list(range(recent_start,slot,p.H));timely=[t for t in due if t in observed]
    consecutive=0
    for row in b[-2::-1]:
        if not np.isfinite(row[4]):break
        consecutive+=1
    rec={'version':'transition-finalized-coverage-v1','checked_utc':p.iso(time.time()),'decision_slot_utc':p.iso(slot),'source':'Binance USD-M BTCUSDT 1h; checksum archives and validated finalized stream','status':'COMPLETE' if not missing else 'INCOMPLETE','expected_closed_hours':expected,'verified_closed_hours':expected-len(missing),'coverage_fraction':(expected-len(missing))/expected,'missing_closed_hours':len(missing),'missing_hours_utc':missing,'recovered_since_previous_audit':repaired,'new_missing_since_previous_audit':sorted(current-prior),'last_finalized':audit['last_finalized'],'last_hour_available':audit['last_hour_available'],'consecutive_finalized_hours':consecutive,'post_launch_closed_hours':len(due),'post_launch_timely_stream_hours':len(timely),'post_launch_missing_timely_stream_hours_utc':[p.iso(t) for t in due if t not in observed],'source_evidence':ev,'note':'Retrospective archive recovery repairs feature inputs only, never missed paper fills or timely-stream coverage. GitHub Actions and exchange publication can be delayed.'}
    OUT.mkdir(exist_ok=True);p.write(oldpath,rec)
    log=OUT/'audit.jsonl'
    with log.open('a') as f:f.write(json.dumps({k:v for k,v in rec.items() if k!='source_evidence'},separators=(',',':'))+'\n')
    print(json.dumps({k:v for k,v in rec.items() if k!='source_evidence'},indent=2),flush=True)
if __name__=='__main__':main()
