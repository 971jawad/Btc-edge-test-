"""Daily and January 5 cutoff evidence report for independent live paper accounts."""
import json, pathlib, datetime as dt, math, statistics as st
ROOT=pathlib.Path(__file__).resolve().parent/'live-transition'
UTC=dt.timezone.utc;D=86400;H=3600
CUTOFF=int(dt.datetime(2027,1,6,tzinfo=UTC).timestamp())
def ts(s):return dt.datetime.fromisoformat(s).timestamp()
def pct(x):return None if x is None else x*100
def summarize(a,cutoff):
    obs=[x for x in a['observations'] if x['slot']<cutoff and ts(x['utc'])<cutoff]
    fills=[x for x in a['fills'] if ts(x['utc'])<cutoff]
    if not obs:return {'observed_slots':0,'eligible_slots':max(0,(cutoff-1)//H-int(a['started'])//H+1),'return_pct':None,'fills':len(fills),'status':'NO_OBSERVATIONS'}
    unique={x['slot']:x for x in obs};o=list(unique.values());last=o[-1]
    expected=max(1,(cutoff-1)//H-int(a['started'])//H+1)
    valid=sum(not x['errors'] for x in o);equity=[10000.]+[x['equity'] for x in obs];peak=10000.;dd=0.
    for e in equity:peak=max(peak,e);dd=max(dd,1-e/peak)
    # Compare only consecutive UTC day closing slots; gaps are explicitly omitted.
    days={x['slot']//D:x for x in o if x['slot']%D==23*H and not x['errors']}
    daily=[days[d]['equity']/days[d-1]['equity']-1 for d in sorted(days) if d-1 in days and days[d-1]['equity']>0]
    # Nonoverlapping complete UTC weeks, Sunday end to Sunday end.
    weeks=[days[d]['equity']/days[d-7]['equity']-1 for d in sorted(days) if (d+3)%7==6 and d-7 in days and all(k in days for k in range(d-7,d+1)) and days[d-7]['equity']>0]
    return {'observed_slots':len(o),'eligible_slots':expected,'signal_valid_slots':valid,'coverage_pct':100*len(o)/expected,'signal_coverage_pct':100*valid/expected,'return_pct':100*(last['equity']/10000-1),'equity':last['equity'],'fills':len(fills),'fees':last['fees'],'observed_dd_pct':100*dd,'funding_actual':last['funding_actual'],'funding_estimate':last['funding_estimate'],'pending_funding':last['pending_funding'],'daily_samples':len(daily),'positive_daily_pct':100*sum(r>0 for r in daily)/len(daily) if daily else None,'weekly_samples':len(weeks),'positive_weekly_pct':100*sum(r>0 for r in weeks)/len(weeks) if weeks else None,'last_observation':last['utc'],'status':'PROVISIONAL_FUNDING' if last['pending_funding'] else 'OBSERVED'}
def report(cutoff,label):
    rows={}
    for p in sorted((ROOT/'accounts').glob('*.json')):
        a=json.loads(p.read_text());rows[p.stem]=summarize(a,cutoff)
    return {'label':label,'cutoff_utc':dt.datetime.fromtimestamp(cutoff,UTC).isoformat(),'generated_utc':dt.datetime.now(UTC).isoformat(),'note':'No backfilled fills; observed marks only, UTC closing-slot daily/weekly returns omit gaps, no statistical alpha claim. Funding may be provisional or unpriced; January cutoff snapshot is not retroactively overwritten. All accounts independent counterfactuals.','accounts':rows}
def main():
    now=int(dt.datetime.now(UTC).timestamp());cutoff=(now//H+1)*H
    p=ROOT/'performance.json';p.write_text(json.dumps(report(cutoff,'Live prospective performance'),separators=(',',':'),allow_nan=False)+'\n')
    if now>=CUTOFF:
        p=ROOT/'january-5-review.json'
        if not p.exists():p.write_text(json.dumps(report(CUTOFF,'Through January 5, 2027 UTC'),indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
