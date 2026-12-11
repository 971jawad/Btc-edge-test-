// Reproduce historical analog study with node research/recovery_analog.cjs [state.json]
const fs=require('node:fs');
function analyze(bars){
 const D=86400, fee=.008, horizon=90;
 const b=bars.map(r=>({t:r[0],o:r[1],h:r[2],l:r[3],c:r[4]}));
 if(b.some((x,i)=>!Number.isFinite(x.c)||x.c<=0||x.o<=0||x.l<=0||x.h<Math.max(x.o,x.c)||x.l>Math.min(x.o,x.c)||(i>0&&x.t-b[i-1].t!==D)))throw Error("invalid or nonconsecutive source bars");
 const day=t=>new Date(t*1000).toISOString().slice(0,10);
 const dd=[];let peak=0;
 for(const x of b){peak=Math.max(peak,x.c);dd.push(x.c/peak-1)}
 const events=[];let prev=false,last=-10000,unmatured=0;
 for(let i=7;i<b.length;i++){
   let low=i-7;
   for(let j=i-6;j<i;j++)if(b[j].c<b[low].c)low=j;
   const qualify=dd[low]<=-.40&&b[i].c/b[low].c>=1.15;
   if(qualify&&!prev&&i-last>=horizon+1&&day(b[i].t)>="2013-01-01"){
     last=i;
     if(i+horizon>=b.length){unmatured++;prev=qualify;continue}
     const entry=b[i+1].o, results={};
     for(const n of [7,30,90]){
       const w=b.slice(i+1,i+n+1),end=w[w.length-1].c;
       results[n]={net:(end/entry)*(1-fee)/(1+fee)-1,mae:Math.min(...w.map(x=>x.l))/entry-1,mfe:Math.max(...w.map(x=>x.h))/entry-1};
     }
     events.push({signal:day(b[i].t),trough:day(b[low].t),drawdown:dd[low],rally:b[i].c/b[low].c-1,results});
   }
   prev=qualify;
 }
 const summarize=arr=>Object.fromEntries([7,30,90].map(h=>{const a=arr.map(e=>e.results[h].net).sort((x,y)=>x-y),n=a.length;return [h,{n,mean:n?a.reduce((s,x)=>s+x,0)/n:null,median:n?(a[Math.floor((n-1)/2)]+a[Math.floor(n/2)])/2:null,positive:n?a.filter(x=>x>0).length/n:null,up20:n?arr.filter(e=>e.results[h].mfe>=.2).length/n:null,down20:n?arr.filter(e=>e.results[h].mae<=-.2).length/n:null}]}));
 return {data_start:day(b[0].t),data_end:day(b.at(-1).t),bars:b.length,unmatured,events,all:summarize(events),pre2020:summarize(events.filter(e=>e.signal<"2020-01-01")),from2020:summarize(events.filter(e=>e.signal>="2020-01-01"))};
}
console.log(JSON.stringify(analyze(JSON.parse(fs.readFileSync(process.argv[2]||'state.json','utf8')).bars),null,2));
