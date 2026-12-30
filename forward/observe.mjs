// Public quotes only. No broker, keys, or order endpoints.
import fs from 'node:fs'
import crypto from 'node:crypto'
import assert from 'node:assert/strict'
const D=86400000,H=D/24,B=H/2,now=Date.now,iso=t=>new Date(t).toISOString()
const floor=(t,p)=>Math.floor(t/p)*p, mean=a=>a.reduce((x,y)=>x+y,0)/a.length
const hash=x=>crypto.createHash('sha256').update(x).digest('hex')
const file='forward/results/', read=p=>JSON.parse(fs.readFileSync(p,'utf8'))
const names=['Cycle + Shorts R1','Trend + Shorts + Vol R1','UDS-LS25 recovered mirror','Trend + Selective Rebalancing R1','Reduced Long/Short R1','Trend Vol25 R1','Conservative Trend R1','CAH-50 hourly proxy R1','CA-LS25 no-band mirror','XRM48 R1','HYBRID-EQUAL48 DK1','DTM48 R1']
const fresh=()=>({cash:10000,units:0,fees:0,carry:0,peak:10000,equity:10000,dd:0,fills:0,last:0,target:0})
const valid=x=>Number.isFinite(x)&&x>0
function mark(a,q,w,fee,band=0,gold=false){
 const {t,bid,ask}=q,mid=(bid+ask)/2
 assert(valid(bid)&&valid(ask)&&ask>=bid&&ask/bid<1.005&&t>a.last)
 if(a.last){
   const cost=gold?Math.abs(a.units)*(a.units>0 ? .9503 : .054)*(floor(t,D)-floor(a.last,D))/D:
    Math.max(0,-a.units)*a.mid*.0003*(t-a.last)/D
   a.carry+=cost;a.cash-=cost
 }
 a.last=t;a.mid=mid
 const update=()=>{a.equity=a.cash+a.units*mid;a.peak=Math.max(a.peak,a.equity);a.dd=Math.max(a.dd,1-a.equity/a.peak);if(a.equity<=0)a.halt=true}
 update()
 if(w==null||a.halt)return
 assert(Number.isFinite(w)&&Math.abs(w)<=1)
 if(w!==0&&Math.abs(w-a.units*mid/a.equity)<band)return
 a.target=w
 const side=w*a.equity>mid*a.units?1:-1,px=side>0?ask:bid
 const delta=(w*a.equity-mid*a.units)/(mid+w*(px-mid+side*fee*px))
 if(Math.abs(delta*px)<.01)return
 const f=Math.abs(delta)*px*fee
 a.cash-=delta*px+f;a.fees+=f;a.units=w===0?0:a.units+delta;a.fills++;update()
 return {delta,px,fee:f}
}
function btcModel(c,cycle,bear){
 const p=c.at(-1),r=c.slice(-31).slice(1).map((x,i)=>Math.log(x/c.at(i-31)))
 const mu=mean(r),vol=Math.max(.05,Math.sqrt(365*mean(r.map(x=>(x-mu)**2))))
 const trend=p>mean(c.slice(-90)),short=bear&&p<mean(c.slice(-10))
 const dir=cycle&&trend?1:short?-1:0
 const size=v=>Math.min(1,v/vol)
 return [cycle?1:short?-1:0,dir*size(.35),null,cycle&&trend?size(.35):0,.75*dir*size(.35),cycle&&trend?size(.25):0,cycle&&trend?size(.25):0]
}
function goldModel(rows){
 assert(rows.length>=482)
 const data=[1,2,3].map(j=>{
  const c=rows.slice(-482,-1).map(r=>r[j])
  const sq=c.slice(1).map((p,i)=>Math.log(p/c[i])**2)
  const sigma=h=>Math.sqrt(Math.max(1e-14,mean(sq.slice(-h))))
  const ret=Math.log(c.at(-1)/c.at(-49))
  return {z:ret/(sigma(480)*Math.sqrt(48)),ratio:sigma(48)/sigma(480),ret}
 })
 const [g,e,u]=data.map(x=>x.z),o=(e+u)/2,regime=data.map(x=>x.ratio).sort((a,b)=>a-b)[1]
 const sign=x=>Math.abs(x)<.5?0:Math.sign(x),xrm=sign(g-o)
 return {data,regime,xrm,hybrid:(xrm+(regime>=1.15?sign(g)+sign((g+o)/2):0))/3,dtm:sign(g)}
}
async function api(path){
 const r=await fetch('https://www.bitstamp.net/api/v2/'+path,{signal:AbortSignal.timeout(20000)})
 if(!r.ok)throw Error('Bitstamp '+r.status)
 return r.json()
}
async function bitcoin(s){
 const base=read('state.json'),uds=read('recovered_state.json'),start=now(),day=floor(start,D),hour=floor(start,H)
 const bars=base.bars.filter(x=>x[0]*1000<day),c=bars.map(x=>x[4])
 assert(c.length>=365&&bars.every((x,i)=>valid(x[4])&&x[0]*1000===day-D*(bars.length-i)),'waiting for complete daily series')
 const age=(day-Date.UTC(2024,3,20))/D,bear=new Date(day).getUTCFullYear()%4===2
 assert(day<Date.UTC(2028,0,1),'renew halving calendar')
 const peak=Math.max(...c),cycle=!bear&&(age<540||age>=905)&&!(age>=540&&c.at(-1)<=.8*peak&&c.length-c.indexOf(peak)<364)
 const targets=btcModel(c,cycle,bear),issues=[]
 let hourly=null
 try{
  const h=(await api('ohlc/btcusd/?step=3600&limit=100&exclude_current_candle=true')).data.ohlc.filter(x=>+x.timestamp*1000<hour).slice(-90)
  const p=h.map(x=>+x.close)
  assert(h.length===90&&h.every((x,i)=>+x.timestamp*1000===hour-(90-i)*H&&valid(p[i])))
  hourly={last:p.at(-1),ma:mean(p),prev:p.at(-31)}
  targets[7]=cycle&&hourly.last>hourly.ma&&hourly.last>hourly.prev ? .5 : 0
 }catch{issues.push('CAH missing hourly data')}
 for(const [i,d,k] of [[2,uds,'UDS-LS25-Recovered-v1-40bp'],[8,base,'CA-LS25-no-band']]){
  const a=d.accounts[k],ts=d.last_ts*1000
  if(ts>=day&&ts<=start&&start-ts<3*H&&!a.halted&&Number.isFinite(a.target))targets[i]=a.target
  else issues.push(k+' stale or halted')
 }
 const decision=now()
 const tick=await api('ticker/btcusd/'),q={t:+tick.timestamp*1000,bid:+tick.bid,ask:+tick.ask}
 assert(q.t<=now()&&now()-q.t<180000&&q.t>=hour&&floor(now(),H)===hour,'stale BTC quote')
 const fills={},orders={}
 for(let i=0;i<9;i++){
  const a=s.books[i],slot=i===7?hour:day,mirror=i===2||i===8
  const due=mirror?targets[i]!==a.target||(i===2&&Math.abs(a.units*a.mid/a.equity-targets[i])>=.05):a.slot!==slot
  const w=due?targets[i]??null:null
  if(w!=null){a.slot=slot;orders[i]=w}
  const f=mark(a,q,w,i===8?.008:.004,[3,6].includes(i) ? .05 : i===7 ? .15 : 0)
  if(f)fills[i]=f
 }
 return {decision,q,issues,cycle,bear,hourly,targets,orders,fills,dailyClose:c.at(-1),sourceTimes:[base.last_ts,uds.last_ts]}
}
async function gold(s){
 const {getHistoricalRates,getRealTimeRates}=await import('dukascopy-node')
 const start=now(),boundary=floor(start,B),day=floor(start,D)
 const symbols=['xauusd','eurusd','usa500idxusd']
 const maps=await Promise.all(symbols.map(async instrument=>{
  const config={instrument,timeframe:'m30',format:'array',priceType:'bid',useCache:false,retryCount:2}
  const from=s.rows?.length?Math.min(day-D,floor(s.rows.at(-1)[0],D)):day-25*D
  const past=await getHistoricalRates({...config,dates:{from:new Date(from),to:new Date(day)}})
  const recent=await getRealTimeRates({...config,dates:{from:new Date(day)}})
  const out=new Map()
  for(const r of [...past,...recent])if(r[0]%B===0&&r[0]<boundary&&r.slice(1,5).every(valid)&&r[2]>=r[4]&&r[3]<=r[4])out.set(r[0],r[4])
  return out
 }))
 const old=s.rows||[],last=old.at(-1)?.[0]??0
 const incoming=[...maps[0].keys()].filter(t=>t>last&&maps.every(m=>m.has(t))).sort((a,b)=>a-b).map(t=>[t,...maps.map(m=>m.get(t))])
 const rows=[...old,...incoming].slice(-900)
 s.rows=rows
 if(rows.length<482||rows.at(-1)[0]!==boundary-B)return {status:'WAIT_COMMON_BAR',count:rows.length,last:rows.at(-1)?.[0]}
 const model=goldModel(rows),decision=now()
 const ticks=await getRealTimeRates({instrument:'xauusd',timeframe:'tick',format:'array',last:10})
 const [t,ask,bid]=ticks.filter(r=>r[0]<=now()).sort((a,b)=>a[0]-b[0]).at(-1)||[]
 assert(t>=boundary&&now()-t<120000&&floor(now(),B)===boundary,'waiting for fresh XAU quote')
 const q={t,ask,bid},orders={},fills={}
 const added=s.boundary?rows.filter(r=>r[0]>=s.boundary).length:0
 if(s.boundary)assert(rows[0][0]<s.boundary,'cadence anchor missing')
 const n=(s.n||0)+added
 const missed=s.boundary&&added?Math.max(0,Math.floor((n-1)/48)-Math.floor(s.n/48)):0
 const due=(!s.boundary||added>0)&&n%48===0
 if(due){orders[9]=model.xrm;orders[10]=model.hybrid}
 const a=s.books[11]
 if(a.units&&n>=a.exit){orders[11]=0;a.cool=n+1}
 else if(!a.units&&n>=(a.cool||0)&&Math.abs(model.data[0].ret)>2*(.0008+(ask-bid)/bid)&&model.dtm){
  orders[11]=model.dtm;a.exit=n+48
 }
 for(const i of [9,10,11]){
  const f=mark(s.books[i],q,orders[i],.0004,0,true)
  if(f)fills[i]=f
 }
 s.boundary=boundary;s.n=n
 return {status:'OBSERVED',q,n,missed,added,decision,signalBar:rows.at(-2)[0],model,orders,fills}
}
function tests(){
 const a=fresh(),q={bid:99,ask:101,t:1}
 assert.throws(()=>mark(a,q,1,.004))
 q.bid=100;q.ask=100.1
 mark(a,q,1,.004);assert(Math.abs(a.cash)<1e-8&&a.equity<10000)
 assert.throws(()=>mark(a,q,0,.004))
 mark(a,{...q,t:2},0,.004);assert(a.units===0&&a.dd>0)
 mark(a,{...q,t:3},-.25,.004);mark(a,{...q,t:D+3},0,.004);assert(a.carry>0&&a.units===0)
 const r=Array.from({length:482},(_,i)=>[i,100+i,1,2])
 const z=goldModel(r);assert.equal(z.xrm,1);assert.equal(z.hybrid,1/3)
 r.at(-1)[1]=1;assert.deepEqual(z,goldModel(r))
 assert.throws(()=>goldModel(r.slice(1)))
 assert.equal(btcModel(r.slice(0,-1).map(x=>x[1]),true,false)[0],1)
 assert.equal(btcModel(r.slice(0,-1).reverse().map(x=>x[1]),false,true)[0],-1)
}
async function run(){
 fs.mkdirSync(file,{recursive:true})
 const code=hash(fs.readFileSync(new URL(import.meta.url))),path=file+'state.json'
 const s=fs.existsSync(path)?read(path):{code,started:iso(now()),books:names.map(name=>({name,...fresh()}))}
 assert.equal(s.code,code,'policy changed. Start a separate version')
 const log={at:iso(now()),code}
 for(const fn of [bitcoin,gold]){
  const copy=structuredClone(s)
  try{
   log[fn.name]=await fn(copy)
   Object.assign(s,copy)
  }catch(e){log[fn.name]={error:String(e).slice(0,200)}}
 }
 log.balances=s.books.map(a=>a.equity)
 s.latest=log
 fs.appendFileSync(file+'observations.ndjson',JSON.stringify(log)+'\n')
 fs.writeFileSync(path,JSON.stringify(s)+'\n')
 const report=['# Forward paper research','', 'Started '+s.started+' • latest attempt '+log.at,'',
 'BTC '+(log.bitcoin.error||log.bitcoin.issues.join(', ')||'observed')+' · Gold '+(log.gold.error||log.gold.status),'',
 'Each book starts with $10,000 simulated. R1 means experimental reconstruction. DK1 uses the recovered equal-weight formula on Dukascopy. Mirrors follow existing paper targets. Historical performance does not transfer.','',
 '|Book|Last quote UTC|Equity|Return|Sampled DD|Fills|Units|Fees + carry|','|---|---|---:|---:|---:|---:|---:|---:|']
 for(const a of s.books)report.push('|'+[a.name,a.last?iso(a.last):'Waiting',a.equity.toFixed(2),(a.equity/100-100).toFixed(3)+'%',(100*a.dd).toFixed(3)+'%',a.fills,a.units.toFixed(6),(a.fees+a.carry).toFixed(2)].join('|')+'|')
 report.push('','[Method](../README.md) · [Snapshot](state.json) · [Observations](observations.ndjson)')
 fs.writeFileSync(file+'README.md',report.join('\n')+'\n')
 console.log(log)
}
if(process.argv.includes('--test'))tests()
else await run()
