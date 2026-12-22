// Porte ES module do sim.js do protótipo (lógica inalterada). Roda no navegador, sobre o payload de planner_data.
// Diferenças deliberadas em relação ao protótipo (a lógica de simulação é a mesma):
//  - R.socMax ("SOC meta") e R.socMin chegam como FRAÇÃO (0.95); internamente a simulação trabalha em % (como o protótipo).
//  - D.cost === null => rsC, rsB e dec = null e fixed = null (sem exceção).
//  - SOC mínimo >= SOC meta => retorna {invalid:true, motivo} sem simular (a UI mostra o aviso).
//  - Saídas extras (aditivas): socEnd (SOC final, %), disByHour (descarga total por hora do dia, kWh)
//    autonomia(grupo, faixa, SOC %) -> horas, a mesma conta de `auto`, usada no SOC real;
//    e socHora[grupo][0..24] = SOC médio (%) na virada de cada hora (curva estimada do Acompanhamento);
//    e gridHora[grupo][0..23] = grid médio (kWh) de cada hora do dia.
export const BANDS=[['a','00:00 – 09:00',0],['b','09:00 – 12:00',9],['c','12:00 – 16:30',12],['d','16:30 – 17:30',16.5],['e','17:30 – 20:30',17.5],['f','20:30 – 21:30',20.5],['g','21:30 – 00:00',21.5]];
const W=[{0:1,1:1,2:1,3:1,4:1,5:1,6:1,7:1,8:1},{9:1,10:1,11:1},{12:1,13:1,14:1,15:1,16:.5},{16:.5,17:.5},{17:.5,18:1,19:1,20:.5},{20:.5,21:.5},{21:.5,22:1,23:1}];
export const GROUPS=[['alto','Alto','dez, jan, fev, jun',[12,1,2,6]],['medio','Médio','mar, jul',[3,7]],['baixo','Baixo','abr, mai, ago, set, out, nov',[4,5,8,9,10,11]]];
const GI={};GROUPS.forEach((g,i)=>g[3].forEach(m=>GI[m]=i));
const POSTO=['fp','fp','fp','int','pt','int','fp'];

export function simulate(D,R0){
  if(!(R0.socMin<R0.socMax))return {invalid:true,motivo:'O SOC mínimo precisa ficar abaixo do SOC meta.'};
  const R={...R0,socMax:R0.socMax*100,socMin:R0.socMin*100};
  const n=D.n, ei=R.etaInv, ec=Math.sqrt(R.etaBat), ed=ec;
  const pctIn=ec*100/R.cap, acPct=R.cap/100*ed*ei;
  const d0=new Date(D.d0+'T12:00:00Z');
  const month=i=>new Date(d0.getTime()+i*864e5).getUTCMonth()+1;
  const casa=new Float64Array(n*24);
  const Lm={},Sm={},Pm={},cnt={};
  for(let i=0;i<n;i++){const m=month(i);if(!Lm[m]){Lm[m]=new Array(24).fill(0);Sm[m]=new Array(24).fill(0);cnt[m]=0}cnt[m]++;
    for(let h=0;h<24;h++){const v=D.h[i*24+h];const L=Math.max(0,v[0]-v[1]+ei*(v[2]+v[4]-v[3]));casa[i*24+h]=L;Lm[m][h]+=L;Sm[m][h]+=v[2];}}
  const shape={},sr={};
  for(const m in Lm){const tot=Sm[m].reduce((a,b)=>a+b,0);for(let h=0;h<24;h++){Lm[m][h]/=cnt[m];Sm[m][h]/=cnt[m];}
    // mes sem nenhuma geracao no historico (tot=0): sem forma solar para distribuir a previsao
    // (shape = 0, previsao nao gera nada) e sem nascer do sol (sr = 0). Com tot>0 nada muda.
    shape[m]=tot>0?Sm[m].map(x=>x*cnt[m]/tot):new Array(24).fill(0);sr[m]=tot>0?Sm[m].findIndex(x=>x>=0.2):0;}
  const hasCost=!!D.cost;
  const gp=[0,1,2].map(()=>({p:new Array(24).fill(0),n:0}));
  for(let i=0;i<n;i++){const g=gp[GI[month(i)]];g.n++;for(let h=0;h<24;h++)g.p[h]+=D.h[i*24+h][5];}
  gp.forEach(g=>{for(let h=0;h<24;h++)g.p[h]/=g.n});
  // acumuladores: [grupo][faixa][grid,casa,solar,injetado,socW,w]
  const T=[0,1,2].map(()=>BANDS.map(()=>[0,0,0,0,0,0]));
  const socHora=[0,1,2].map(()=>new Array(25).fill(0));
  const gridHora=[0,1,2].map(()=>new Array(24).fill(0));
  const days=[0,0,0], rsC=hasCost?[0,0,0]:null, rsB=hasCost?[0,0,0]:null, dec=hasCost?{c:0,b:0,n:0}:null, disByHour=new Array(24).fill(0);
  const sunList=[];let soc=R.socMax, chg=0, dis=0, minSoc=100, fullBy=[0,0,0], sumSunSoc=[0,0,0];
  const Sd=[],Fhd=[];
  for(let i=0;i<n;i++){const m=month(i),[p10,p50]=D.fc[i],Fd=R.wP10*p10+(1-R.wP10)*p50,Fh=shape[m].map(x=>x*Fd);
    let R0=0;for(let k=0;k<24;k++)R0+=Fh[k];R0=Math.min(R0,R.pmax*24)/R.folga;
    Fhd.push(Fh);Sd.push(Math.max(R.socMin,R.socMax-R0*pctIn));}
  const eve=h=>R.dStart>=12&&h>=R.dStart, morn=(h,s0)=>h<s0&&(R.dStart>=12||h>=R.dStart);
  for(let i=0;i<n;i++){
    const m=month(i), gi=GI[m], s0=sr[m], cf=hasCost?D.cost[i]:null, util=D.util[i], Fh=Fhd[i];
    const j=Math.min(i+1,n-1), mN=month(j), sN=sr[mN];
    let nightTail=0;for(let k=0;k<sN;k++)nightTail+=Lm[mN][k];
    const floorAt=t=>{ // piso no instante t (horas desde 0h do dia i; t>=24 é a madrugada seguinte)
      if(t<=s0){let x=Sd[i];for(let k=t;k<s0;k++)x+=Lm[m][k]/acPct;return Math.min(R.socMax,x)}
      if(t<24&&!eve(t))return R.socMax;
      let x=Sd[j]+nightTail/acPct;for(let k=t;k<24;k++)x+=Lm[m][k]/acPct;return Math.min(R.socMax,x)};
    let fS=0,aS=0,full=false;days[gi]++;
    for(let h=0;h<24;h++){
      const v=D.h[i*24+h]; let [g,x,s,c,b]=v; const L=casa[i*24+h]; const st=soc;
      let bN=0,cN=0;
      {const fl=(morn(h,s0)||eve(h))?floorAt(h+1):R.socMax;const allow=Math.max(0,(soc-fl)*acPct);const need=Math.max(0,L-ei*s);const dAC=Math.max(0,Math.min(need,allow,R.pmax*ei));bN=dAC/ei;soc-=dAC/acPct;}
      if(s>0&&soc<R.socMax-1e-9){
        const E=(R.socMax-soc)/pctIn;
        const [q10,q50]=D.fc[i],wd=R.wDay??R.wP10,Fx=wd*q10+(1-wd)*q50;
        let pf=0;for(let k=0;k<h;k++)pf+=shape[m][k]*Fx;
        const corr=R.corr&&pf>=0.5?Math.min(1,aS/pf):1;
        let Rf=0;for(let k=h+1;k<24;k++)Rf+=Math.max(0,shape[m][k]*Fx*corr-Lm[m][k]/ei);Rf/=(R.fDay??R.folga);
        const exc=Math.max(0,s-L/ei), req=Math.max(0,E-Rf);
        cN=Math.max(0,Math.min(E,Math.max(exc,req),s,R.pmax));soc+=cN*pctIn;
      }
      if(s>0&&soc>=R.socMax-1e-9&&soc<100){const ex2=Math.max(0,s-cN-L/ei);const top=Math.max(0,Math.min(ex2,(100-soc)/pctIn,R.pmax-cN));cN+=top;soc+=top*pctIn;}
      if(R.real){bN=b;cN=c;}
      if(!full&&soc>=R.socMax-1e-6&&h>=s0){full=true;fullBy[gi]++;}
      if(h===s0){sumSunSoc[gi]+=st;sunList.push([m,st,Sd[i]]);}
      fS+=Fh[h];aS+=s;
      // AC entregue pelo lado DC: real = ei*(s+b-c); simulado = ei*(s+bN-cN)
      const delta=ei*(bN-cN)-ei*(b-c);
      if(delta>0){const dg=Math.min(g,delta);g-=dg;x+=delta-dg}else{const dx=Math.min(x,-delta);x-=dx;g+=-delta-dx}
      chg+=cN;dis+=bN;disByHour[h]+=bN;minSoc=Math.min(minSoc,soc);
      const sa=(st+soc)/2;
      socHora[gi][h]+=st; if(h===23)socHora[gi][24]+=soc;
      gridHora[gi][h]+=g;
      for(let bi=0;bi<7;bi++){const w=W[bi][h];if(!w)continue;const t=T[gi][bi];t[0]+=w*g;t[1]+=w*L;t[2]+=w*s;t[3]+=w*x;t[4]+=w*sa;t[5]+=w;
        if(hasCost){const pc=cf[2]*(R.tar[util?POSTO[bi]:'fp']);
        const eC=w*(g*cf[0]*(cf[2]+cf[4])-x*cf[1]*(cf[3]+cf[5]));
        const eB=w*(g*cf[0]*(pc+cf[4])-x*cf[1]*(cf[2]*R.tar.cred+cf[5]));
        rsC[gi]+=eC;rsB[gi]+=eB;if(m===12){dec.c+=eC;dec.b+=eB}}}
    }
    if(hasCost&&m===12)dec.n++;
  }
  // autonomia: só bateria, consumo dos circuitos de backup a partir do início de cada faixa
  // autonomiaEm: a mesma conta a partir de qualquer hora (decimal); autonomia = a partir do início da faixa
  const autonomiaEm=(gi,t0,so)=>{let e=Math.max(0,(so-R.socMin)*acPct),tm=t0,hrs=0;
    while(e>0&&hrs<48){const h=Math.floor(tm)%24,step=Math.min(1-(tm%1),1);const use=gp[gi].p[h]*step;if(use>=e){hrs+=step*e/use;e=0}else{e-=use;hrs+=step;tm+=step}}
    return hrs};
  const autonomia=(gi,bi,so)=>autonomiaEm(gi,BANDS[bi][2],so);
  const auto=T.map((rows,gi)=>rows.map((t,bi)=>{const so=t[4]/t[5];return {soc:so,h:autonomia(gi,bi,so)}}));
  socHora.forEach((c,gi)=>{for(let h=0;h<=24;h++)c[h]/=days[gi]||1});
  gridHora.forEach((c,gi)=>{for(let h=0;h<24;h++)c[h]/=days[gi]||1});
  return {sunList,socHora,gridHora,T,days,rsC,rsB,dec,auto,autonomia,autonomiaEm,chg,dis,minSoc,fullBy,sunSoc:sumSunSoc.map((x,i)=>x/days[i]),sr,fixed:hasCost?(D.fixed??null):null,socEnd:soc,disByHour};
}
