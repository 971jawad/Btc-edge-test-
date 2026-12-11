// node research/daily_short.cjs [state.json]
const fs=require('node:fs');
function analyze(bars){
 const b=bars.map(r=>({t:r[0],o:r[1],h:r[2],l:r[3],c:r[4]}));
 const day=t=>new Date(t*1000).toISOString().slice(0,10);
 if(b.some((x,i)=>!Number.isFinite(x.c)||x.c<=0||x.o<=0||x.l<=0||x.h<Math.max(x.o,x.c)||x.l>Math.min(x.o,x.c)||(i&&x.t-b[i-1].t!==86400)))throw Error("invalid candles");
 const models=["always-short","prior-down","prior-down-below-SMA20"],rows=[];
 for(let i=20;i<b.length;i++){
  const x=b[i], prev=b[i-1],neg=prev.c<b[i-2].c,ma=b.slice(i-20,i).reduce((s,v)=>s+v.c,0)/20;
  const stop=x.h>=x.o*1.02,take=x.l<=x.o*.985;
  // If both levels touched, charge the adverse exit; no favorable path assumed.
  const exit=stop?x.o*1.02:take?x.o*.985:x.c;
  const raw=1-exit/x.o;
  const net=raw-.008*(1+exit/x.o)-.0003;
  rows.push({date:day(x.t),both:stop&&take,down:x.c<x.o,models:{[models[0]]:{raw,net},[models[1]]:neg?{raw,net}:null,[models[2]]:neg&&prev.c<ma?{raw,net}:null}});
 }
 const summary=(r,m)=>{const arr=r.map(x=>x.models[m]).filter(Boolean),n=arr.length; const avg=k=>n?arr.reduce((s,x)=>s+x[k],0)/n:null;let eq=1,peak=1,dd=0;for(const x of r){eq*=1+(x.models[m]?.net||0);peak=Math.max(peak,eq);dd=Math.max(dd,1-eq/peak)}return {n,days:r.length,raw:avg("raw"),net:avg("net"),win:n?arr.filter(x=>x.net>0).length/n:null,comp: eq-1,dd,ambiguous:r.filter(x=>x.models[m]&&x.both).length}};
 const samples={all:rows.filter(r=>r.date>="2013-01-01"),since2020:rows.filter(r=>r.date>="2020-01-01"),last150:rows.slice(-150)};
 return {start:day(b[0].t),end:day(b.at(-1).t),results:Object.fromEntries(Object.entries(samples).map(([k,r])=>[k,Object.fromEntries(models.map(m=>[m,summary(r,m)]))]))};
}
console.log(JSON.stringify(analyze(JSON.parse(fs.readFileSync(process.argv[2]||'state.json','utf8')).bars),null,2));
