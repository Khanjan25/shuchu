// Keep this quick and optional: consistency matters more than completeness.
const predictionForm=document.createElement('div');predictionForm.id='predictionForm';predictionForm.hidden=true;
predictionForm.innerHTML=`<p class="reflection-hint">A quick guess, if useful. Your timer is already running.</p>
  <label class="reflection-label" for="sessionTarget">Target for this session</label>
  <input id="sessionTarget" maxlength="160" placeholder="Read two pages · Attempt one problem">
  <div class="reflection-label" id="expectedLabel">Expected discomfort</div>
  <div class="discomfort-scale" id="expectedDiscomfort" role="group" aria-labelledby="expectedLabel"></div>
  <p class="scale-meaning">1 · none &nbsp; 5 · moderate &nbsp; 10 · extreme</p>
  <p class="reflection-hint">Available for five minutes after starting.</p>`;
const outcomeForm=document.createElement('div');outcomeForm.id='outcomeForm';outcomeForm.hidden=true;
outcomeForm.innerHTML=`<div id="targetReminder" class="target-reminder"></div>
  <div class="reflection-label" id="actualLabel">Actual discomfort</div>
  <p class="reflection-hint">How working felt overall.</p>
  <div class="discomfort-scale" id="actualDiscomfort" role="group" aria-labelledby="actualLabel"></div>
  <p class="scale-meaning">1 · none &nbsp; 5 · moderate &nbsp; 10 · extreme</p>
  <div class="reflection-question"><span id="finishedLabel">Did I finish my target?</span><div id="targetFinished" class="yes-no" role="group" aria-labelledby="finishedLabel"></div></div>
  <div class="reflection-label">How did I feel?</div>
  <details id="feelingsDropdown" class="feelings-dropdown"><summary id="feelingsSummary">Choose feelings…</summary><div id="feelingChoices"></div></details>
  <input id="otherFeeling" maxlength="40" placeholder="A short label for other" aria-label="Other feeling" hidden>
  <div class="reflection-question"><span id="interruptedLabel">Did anything interrupt my progress?</span><div id="wasInterrupted" class="yes-no" role="group" aria-labelledby="interruptedLabel"></div></div>
  <div id="interruptionFields" hidden><label class="reflection-label" for="interruptionText">What interrupted me or where did I get stuck?</label><input id="interruptionText" maxlength="240"><label class="reflection-label" for="responseText">What did I do in response?</label><input id="responseText" maxlength="240"></div>
  <details class="outcome-note"><summary>Add a task note</summary><div id="outcomeNoteSlot"></div></details>`;
$('#note').before(predictionForm,outcomeForm);
const formError=document.createElement('p');formError.id='reflectionError';formError.role='status';formError.hidden=true;$('#checkin .check-actions').before(formError);
let reflectionKey=null,expectedDiscomfort=null,actualDiscomfort=null,targetFinished=null,wasInterrupted=null;
const feelingLabels=['anxious','frustrated','inadequate','ashamed','bored','overwhelmed','left behind','other'];
$('#feelingChoices').innerHTML=feelingLabels.map(name=>`<label><input type="checkbox" value="${name}"> ${name}</label>`).join('');
function selectedFeelings(){return [...document.querySelectorAll('#feelingChoices input:checked')].map(e=>e.value)}
function fitReflection(){if(!['prediction','wrapup'].includes(state?.panel?.mode))return;requestAnimationFrame(()=>{let box=$('#checkin'),style=getComputedStyle(box),children=[...box.children].filter(e=>!e.hidden&&getComputedStyle(e).display!=='none'),height=children.reduce((n,e)=>{let s=getComputedStyle(e);return n+e.getBoundingClientRect().height+parseFloat(s.marginTop||0)+parseFloat(s.marginBottom||0)},0)+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom)+Math.max(0,children.length-1)*parseFloat(style.gap||0)+4;window.pywebview?.api?.resize_reflection(state.panel.segment_id,Math.ceil(height))})}
function feelingChange(){const selected=selectedFeelings();$('#feelingsSummary').textContent=selected.length?selected.join(', '):'Choose feelings…';$('#otherFeeling').hidden=!selected.includes('other');fitReflection()}
$('#feelingChoices').onchange=feelingChange;
function ratingButtons(id,value,choose){const root=$('#'+id);root.innerHTML='';for(let i=1;i<=10;i++){let b=document.createElement('button');b.type='button';b.textContent=i;b.setAttribute('aria-label',i===1?'1 · No discomfort':i===5?'5 · Moderate discomfort':i===10?'10 · Extreme discomfort':String(i));b.setAttribute('aria-pressed',value===i);b.onclick=()=>{choose(value===i?null:i);drawReflectionChoices()};root.append(b)}}
function binaryButtons(id,value,choose){let root=$('#'+id);root.innerHTML='';for(const [label,v] of [['Yes',true],['No',false]]){let b=document.createElement('button');b.type='button';b.textContent=label;b.setAttribute('aria-pressed',value===v);b.onclick=()=>{choose(value===v?null:v);drawReflectionChoices()};root.append(b)}}
function drawReflectionChoices(){ratingButtons('expectedDiscomfort',expectedDiscomfort,v=>expectedDiscomfort=v);ratingButtons('actualDiscomfort',actualDiscomfort,v=>actualDiscomfort=v);binaryButtons('targetFinished',targetFinished,v=>targetFinished=v);binaryButtons('wasInterrupted',wasInterrupted,v=>wasInterrupted=v);$('#interruptionFields').hidden=wasInterrupted!==true;fitReflection()}
function reflectionDraft(){return {target:$('#sessionTarget').value,expected:expectedDiscomfort,actual_discomfort:actualDiscomfort,target_finished:targetFinished,feelings:selectedFeelings(),other_feeling:$('#otherFeeling').value,interrupted:wasInterrupted,interruption:$('#interruptionText').value,response:$('#responseText').value}}
function persistReflectionDraft(){if(reflectionKey)sessionStorage.setItem(reflectionKey,JSON.stringify(reflectionDraft()))}
for(const event of ['input','change','click']){$('#predictionForm').addEventListener(event,persistReflectionDraft);$('#outcomeForm').addEventListener(event,persistReflectionDraft)}
function restoreReflectionDraft(key){let d={};try{d=JSON.parse(sessionStorage.getItem(key)||'{}')}catch{}expectedDiscomfort=d.expected??null;actualDiscomfort=d.actual_discomfort??null;targetFinished=d.target_finished??null;wasInterrupted=d.interrupted??null;$('#sessionTarget').value=d.target||'';$('#otherFeeling').value=d.other_feeling||'';$('#interruptionText').value=d.interruption||'';$('#responseText').value=d.response||'';document.querySelectorAll('#feelingChoices input').forEach(e=>e.checked=(d.feelings||[]).includes(e.value));$('#feelingsDropdown').open=false;feelingChange();drawReflectionChoices()}
const renderWithoutReflection=renderState;
renderState=function(s){
  const mode=s.panel?.mode,key=['prediction','wrapup'].includes(mode)?'reflection-'+s.panel.draft_key:null;
  const panelChanged=key!==reflectionKey;
  if(key!==reflectionKey){persistReflectionDraft();reflectionKey=key;restoreReflectionDraft(key);$('#reflectionError').hidden=true}
  // Existing textarea and note handler stay single: no duplicate note storage.
  if(mode==='wrapup'){if($('#note').parentElement!==$('#outcomeNoteSlot'))$('#outcomeNoteSlot').append($('#note'))}
  else if($('#note').parentElement!==$('#checkin'))$('#ratings').before($('#note'));
  renderWithoutReflection(s);
  predictionForm.hidden=mode!=='prediction';outcomeForm.hidden=mode!=='wrapup';
  $('#checkin').classList.toggle('reflection-mode',['prediction','wrapup'].includes(mode));
  $('#note').hidden=mode==='prediction';
  if(mode==='prediction'){$('#saveCheckin').textContent='Save prediction';$('#later').textContent='Skip'}
  if(mode==='wrapup'){
    if(s.panel.task_color)document.documentElement.style.setProperty('--task',s.panel.task_color);
    const target=s.panel.reflection?.target;
    $('#targetReminder').hidden=!target;$('#targetReminder').textContent=target?'Your target: '+target:'';
    $('#saveCheckin').textContent='Save wrap-up';$('#later').textContent='Skip';
  }
  if(key!==null&&panelChanged)fitReflection();
};
window.appUpdate=renderState;
const saveOriginalPanel=$('#saveCheckin').onclick;
$('#saveCheckin').onclick=async()=>{
  const panel=state?.panel;if(!['prediction','wrapup'].includes(panel?.mode))return saveOriginalPanel();
  const button=$('#saveCheckin');if(button.disabled)return;button.disabled=true;
  const key=reflectionKey,noteKey=lastDraftKey,values=reflectionDraft();
  try{
    const result=panel.mode==='prediction'?await window.pywebview.api.save_prediction(panel.segment_id,values.target,values.expected):await window.pywebview.api.save_reflection_outcome(panel.segment_id,values,$('#note').value);
    if(result?.error){$('#reflectionError').textContent=result.error;$('#reflectionError').hidden=false;return}
    sessionStorage.removeItem(key);sessionStorage.removeItem(noteKey);
  }finally{button.disabled=false}
};
drawReflectionChoices();
for(const details of outcomeForm.querySelectorAll('details'))details.addEventListener('toggle',fitReflection);
