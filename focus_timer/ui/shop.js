// Shop records are independent of timer sessions and calendar-day grouping.
const shopCard=document.createElement('article');shopCard.className='card shop-card';
shopCard.innerHTML='<div class="chart-head"><h3>Your shop</h3><button class="secondary" id="shopAction">Open shop</button></div><p class="hint" id="shopStatus">Record when you start, and what you expect from the day.</p><div id="shopSummary"></div>';
document.querySelector('.today-hero').after(shopCard);
const shopHistory=document.createElement('article');shopHistory.className='card shop-card shop-history';
shopHistory.innerHTML='<div class="section-head"><div><div class="eyebrow">Opening & closing</div><h2>Previous shop records</h2></div><span class="hint">Plans and reflections, kept together</span></div><div id="shopRecords" tabindex="0" aria-label="Previous shop records"></div>';
$('#heatmaps').after(shopHistory);
const shopModal=document.createElement('div');shopModal.className='modal';shopModal.innerHTML='<div class="card modal-card"><div class="modal-head"><h2>Open shop</h2><button id="cancelShop" aria-label="Cancel">×</button></div><textarea id="shopPlan" rows="4" placeholder="Core tasks, a plan, and how you’re feeling…"></textarea><div class="toolbar"><label>Focus now <select id="shopFocus"><option value="">Not rated</option>'+[1,2,3,4,5].map(n=>`<option>${n}</option>`).join('')+'</select></label><label>Expected difficulty <select id="shopDifficulty"><option value="">Not rated</option>'+Array.from({length:10},(_,i)=>`<option>${i+1}</option>`).join('')+'</select></label></div><div class="button-row"><button class="primary" id="saveShop">Open shop</button></div></div>';
document.body.append(shopModal);
let openShopRecord=null;
function shopSummaryText(r){
 if(!r.summary_json)return '';
 let s=JSON.parse(r.summary_json),p=s.best_focus_period;
 return `<p>Expected difficulty: <b>${r.expected_difficulty??'Not rated'}</b> · Observed average: <b>${s.actual_difficulty??'Not rated'}</b> <span class="hint">(${s.difficulty_samples} ratings)</span></p><p>${p?`Highest reported focus: <b>${p.focus}/5</b> · ${escapeHtml(p.task)} · ${formatDurationExact(p.seconds)}<br><span class="hint">${escapeHtml(new Date(p.start).toLocaleString())}–${escapeHtml(new Date(p.end).toLocaleTimeString())}. Based on check-in coverage, not continuous focus measurement.</span>`:'No focus-rated period recorded while the shop was open.'}</p>`;
}
async function refreshShop(){
 if(!window.pywebview?.api?.shop_records)return;
 let records=await window.pywebview.api.shop_records();openShopRecord=records.find(r=>!r.closed_at);
 $('#shopAction').textContent=openShopRecord?'Close shop':'Open shop';
 $('#shopStatus').textContent=openShopRecord?'Opened '+new Date(openShopRecord.opened_at).toLocaleString():'Record when you start, and what you expect from the day.';
 $('#shopSummary').innerHTML=openShopRecord?`<p class="shop-plan">${escapeHtml(openShopRecord.plan)}</p>`:'';
 $('#shopRecords').innerHTML=records.filter(r=>r.closed_at).map(r=>`<article class="shop-record"><div class="shop-record-date"><b>${escapeHtml(new Date(r.opened_at).toLocaleDateString(undefined,{weekday:'short',month:'short',day:'numeric',year:'numeric'}))}</b><span class="hint">Opened ${escapeHtml(new Date(r.opened_at).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'}))}</span><span class="hint">Closed ${escapeHtml(new Date(r.closed_at).toLocaleString())}</span></div><div class="shop-record-content"><p class="shop-plan">${escapeHtml(r.plan)||'<span class="hint">No plan recorded</span>'}</p><div class="shop-rating-chip">Opening focus · ${r.opening_focus==null?'Not rated':r.opening_focus+'/5'}</div><div class="shop-review">${shopSummaryText(r)}</div></div></article>`).join('')||'<p class="hint">No closed shop records yet.</p>';
}
$('#shopAction').onclick=async()=>{if(!openShopRecord){shopModal.classList.add('open');$('#shopPlan').focus();return}let result=await window.pywebview.api.close_shop();if(result.error)return toast(result.error);await refreshShop();toast('Shop closed. Review it in History.');};
$('#cancelShop').onclick=()=>shopModal.classList.remove('open');
$('#saveShop').onclick=async()=>{let button=$('#saveShop');button.disabled=true;try{let result=await window.pywebview.api.open_shop($('#shopPlan').value,Number($('#shopFocus').value)||null,Number($('#shopDifficulty').value)||null);if(result.error)return toast(result.error);shopModal.classList.remove('open');$('#shopPlan').value='';await refreshShop()}finally{button.disabled=false}};
window.addEventListener('pywebviewready',refreshShop);

const dailyCard=document.createElement('article');dailyCard.className='card chart-card daily-history';
dailyCard.innerHTML='<div class="chart-head"><h3>Time by day</h3><div class="toolbar"><label>From <input type="date" id="dailyFrom"></label><label>To <input type="date" id="dailyTo"></label><select id="dailyMetric" aria-label="Time metrics"><option value="both">Both</option><option value="total">Total tracked time</option><option value="effective">Rated effective time</option></select></div></div><p class="hint">Blue: total tracked time · Purple: rated effective time. Calendar dates, inclusive. Empty days remain empty.</p><div class="daily-scroll"><svg id="dailyBars" viewBox="0 0 760 250"></svg></div>';
document.querySelector('.heatmap-section-head').before(dailyCard);
const localDate=d=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,10);
$('#dailyTo').value=localDate(new Date());let monthStart=new Date();monthStart.setDate(monthStart.getDate()-29);$('#dailyFrom').value=localDate(monthStart);
async function refreshDaily(){
 if(!window.pywebview?.api?.daily_totals)return;
 let result=await window.pywebview.api.daily_totals($('#dailyFrom').value,$('#dailyTo').value);if(result.error)return toast(result.error);
 let svg=$('#dailyBars'),days=result.days,keys=$('#dailyMetric').value==='both'?['total','effective']:[$('#dailyMetric').value],width=Math.max(760,days.length*24+80),max=Math.max(3600,...days.flatMap(d=>keys.map(k=>d[k])));svg.setAttribute('viewBox',`0 0 ${width} 250`);svg.style.minWidth=width+'px';svg.innerHTML='';
 function el(name,attrs,text){let e=document.createElementNS(SVG_NS,name);for(let [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;svg.append(e);return e}
 for(let i=0;i<=4;i++){let y=210-i*45;el('line',{x1:48,x2:width-12,y1:y,y2:y,class:'chart-grid-line'});el('text',{x:40,y:y+3,class:'chart-label y-label'},(max*i/4/3600).toFixed(1)+'h')}
 let step=(width-64)/Math.max(1,days.length);
 days.forEach((d,i)=>{let x=52+i*step;keys.forEach((k,j)=>{let h=d[k]/max*180,bar=el('rect',{x:x+j*(step-4)/keys.length,y:210-h,width:Math.max(2,(step-4)/keys.length-1),height:h,rx:2,fill:k==='total'?'#739aff':'#bb94ff'});bar.dataset.tip=`${d.date} · ${k==='total'?'Total tracked':'Rated effective'}: ${formatDurationExact(d[k])}`;bar.onmouseenter=showTip;bar.onmousemove=moveTip;bar.onmouseleave=hideTip});if(i%Math.max(1,Math.ceil(days.length/12))===0||i===days.length-1)el('text',{x:x+step/2,y:235,class:'chart-label'},d.date.slice(5))});
}
for(let id of ['dailyFrom','dailyTo','dailyMetric'])$('#'+id).onchange=refreshDaily;
const analyticsBeforeDaily=refreshAnalytics;refreshAnalytics=async function(){await analyticsBeforeDaily();await refreshDaily();await refreshShop()};

// A quick preset without forcing Break into the four Core tasks.
let breakButton=document.createElement('button');breakButton.className='secondary';breakButton.textContent='Add Break stopwatch';$('#settingsNewTask').after(breakButton);breakButton.onclick=()=>{openTaskEditor();$('#taskName').value='Break';$('#taskMode').value='stopwatch'};
