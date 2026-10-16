const predictionHistory=document.createElement('article');predictionHistory.className='card prediction-history';
predictionHistory.innerHTML='<div class="section-head"><div><div class="eyebrow">Prediction & outcome</div><h2>What I expected · What happened</h2></div><span class="hint">Discomfort: 1 none · 5 moderate · 10 extreme</span></div><div id="predictionRecords" tabindex="0"></div>';
document.querySelector('#history .table-card').after(predictionHistory);
async function refreshPredictions(){
  if(!window.pywebview?.api?.get_reflection_history)return;
  const date=$('#historyDate').value||null,task=Number($('#historyTask').value)||null;
  const records=await window.pywebview.api.get_reflection_history(date);
  $('#predictionRecords').innerHTML=records.filter(r=>!task||r.task_id===task).map(r=>{
    const yesNo=v=>v==null?'—':v?'Yes':'No',feelings=r.feelings.map(f=>f==='other'&&r.other_feeling?'other: '+r.other_feeling:f).join(', ');
    return `<article class="prediction-record" style="--task:${r.color}"><div class="prediction-record-head"><strong>${escapeHtml(r.task_name)}</strong><span class="hint">${escapeHtml(new Date(r.started_at).toLocaleString())}${r.ended_at?' → '+escapeHtml(new Date(r.ended_at).toLocaleTimeString()):' · Ongoing'}</span></div>${r.target?`<p class="prediction-target">Target: ${escapeHtml(r.target)}</p>`:''}<div class="prediction-values"><span>Expected discomfort<b>${r.expected_discomfort??'—'}${r.expected_discomfort!=null?' / 10':''}</b></span><span>Actual discomfort<b>${r.actual_discomfort??'—'}${r.actual_discomfort!=null?' / 10':''}</b></span><span>Target finished<b>${yesNo(r.target_finished)}</b></span><span>Interrupted<b>${yesNo(r.interrupted)}</b></span></div>${feelings?`<p><span class="hint">Felt </span>${escapeHtml(feelings)}</p>`:''}${r.interrupted===1?`${r.interruption?'<p><span class="hint">Got stuck / interrupted </span>'+escapeHtml(r.interruption)+'</p>':''}${r.response?'<p><span class="hint">My response </span>'+escapeHtml(r.response)+'</p>':''}`:''}</article>`;
  }).join('')||'<p class="hint">No predictions or outcomes saved for this day. A short check once a day is enough.</p>';
}
const historyBeforePredictions=refreshHistory;
refreshHistory=async function(){await historyBeforePredictions();await refreshPredictions()};
$('#historyDate').addEventListener('change',refreshPredictions);$('#historyTask').addEventListener('change',refreshPredictions);$('#refreshHistory').addEventListener('click',refreshPredictions);
