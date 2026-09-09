const ICONS={
 diary:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="3" width="15" height="18" rx="2"/><path d="M8 3v18M3 7h4M3 12h4M3 17h4M11 8h6M11 12h6"/></svg>',
 observe:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2.5"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>',
 timer:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="13" r="8"/><path d="M9 2h6M12 5v3M12 13l3-2"/></svg>',
 history:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 5h16v15H4zM8 2v6M16 2v6M4 10h16"/></svg>',
 settings:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1l2-1.5-2-3.4-2.4 1A8 8 0 0 0 15 6l-.3-2.6h-4L10.4 6a8 8 0 0 0-1.6.9l-2.4-1-2 3.5 2 1.5a7 7 0 0 0 0 2.1l-2 1.5 2 3.5 2.4-1a8 8 0 0 0 1.6.9l.3 2.6h4l.3-2.6a8 8 0 0 0 1.6-.9l2.4 1 2-3.5-2-1.5a7 7 0 0 0 0-1z"/></svg>',
 briefcase:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="7" width="18" height="13" rx="3"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18M10 12v2h4v-2"/></svg>',
 code:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m8 7-5 5 5 5M16 7l5 5-5 5M14 4l-4 16"/></svg>',
 ai:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/><circle cx="12" cy="12" r="4"/><path d="M10.5 12h3"/></svg>',
 spark:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M12 2c.8 5.2 3.2 8 8 9-4.8 1-7.2 3.8-8 9-.8-5.2-3.2-8-8-9 4.8-1 7.2-3.8 8-9z"/><path d="M19 2v4M17 4h4"/></svg>',
 dot:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2" fill="currentColor"/></svg>',
 play:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="m8 5 11 7-11 7z"/></svg>',pause:'<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 5h4v14H7zM14 5h4v14h-4z"/></svg>',stop:'<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>',expand:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 4h6v6M20 4l-8 8M10 20H4v-6M4 20l8-8"/></svg>',collapse:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M10 4v6H4M4 10l7-7M14 20v-6h6M20 14l-7 7"/></svg>'
};
const TASK_STYLE={"Job Apps":{color:'#ff6f7e',icon:'briefcase'},"LeetCode":{color:'#ffb44a',icon:'code'},"ARENA":{color:'#a879ff',icon:'ai'},"Codex":{color:'#43d6a0',icon:'spark'}};
const OTHER_COLORS=['#53a7ff','#ef6bb3','#56c8cb','#fa8b5c','#8f9bff'];
const TASK_COLOR_CHOICES=['#53a7ff','#ef6bb3','#56c8cb','#fa8b5c','#8f9bff','#e76f8f','#75c96b','#d79bff','#ffd166','#5ed4e8','#f04452','#c4e538','#f4ef62','#00b894','#008fb3','#5260e8','#cd49dd','#bc8054','#e8dfd0','#93a4b8'];
function taskStyle(task){let preset=TASK_STYLE[task?.name],stored=/^#[0-9a-f]{6}$/i.test(task?.color||'')?task.color:null;return {color:stored||preset?.color||OTHER_COLORS[(Number(task?.id)||0)%OTHER_COLORS.length],icon:preset?.icon||'dot'}}
function icon(name){return ICONS[name]||ICONS.dot} function decorateIcons(root=document){root.querySelectorAll('[data-icon]').forEach(e=>e.innerHTML=icon(e.dataset.icon))}
function formatDuration(seconds){seconds=Math.max(0,Math.round(seconds||0));let h=Math.floor(seconds/3600),m=Math.floor(seconds%3600/60);return h?`${h} hr${h===1?'':'s'}${m?` ${m} min`:''}`:`${m} min`}
function formatClock(seconds){seconds=Math.max(0,Math.ceil(seconds||0));let h=Math.floor(seconds/3600),m=Math.floor(seconds%3600/60),s=seconds%60;return h?`${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`:`${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`}
function taskIcon(el,task){let s=taskStyle(task);el.style.setProperty('--task',s.color);el.innerHTML=icon(s.icon)}
document.addEventListener('DOMContentLoaded',()=>decorateIcons());
