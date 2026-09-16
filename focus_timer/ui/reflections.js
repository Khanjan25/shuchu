// Read-only projections: no chart changes the underlying observations.
moveTip = function(e) {
  const tip=$('#tooltip');tip.style.transform='none';
  const box=tip.getBoundingClientRect();
  tip.style.left=Math.max(8,Math.min(innerWidth-box.width-8,e.clientX-box.width/2))+'px';
  tip.style.top=Math.max(8,Math.min(innerHeight-box.height-8,e.clientY-box.height-14))+'px';
};
const isBreakTask = task => task.name?.trim().toLowerCase() === 'break';
const clockWithAllTime = renderClock;
renderClock = function(data, stats) {
  clockWithAllTime(data, stats);
  const work = data.segments.filter(s => !isBreakTask(s));
  document.querySelector('.clock-copy>p.hint').hidden = !work.length;
  $('#clockLegend').innerHTML = [...new Map(work.map(s => [s.task_id,s])).values()].map(s =>
    `<div class="clock-legend-item" style="--task:${s.color}"><i></i>${escapeHtml(s.name)}</div>`).join('') || '<span class="hint">No work time recorded yet today.</span>';
};

const todayShare = document.createElement('article');
todayShare.className = 'card today-share-card';
todayShare.innerHTML = '<div class="chart-head"><h3>Today’s task share</h3><span class="hint">Actual tracked time · Your selected range</span></div><div class="today-share-layout"><svg id="todayPie" viewBox="0 0 280 280" aria-label="Today task time share"></svg><div id="todayPieLegend" class="pie-legend"></div></div>';
document.querySelector('#today .insight-grid').before(todayShare);

function svgElement(svg, name, attrs, text) {
  const el=document.createElementNS(SVG_NS,name);
  for(const [key,value] of Object.entries(attrs)) el.setAttribute(key,value);
  if(text!=null) el.textContent=text;
  svg.append(el);return el;
}
function chartTip(el,text) {
  el.dataset.tip=text;el.onmouseenter=showTip;el.onmousemove=moveTip;el.onmouseleave=hideTip;
}
function glowLine(svg,attrs) {
  svgElement(svg,'polyline',{...attrs,fill:'none','stroke-width':8,opacity:.13,'stroke-linejoin':'round','stroke-linecap':'round',style:'pointer-events:none'});
  return svgElement(svg,'polyline',{...attrs,fill:'none','stroke-width':2.5,'stroke-linejoin':'round','stroke-linecap':'round',style:'pointer-events:none'});
}
function renderTodayShare(tasks) {
  const svg=$('#todayPie'),legend=$('#todayPieLegend'),total=tasks.reduce((n,t)=>n+t.seconds,0),circ=2*Math.PI*92;
  svg.innerHTML='';legend.innerHTML='';let offset=0;
  svgElement(svg,'circle',{cx:140,cy:140,r:92,class:'pie-track'});
  for(const task of tasks.filter(t=>t.seconds>0)) {
    const fraction=task.seconds/total;
    const arc=svgElement(svg,'circle',{cx:140,cy:140,r:92,class:'pie-arc',stroke:task.color,'stroke-dasharray':`${fraction*circ} ${circ}`,'stroke-dashoffset':-offset*circ,style:`--arc:${task.color}`});
    chartTip(arc,`${task.name} · ${formatDurationExact(task.seconds)} · ${(fraction*100).toFixed(1)}%`);offset+=fraction;
    legend.insertAdjacentHTML('beforeend',`<div class="pie-legend-item" style="--task:${task.color}"><i></i><span>${escapeHtml(task.name)}</span><b>${formatDurationExact(task.seconds)} · ${(fraction*100).toFixed(1)}%</b></div>`);
  }
  svgElement(svg,'text',{x:140,y:136,class:'pie-total'},formatDuration(total));
  svgElement(svg,'text',{x:140,y:158,class:'pie-caption'},'actual tracked time');
  if(!total)legend.innerHTML='<span class="hint">No tracked time in this range yet.</span>';
}

function renderFocusTimeline(svg,samples,range) {
  svg.innerHTML='<defs><filter id="focusGlow"><feGaussianBlur stdDeviation="2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>';svg.setAttribute('viewBox','0 0 740 260');
  const lo=range.start*3600,now=new Date(),hi=range.end==='present'?now.getHours()*3600+now.getMinutes()*60+now.getSeconds():Number(range.end)*3600;
  const span=Math.max(60,hi-lo),x=s=>52+(s-lo)/span*650,y=f=>210-(f-1)/4*176;
  for(let f=1;f<=5;f++) {
    svgElement(svg,'line',{x1:52,x2:702,y1:y(f),y2:y(f),class:'chart-grid-line'});
    svgElement(svg,'text',{x:39,y:y(f)+4,class:'chart-label y-label'},f);
  }
  for(let i=0;i<=4;i++) {
    const seconds=lo+span*i/4,d=new Date();d.setHours(0,0,seconds,0);
    svgElement(svg,'text',{x:52+650*i/4,y:239,class:'chart-label'},d.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'}));
  }
  svgElement(svg,'text',{x:52,y:17,class:'chart-label',style:'text-anchor:start'},'Focus / 5');
  const valid=samples.filter(s=>s.focus!=null),tasks=new Map();
  for(const s of valid) {
    // Clamp only the *visible period* at range boundaries, never the stored note.
    const midnight=new Date();midnight.setHours(0,0,0,0);
    const start=s.window_start?(new Date(s.window_start)-midnight)/1000:(s.midpoint_seconds??s.seconds);
    const end=s.window_end?(new Date(s.window_end)-midnight)/1000:(s.midpoint_seconds??s.seconds);
    const midpoint=(Math.max(lo,start)+Math.min(hi,end))/2;
    if(end<lo||start>hi)continue;
    const px=x(midpoint),py=y(s.focus);
    svgElement(svg,'circle',{cx:px,cy:py,r:10,fill:s.color,opacity:.13,style:'pointer-events:none'});
    const point=svgElement(svg,'circle',{cx:px,cy:py,r:5,fill:s.color,class:'chart-point',style:'filter:url(#focusGlow)'});
    chartTip(point,`${s.task} · Focus ${s.focus}/5\n${s.period||s.time}${s.difficulty!=null?' · Difficulty '+s.difficulty+'/10':''}\n${s.note||'No note saved'}${start<lo||end>hi?'\nPosition: midpoint of the portion in this range.':''}`);
    tasks.set(s.task,s.color);
  }
  $('#focusTaskKey').innerHTML=[...tasks].map(([name,color])=>`<span><i style="background:${color}"></i>${escapeHtml(name)}</span>`).join('');
  if(!valid.length)svgElement(svg,'text',{x:377,y:122,class:'chart-empty'},'No focus ratings in this range yet');
}

function renderShopWork(svg,data) {
  const days=data.days,width=Math.max(760,days.length*18+140),left=60,right=width-65,top=38,bottom=258;
  svg.setAttribute('viewBox',`0 0 ${width} 320`);svg.style.minWidth=days.length>40?width+'px':'0';svg.innerHTML='';
  if(!days.length)return;
  const maxHours=Math.max(1,Math.ceil(Math.max(...days.map(d=>d.work_seconds))/3600)),step=(right-left)/days.length;
  const x=i=>left+step*(i+.5),workY=s=>bottom-s/3600/maxHours*(bottom-top),openY=h=>bottom-h/24*(bottom-top);
  for(let i=0;i<=4;i++) {
    const py=bottom-(bottom-top)*i/4;
    svgElement(svg,'line',{x1:left,x2:right,y1:py,y2:py,class:'chart-grid-line'});
    svgElement(svg,'text',{x:left-9,y:py+4,class:'chart-label y-label'},(maxHours*i/4).toFixed(1)+'h');
    svgElement(svg,'text',{x:right+10,y:py+4,class:'chart-label',style:'text-anchor:start;fill:#f6bd70'},i===4?'12 AM +1':hourLabel(i*6));
  }
  svgElement(svg,'text',{x:left,y:16,class:'chart-label',style:'text-anchor:start;fill:#92bcff'},'WORK · HOURS');
  svgElement(svg,'text',{x:right,y:16,class:'chart-label',style:'text-anchor:end;fill:#f6bd70'},'OPENED · LOCAL TIME');
  days.forEach((d,i)=>{
    let base=0;
    for(const t of d.tasks) {
      svgElement(svg,'rect',{x:x(i)-Math.min(16,step*.52)/2,y:workY(base+t.seconds),width:Math.min(16,step*.52),height:(t.seconds/3600/maxHours)*(bottom-top),rx:2,fill:t.color,opacity:.48});base+=t.seconds;
    }
    if(i%Math.max(1,Math.ceil(days.length/12))===0||i===days.length-1)svgElement(svg,'text',{x:x(i),y:282,class:'chart-label'},d.date.slice(5));
  });
  glowLine(svg,{points:days.map((d,i)=>`${x(i)},${workY(d.work_seconds)}`).join(' '),stroke:'#8bb9ff'});
  const averageY=workY(data.average_seconds);
  svgElement(svg,'line',{x1:left,x2:right,y1:averageY,y2:averageY,stroke:'#b4c9ee','stroke-width':1.4,'stroke-dasharray':'3 5',style:'pointer-events:none'});
  svgElement(svg,'text',{x:left,y:307,class:'chart-label',style:'text-anchor:start;fill:#b4c9ee'},`Average: ${formatDurationExact(data.average_seconds)} / calendar day (zero-work days included)`);
  days.forEach((d,i)=>{
    svgElement(svg,'circle',{cx:x(i),cy:workY(d.work_seconds),r:3.2,fill:'#a9ccff'});
    if(d.opening_hour!=null) {
      const py=openY(d.opening_hour);
      svgElement(svg,'rect',{x:x(i)-4,y:py-4,width:8,height:8,rx:1,transform:`rotate(45 ${x(i)} ${py})`,fill:'#ffc275',stroke:'#ffe5bd','stroke-width':.6});
    }
    const target=svgElement(svg,'rect',{x:left+i*step,y:top-8,width:step,height:bottom-top+20,fill:'transparent',class:'day-hover-target'});
    const opened=d.opened_at?new Date(d.opened_at).toLocaleTimeString([],{hour:'numeric',minute:'2-digit',second:'2-digit'}):'Not recorded';
    chartTip(target,`${d.date}\nShop opened: ${opened}${d.opening_count>1?' (first of '+d.opening_count+' openings)':''}\nWork: ${formatDurationExact(d.work_seconds)}\n${d.tasks.map(t=>t.name+': '+formatDurationExact(t.seconds)).join('\n')}`);
  });
}
