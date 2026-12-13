/* Shared helpers for every dashboard page. */
const CSRF = document.querySelector('meta[name=csrf]')?.content || '';

function esc(s){return String(s ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function fmtBytes(n){if(n==null)return '-';const u=['B','KB','MB','GB','TB'];let i=0;n=+n;while(n>=1024&&i<u.length-1){n/=1024;i++;}return (i?n.toFixed(1):n)+' '+u[i];}
function fmtUptime(s){const d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return (d?d+'d ':'')+h+'h '+m+'m';}

async function api(method,url,data){
  const opt={method,headers:{'X-CSRF-Token':CSRF}};
  if(data!==undefined){opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(data);}
  const r=await fetch(url,opt);
  if(r.status===401){location='/login';throw new Error('Session expired');}
  let j={};try{j=await r.json();}catch(e){}
  if(!r.ok)throw new Error(j.error||('Request failed ('+r.status+')'));
  return j;
}

function toast(msg,type='success'){
  const box=document.getElementById('toasts');
  const el=document.createElement('div');
  el.className='alert alert-'+type+' shadow-sm mb-0 py-2';
  el.textContent=msg;box.appendChild(el);
  setTimeout(()=>el.remove(),type==='danger'?7000:4000);
}

/* Run an action from a button: disables it, shows result toast, then refreshes. */
async function act(btn,fn,after){
  if(btn)btn.disabled=true;
  try{const r=await fn();toast(r?.message||'Done');if(after)await after();}
  catch(e){toast(e.message,'danger');}
  finally{if(btn)btn.disabled=false;}
}

function badge(text,kind){return `<span class="badge text-bg-${kind}">${esc(text)}</span>`;}
function actionBadge(a){const k={read:'secondary',write:'primary',mkdir:'info',delete:'danger',rename:'warning'}[a]||'secondary';return badge(a,k);}
function quotaBar(q){
  if(!q.limit)return '<span class="text-muted small">no limit</span>';
  const p=Math.min(q.percent,100),c=q.level==='danger'?'bg-danger':q.level==='warning'?'bg-warning':'bg-success';
  return `<div class="progress"><div class="progress-bar ${c}" style="width:${p}%"></div></div><small class="text-muted">${q.percent}% used</small>`;
}
function empty(cols,msg){return `<tr><td colspan="${cols}" class="empty">${esc(msg)}</td></tr>`;}

document.addEventListener('DOMContentLoaded',()=>{
  document.querySelector('.menu-btn')?.addEventListener('click',()=>document.querySelector('.sidebar').classList.toggle('open'));
});
