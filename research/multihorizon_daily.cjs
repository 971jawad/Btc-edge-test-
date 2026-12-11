const fs=require('node:fs');
function test(b){
 const D=86400,models=["MH-daily","MH-weekly","MH-five-day","MH-adaptive","Cash","BuyHold"],fee=.008;
 const names=Object.fromEntries(models.map(n=>[n,[]]));
 let a=Object.fromEntries(models.map(n=>[n,{cash:1,q:0,w:null}]));
 for(let i=92;i<b.length-1;i++){
  if(b[i][0]-b[i-1][0]!==D)throw Error("noncontinuous bars");
  let j=i-2,c=b[j][4],sma=b.slice(j-89,j+1).reduce((s,x)=>s+x[4],0)/90;
  let r7=c/b[j-7][4]-1,r30=c/b[j-30][4]-1,trend=c>sma;
  let w=trend&&r7>0&&r30>0?.5:!trend&&r7<0&&r30<0?-.25:0;
  let logs=[];for(let k=j-29;k<=j;k++)logs.push(Math.log(b[k][4]/b[k-1][4]));
  let mean=logs.reduce((s,x)=>s+x,0)/30,vol=Math.sqrt(logs.reduce((s,x)=>s+(x-mean)**2,0)/30);
  let o=b[i][1],next=b[i+1][1],date=new Date(b[i][0]*1000).toISOString().slice(0,10);
  let wd=new Date(b[i][0]*1000).getUTCDay(),v=vol>.035?w*.5:w;
  for(const n of models){
   let z=a[n],t=n==="Cash"?0:n==="BuyHold"?1:n==="MH-adaptive"?v:w;
   if(n==="MH-weekly"&&wd!==1&&z.w!==null)t=z.w;
   if(n==="MH-five-day"&&Math.floor(b[i][0]/D)%5!==0&&z.w!==null)t=z.w;
   const e=z.cash+z.q*o;let cost=0;
   if(z.w!==t){let q=t*e/o;if(t>=0&&q>z.q)q=Math.min(q,z.q+Math.max(0,z.cash)/(o*(1+fee)));cost=Math.abs(q-z.q)*o*fee;z.cash-=(q-z.q)*o+cost;z.q=q;z.w=t;}
   z.cash-=Math.max(0,-z.q)*o*.0003;
   names[n].push({date,y:(z.cash+z.q*next)/e-1,x:next/o-1,trade:cost>0,regime:trend?"above90":"below90"});
  }
 }
 function metrics(r){
  const n=r.length;if(!n)return null;
  const m=r.reduce((s,z)=>s+z.y,0)/n,xm=r.reduce((s,z)=>s+z.x,0)/n;
  const v=r.reduce((s,z)=>s+(z.x-xm)**2,0),beta=v?r.reduce((s,z)=>s+(z.x-xm)*(z.y-m),0)/v:0,alpha=m-beta*xm;
  let z=r.map(z=>z.y-beta*z.x-alpha),eq=1,peak=1,dd=0;
  for(const y of r){eq*=1+y.y;peak=Math.max(peak,eq);dd=Math.max(dd,1-eq/peak)}
  let sd=Math.sqrt(r.reduce((s,z)=>s+(z.y-m)**2,0)/n),down=Math.sqrt(r.reduce((s,z)=>s+Math.min(0,z.y)**2,0)/n);
  function hac(l){let g=z.reduce((s,x)=>s+x*x,0)/n;for(let k=1;k<=Math.min(l,n-1);k++){let q=0;for(let i=k;i<n;i++)q+=z[i]*z[i-k];g+=2*(1-k/(l+1))*q/n}return g>0?alpha/Math.sqrt(g/n):null}
  let cagr=eq**(365/n)-1;
  let seed=238137;function rng(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296}
  function boot(L){let vals=[];for(let k=0;k<499;k++){let sx=0,sy=0,sxx=0,sxy=0,nn=0;while(nn<n){let start=Math.floor(rng()*n);for(let j=0;j<L&&nn<n;j++,nn++){let p=r[(start+j)%n];sx+=p.x;sy+=p.y;sxx+=p.x*p.x;sxy+=p.x*p.y}}let d=sxx-sx*sx/n;let bt=d?(sxy-sx*sy/n)/d:0;vals.push((sy-bt*sx)/n*365)}vals.sort((a,b)=>a-b);return [vals[12],vals[486]]}
  return {n,cagr,dd,sharpe:sd?m/sd*Math.sqrt(365):null,sortino:down?m/down*Math.sqrt(365):null,calmar:dd?cagr/dd:null,beta,alpha:alpha*365,hac7:hac(7),hac30:hac(30),ddaware:cagr*(1-dd),trades:r.filter(z=>z.trade).length,positive:r.filter(z=>z.y>0).length/n,bootstrap7:boot(7),bootstrap30:boot(30)}
 }
 const out={};for(const n of models){out[n]={};for(const [label,from,to] of [["dev","2020-01-01","2022-12-25"],["validation","2023-01-08","2024-12-25"],["retrospective","2025-01-08","2099-01-01"]])out[n][label]=metrics(names[n].filter(z=>z.date>=from&&z.date<to));}
 return out;
}
console.log(JSON.stringify(test(JSON.parse(fs.readFileSync(process.argv[2]||'state.json','utf8')).bars),null,2));
