const fs=require('node:fs');
function structural(b){
const D=86400, day=t=>new Date(t*1000).toISOString().slice(0,10);
const peak=[],features=[];let pk=0,pkt=0;
for(let i=0;i<b.length;i++){
 const t=b[i][0],c=b[i][4];if(c>pk){pk=c;pkt=t}
 peak.push([pk,pkt]);
 if(i<180){features.push(null);continue;}
 const j=i-1,p=b[j][4],ma=(n)=>b.slice(j-n+1,j+1).reduce((s,x)=>s+x[4],0)/n;
 const ret=n=>p/b[j-n][4]-1;
 let vol=0,down=0,up=0;
 for(let k=j-29;k<=j;k++){let r=Math.log(b[k][4]/b[k-1][4]);vol+=r*r;down+=Math.min(0,r)**2;up+=Math.max(0,r)**2;}
 const f={t,year:new Date(t*1000).getUTCFullYear(),trend:p>ma(180),downtrend:p<ma(180)&&ret(60)<0,bear:new Date(t*1000).getUTCFullYear()%4===2,asym:down>1.5*up,upasym:up>1.5*down,drawdown:p/peak[j][0]-1,ret7:ret(7),ret30:ret(30),ret60:ret(60),vol:Math.sqrt(vol/30),close:p,ma90:ma(90)};
 features.push(f);
}
const names=[],specs=[];
for(const long of ['calendar','trend','calendar-trend','trend-asym'])for(const short of ['none','calendar','trend','calendar-trend','trend-asym']){const name=long+'__'+short;names.push(name);specs.push({name,long,short})}
const windows={dev:['2013-01-01','2019-12-25'],validation:['2020-01-08','2022-12-25'],recent:['2023-01-08','2026-12-01'],bear2022:['2022-01-01','2022-12-25'],bear2026:['2026-01-01','2026-12-01']};
function stats(y,x){const n=y.length,m=y.reduce((a,v)=>a+v,0)/n,xm=x.reduce((a,v)=>a+v,0)/n,v=x.reduce((a,z)=>a+(z-xm)**2,0),beta=v?x.reduce((a,z,i)=>a+(z-xm)*(y[i]-m),0)/v:0;const alpha=m-beta*xm,z=y.map((r,i)=>r-beta*x[i]-alpha);function hac(L){let g=z.reduce((a,v)=>a+v*v,0)/n;for(let k=1;k<=L;k++){let s=0;for(let i=k;i<n;i++)s+=z[i]*z[i-k];g+=2*(1-k/(L+1))*s/n}return g>1e-24?alpha/Math.sqrt(g/n):null}
let e=1,pk=1,dd=0;for(let r of y){e*=1+r;pk=Math.max(pk,e);dd=Math.max(dd,1-e/pk)}let sd=Math.sqrt(y.reduce((a,z)=>a+(z-m)**2,0)/n),ds=Math.sqrt(y.reduce((a,z)=>a+Math.min(z,0)**2,0)/n),cagr=e**(365/n)-1;
return {days:n,cagr,alpha:alpha*365,beta,dd,sharpe:sd?m/sd*Math.sqrt(365):null,sortino:ds?m/ds*Math.sqrt(365):null,calmar:dd?cagr/dd:null,hac7:hac(7),hac30:hac(30),ddaware:cagr*(1-dd),total:e-1};}
function run(s,period,fee){
let cash=1,q=0,last=0,entries=0,changes=0,fees=0,funding=0,ys=[],xs=[],bound=0,peak=1,weekly=[],current=null;
const a=b.findIndex(x=>day(x[0])>=period[0]),end=b.findIndex(x=>day(x[0])>=period[1]);
for(let i=a;i<end;i++){
let z=features[i];if(!z)throw Error("insufficient warmup");
let long=s.long==='calendar'?!z.bear:s.long==='trend'?z.trend:s.long==='calendar-trend'?!z.bear&&z.trend:z.trend&&z.upasym;
let sh=s.short==='none'?false:s.short==='calendar'?z.bear:s.short==='trend'?z.downtrend:s.short==='calendar-trend'?z.bear&&z.downtrend:z.downtrend&&z.asym;
let w=sh?-.25:long?.5:0;
if(i===end-1)w=0;
let o=b[i][1],e=cash+q*o;
if(w!==last){let next=w*e/o,fee0=Math.abs(next-q)*o*fee;cash-=(next-q)*o+fee0;fees+=fee0;q=next;changes++;if(w!==0)entries++;last=w}
let f=Math.max(-q,0)*o*.0003;cash-=f;funding+=f;
let high=cash+q*(q>=0?b[i][2]:b[i][3]),low=cash+q*(q>=0?b[i][3]:b[i][2]);peak=Math.max(peak,e,high);bound=Math.max(bound,1-low/peak);
let mark=cash+q*b[i+1][1];ys.push(mark/e-1);xs.push(b[i+1][1]/o-1);
let week=Math.floor((b[i][0]+3*D)/(7*D));if(current!==week){weekly.push(1);current=week}weekly[weekly.length-1]*=mark/e;
}
return {...stats(ys,xs),entries,changes,fees,funding,bound,positive_days:ys.filter(y=>y>0).length/ys.length,positive_weeks:weekly.filter(y=>y>1).length/weekly.length,y:ys,x:xs};
}
const results={},vectors={};
for(let s of specs){results[s.name]={};vectors[s.name]={};for(let fee of [.004,.008]){let cost=Math.round(fee*10000)+'bp';results[s.name][cost]={};for(let [p,w] of Object.entries(windows)){let {y,x,...m}=run(s,w,fee);results[s.name][cost][p]=m;if(fee===.008)vectors[s.name][p]={y,x}}}}
const shortlist=names.filter(n=>{let m=results[n]['80bp'].dev;return m.entries>=10&&m.cagr>0&&m.alpha>0}).sort((a,b)=>(results[b]['80bp'].dev.hac30??-999)-(results[a]['80bp'].dev.hac30??-999)).slice(0,5);
function bootstrap(y,x,L){let n=y.length,seed=14321;let z=[];for(let j=0;j<999;j++){let sx=0,sy=0,sxx=0,sxy=0,i=0;while(i<n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;let p=Math.floor(seed/4294967296*n);for(let k=0;k<L&&i<n;k++,i++){let a=x[(p+k)%n],b=y[(p+k)%n];sx+=a;sy+=b;sxx+=a*a;sxy+=a*b}}let d=sxx-sx*sx/n,bt=d?(sxy-sx*sy/n)/d:0;z.push((sy-bt*sx)/n*365)}z.sort((a,b)=>a-b);return [z[24],z[974]]}
let ci={};for(let n of shortlist){ci[n]={};for(let p of ['dev','validation','recent']){let {x,y}=vectors[n][p];ci[n][p]={b7:bootstrap(y,x,7),b30:bootstrap(y,x,30)}}}
return {windows,config_count:names.length,shortlist,ci,results};
}
console.log(JSON.stringify(structural(JSON.parse(fs.readFileSync(process.argv[2]||'state.json','utf8')).bars),null,2));
