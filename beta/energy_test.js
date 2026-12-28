// Energy test for the ALTO beta page. Serve this folder (python -m http.server), open the beta page, then in the console:
//   const AF=Object.getPrototypeOf(async function(){}).constructor; await new AF(await (await fetch('energy_test.js')).text())()
// Run in the page. Works out each dive's expected energy
// on its own (not with the page's energy functions) and compares, then checks lifetimes,
// the report's Table 7 and some directions (deeper costs more, etc.).
const src=await fetch(location.href).then(r=>r.text());
const EX=src.split('const EXAMPLE=`')[1].split('`;')[0];
const set=(id,v)=>{const e=document.getElementById(id); e.value=v; e.dispatchEvent(new Event('change',{bubbles:true}));};
const base=EX.replace(/^APS 100 /m,'APS 80  ').replace(/^PTO 2 777600/m,'PTO 2 780000').replace(/^SBM 1 /m,'SBM 0 ')+'APN 20\nAPF 100\nSSP 60\nSAM 1\nSAO 1080\n';
const ed=(t,ch)=>{for(const [k,v] of ch){const re=new RegExp('^'+k.replace(' ','\\s+')+'\\s.*$','m'); t=v===null?t.replace(re,''):(re.test(t)?t.replace(re,k+' '+v):t+k+' '+v+'\n');} return t;};
const YR=365.25*86400, NOM=6.7e6;

// ---- independent expected energy for one dive
function expect(r,c,E){
  const g=(k,d)=>r.m.get(k,null,d), sbe=E.sensor==='seabird', up=r.up;
  const P=p=>E.p0+E.p1*Math.max(p,0)/1000, sd=c.surfDur||{}, dur=c.end-c.start;
  const x={ctrl:E.ctrlW*dur, self:0.01*NOM*dur/YR, comm:0.95*(sd.tx||0)+0.096*((sd.gps||0)+(sd.gps2||0)), air:E.airW*(sd.air||0)};
  if(c.diag){x.oil=g('DDF',300)*P(g('DDP',100))+(sd.SSP||0)*P(0); x.ctd=0;}
  else{
    const p=c.prof, APS=g('APS',10), APN=g('APN',10), APF=g('APF',100), APM=g('APM',2400), ARR=g('ARR',10), ASD=g('ASD',2);
    const aps=Math.min(APS,APM);
    const need=E.top*p/1000*ARR/10, pulses=APN>0?Math.ceil(need/APN-1e-9):0;
    const checks=Math.floor((p-Math.min(ASD,p))/(ARR/100)/(APN+APF));
    const byApm=APN>0?Math.floor((APM-aps)/APN):0;
    const nTop=Math.min(pulses,checks,byApm);
    x.oil=aps*P(p)+nTop*APN*P(p/2)+(sd.SSP||0)*P(0)+(c.dft||0)*P(c.dftP||0)
         +((c.descSeeks||0)*E.seekD+((c.parkSeeks||0)>0?E.parkDay*c.parkS/86400:0))*P(c.park);
    x.nTop=nTop;
    // CTD profile: walk up 1 dbar at a time
    let prof=0;
    if(g('CPS',1)){
      const top=sbe?g('CTF',2):0;
      if(sbe) prof=(p-top)/up*0.264;
      else{
        const tab=r.m.table(), cst=g('CST',1);
        for(let d=top; d<p; d+=1){
          const step=Math.min(1,p-d), mid=d+step/2;
          let per=g('CSP',1000);
          if(cst!==2&&tab.length){ // deepest row whose bound is >= mid, choosing the shallowest such
            let best=null; for(const row of tab) if(row.bound>=mid&&(!best||row.bound<best.bound)) best=row;
            per=(best||tab[0]).per; }
          prof+=step/up/(per/1000)*0.024;
        }
      }
    }
    const s=simState().sampling(r.m,c,r.down,r.up);
    const spots=s.desc.n+(g('PSA',0)?c.parkN:0)+s.surf.n;
    x.ctd=prof+spots*(sbe?0.66:0.024);
  }
  x.total=x.oil+x.air+x.ctd+x.comm+x.ctrl+x.self;
  return x;
}
function expectLife(r,E,list,U,f){
  const selfW=0.01*NOM/YR, t0=r.ev[0].t;
  let used=(r.cycles[0].start-t0)*(E.ctrlW*f+selfW), n=0;
  for(let i=0;i<r.cycles.length;i++){const c=r.cycles[i], e=list[i], x=e.total+e.ctrl*(f-1);
    if(used+x>U) return n+(c.diag?0:(U-used)/x); used+=x; if(!c.diag) n++;}
  const dv=list.filter((e,i)=>!r.cycles[i].diag).slice(-20);
  return n+(U-used)/(dv.reduce((a,e)=>a+e.total+e.ctrl*(f-1),0)/dv.length);
}

const cases=[
 // [name, edits, sensor, page options]
 ['A01 standard Argo dive, SBE',[],'seabird'],
 ['A02 standard Argo dive, RBR',[],'rbr'],
 ['A03 standard dive, faulty board',[],'seabird',{efault:'1'}],
 ['B01 profile 500 dbar',[['PFD 2','500'],['DTD 2','400']]],
 ['B02 profile 1000 dbar',[['PFD 2','1000'],['DTD 2','800']]],
 ['B03 profile 1500 dbar',[['PFD 2','1500']]],
 ['B04 no fall to profile (PFM 0), 1000 dbar',[['PFM 2','0']]],
 ['B05 shallow 180 dbar, 1-hour park',[['PFD 2','180'],['DTD 2','150'],['PTO 2','3600']]],
 ['C01 PTO 1 day',[['PTO 2','86400']]],
 ['C02 PTO 5 days',[['PTO 2','432000']]],
 ['C03 PTO 20 days',[['PTO 2','1728000']]],
 ['D01 APS 10 (shallow setting)',[['APS','10']]],
 ['D02 APS 150',[['APS','150']]],
 ['D03 APN 5',[['APN','5']]],
 ['D04 APN 60',[['APN','60']]],
 ['D05 APF 1000 (top-ups cannot keep up)',[['APF','1000']]],
 ['D06 APM 200 (pump capped)',[['APM','200']]],
 ['D07 ARR 5',[['ARR','5']]],
 ['D08 ARR 20',[['ARR','20']]],
 ['D09 SSP 0',[['SSP','0']]],
 ['D10 SSP 600',[['SSP','600']]],
 ['E01 DFT 0',[['DFT 2','0']]],
 ['E02 DFT 300',[['DFT 2','300']]],
 ['E03 no descent seeks (DCM 0)',[['DCM','0']]],
 ['E04 DCA 10',[['DCA','10']]],
 ['E05 no park seeks (PSM 0)',[['PSM','0']]],
 ['E06 PST 600 (park seek every 10 min)',[['PST','600'],['PSW','300']]],
 ['F01 no air (SAM 0)',[['SAM','0']]],
 ['F02 air capped by SAO 120',[['SAO','120']],'seabird',{air:'5'}],
 ['F03 air 15 min',[],'seabird',{air:'15'}],
 ['G01 Iridium 2 min',[],'seabird',{tx:'2'}],
 ['G02 Iridium 30 min',[],'seabird',{tx:'30'}],
 ['G03 GPS 5 min',[],'seabird',{gps:'5'}],
 ['H01 CTD off (CPS 0)',[['CPS','0']]],
 ['H02 CTF 50',[['CTF','50']]],
 ['H03 park samples off (PSA 0)',[['PSA','0']]],
 ['H04 park sample every 10 min',[['PSI','600000']]],
 ['H05 RBR, CST 2 raw every 500 ms',[['CST','2'],['CSP','500']],'rbr'],
 ['H06 RBR, CPP 1 = 250 ms',[['CPP 1','250']],'rbr'],
 ['H07 RBR, profile 1500 dbar',[['PFD 2','1500']],'rbr'],
 ['I01 pump 6 W at surface',[],'seabird',{ep0:'6'}],
 ['I02 no pressure term (0 W/1000 dbar)',[],'seabird',{ep1:'0'}],
 ['I03 usable 80%',[],'seabird',{eusepct:'80'}],
 ['R01 report check, SBE, 88% usable',[],'seabird',{eusepct:'88'}],
 ['R02 report check, RBR, 88% usable',[],'rbr',{eusepct:'88'}],
 ['R03 report check, faulty board, 88% usable',[],'seabird',{efault:'1',eusepct:'88'}],
 ['I04 controller 30 mW',[],'seabird',{ectrl:'30'}],
 ['I05 seeks 30 s / 120 s a day',[],'seabird',{eseekd:'30',eparkday:'120'}],
 ['I06 top-ups 400 s/1000 dbar',[],'seabird',{etopup:'400'}],
];
const DEF={tx:'13',air:'5',gps:'0',efault:'0',ep0:'4',ep1:'2.5',eusepct:'68',ectrl:'20',eseekd:'10',eparkday:'24',etopup:'230',eair:'2'};
set('days',400);
const out=[], R={};
for(const [name,ch,sensor='seabird',opt={}] of cases){
  for(const [k,v] of Object.entries({...DEF,...opt})) set(k,v);
  set('sensor',sensor);
  loadMissionText(ed(base,ch),'t.txt');
  const r=simState().run, en=r.energy;
  const E={sensor,ctrlW:(+document.getElementById('ectrl').value)/1000+(document.getElementById('efault').value==='1'?0.015:0),
    p0:+document.getElementById('ep0').value,p1:+document.getElementById('ep1').value,top:+document.getElementById('etopup').value,
    airW:+document.getElementById('eair').value,seekD:+document.getElementById('eseekd').value,parkDay:+document.getElementById('eparkday').value,
    U:NOM*(+document.getElementById('eusepct').value)/100};
  const exp=r.cycles.map(c=>expect(r,c,E));
  let worst={rel:0};
  r.cycles.forEach((c,i)=>{const g=en.list[i], x=exp[i];
    for(const k of ['oil','air','ctd','comm','ctrl','self','total']){const d=Math.abs(g[k]-x[k]), rel=d/Math.max(Math.abs(x[k]),1);
      if(d>0.5&&rel>worst.rel) worst={rel,k,dive:c.diag?'diag':c.n,got:g[k],exp:x[k]};}
    const sum=g.oil+g.air+g.ctd+g.comm+g.ctrl+g.self; if(Math.abs(sum-g.total)>0.01) worst={rel:1,k:'parts do not add up',dive:c.n};
  });
  const lifeC=expectLife(r,E,exp,E.U,1), lifeLo=expectLife(r,E,exp,Math.min(E.U,NOM*0.5),1.3), lifeHi=expectLife(r,E,exp,Math.max(E.U,NOM*0.95),0.7);
  const lifeErr=Math.max(Math.abs(en.central.dives-lifeC)/lifeC,Math.abs(en.lo.dives-lifeLo)/lifeLo,Math.abs(en.hi.dives-lifeHi)/lifeHi);
  const last=en.series.at(-1)[1], expLast=100*(1-en.used/E.U);
  const ph=en.byPhase[2]||{};
  const row={name,ok:worst.rel<0.001&&lifeErr<0.001&&Math.abs(last-expLast)<1e-6,
    worst:worst.k?`${worst.k} dive ${worst.dive}: ${(+worst.got).toFixed(1)} vs ${(+worst.exp).toFixed(1)} J`:'',
    lifeErr:+(lifeErr*100).toFixed(3),
    kJ:{oil:+(ph.oil/1e3).toFixed(2),air:+(ph.air/1e3).toFixed(2),ctd:+(ph.ctd/1e3).toFixed(2),comm:+(ph.comm/1e3).toFixed(2),ctrl:+(ph.ctrl/1e3).toFixed(2),self:+(ph.self/1e3).toFixed(2),total:+(ph.total/1e3).toFixed(2)},
    dives:+en.central.dives.toFixed(1),years:+(en.central.days/365.25).toFixed(2),lo:Math.round(en.lo.dives),hi:Math.round(en.hi.dives),
    nTop:ph.nTop, short:en.short?en.short.pt.short:'', warn:document.getElementById('ewarns').innerText.trim().slice(0,160)};
  R[name.slice(0,3)]=row; out.push(row);
}
// ---- directions: [case that should be higher, case it is compared with, quantity]
const T=k=>R[k].kJ.total, O=k=>R[k].kJ.oil, D=k=>R[k].dives;
const dir=[
 ['profile 500 < 1000 < 1500 < 2000 dbar: oil rises',O('B01')<O('B02')&&O('B02')<O('B03')&&O('B03')<O('A01')],
 ['RBR uses less than SBE, lasts longer',T('A02')<T('A01')&&D('A02')>D('A01')],
 ['faulty board lasts shorter',D('A03')<D('A01')],
 ['longer PTO: more energy per dive but fewer... dives/yr; 1-day PTO gives more dives',T('C01')<T('C02')&&T('C02')<T('A01')&&T('A01')<T('C03')&&D('C01')>D('A01')],
 ['longer PTO lasts more years',R.C03.years>R.A01.years&&R.A01.years>R.C01.years],
 ['APS 150 > APS 80 > APS 10 oil',O('D02')>O('A01')&&O('A01')>O('D01')],
 ['APF 1000 and APM 200 cut oil and warn',O('D05')<O('A01')&&O('D06')<O('A01')&&R.D05.short&&R.D06.short],
 ['ARR 20 > ARR 10 > ARR 5 oil',O('D08')>O('A01')&&O('A01')>O('D07')],
 ['SSP 600 > 60 > 0 oil',O('D10')>O('A01')&&O('A01')>O('D09')],
 ['DFT 300 > 85 > 0 oil',O('E02')>O('A01')&&O('A01')>O('E01')],
 ['seeks: DCA 10 > base > DCM 0; PSM 0 < base; PST 600 same as base (park pumping follows park time)',O('E04')>O('A01')&&O('A01')>O('E03')&&O('A01')>O('E05')&&Math.abs(O('E06')-O('A01'))<0.02],
 ['SAM 0 gives no air; SAO 120 caps it; 15 min triples it',R.F01.kJ.air===0&&R.F02.kJ.air<R.A01.kJ.air&&Math.abs(R.F03.kJ.air-3*R.A01.kJ.air)<0.02],
 ['Iridium 30 > 13 > 2 min comm',R.G02.kJ.comm>R.A01.kJ.comm&&R.A01.kJ.comm>R.G01.kJ.comm],
 ['CPS 0 leaves only spot samples',R.H01.kJ.ctd<R.A01.kJ.ctd*0.2],
 ['RBR 250 ms sampling > 1000 ms',R.H06.kJ.ctd>R.A02.kJ.ctd],
 ['usable 80%: dives scale about 80/68',Math.abs(D('I03')/D('A01')-80/68)<0.02],
 ['68% usable lasts about 68/88 of 88%',Math.abs(D('A01')/D('R01')-68/88)<0.02],
 ['controller 30 mW lasts shorter',D('I04')<D('A01')],
];
// ---- the report's Table 7
const t7=[['SBE',R.R01,185,5.0,135,220],['RBR',R.R02,220,6.0,155,275],['faulty SBE',R.R03,132,3.6,null,null]].map(([n,r,d,y,lo,hi])=>({n,dives:r.dives,exp:d,err:+((r.dives/d-1)*100).toFixed(1),years:r.years,expYears:y,range:`${r.lo}-${r.hi}`,expRange:lo?`${lo}-${hi}`:''}));
window.__energyTest={out,dir:dir.map(([n,ok])=>({n,ok:!!ok})),t7};
return JSON.stringify({fails:out.filter(o=>!o.ok).map(o=>[o.name,o.worst,o.lifeErr]),dirFails:dir.filter(d=>!d[1]).map(d=>d[0]),t7,n:out.length});
