import {arrangeData,arrangeInputs,block,btn,dateText,diaryCard,diaryInputs,e,evidence,examples,feedbackInputs,fields,icon,options,pick,planCard,shift,study,tick,trialInputs,turnCard,welcome} from './components.js';

const $=s=>document.querySelector(s);
const main=$('#main'),sheet=$('#sheet'),notice=$('#toast');
let state,holdout,timer,seq=0,busy=false,typed='',onSubmit;
const tabs={today:['对话','chat'],diary:['回顾','diary'],study:['模型对照','bars']};
const route=()=>Object.hasOwn(tabs,location.hash.slice(1))?location.hash.slice(1):'today';
const personal=()=>state.space==='personal';
const dayAttr=day=>`data-day="${e(day)}"`;
const version=day=>({day,version:state.drafts[day]?.version||'d0'});
const prefLabels={solo:'通常想独处',together:'通常想结伴',short:'通常选短版',long:'通常选常规版'};
function toast(msg){
  if(!msg)return;
  clearTimeout(timer);
  if(sheet.open){$('#error').textContent=msg;return;}
  notice.textContent=msg;notice.hidden=false;
  timer=setTimeout(()=>notice.hidden=true,4500);
}
function modal(title,html,submit='',action=null) {
  onSubmit=action;
  sheet.innerHTML=`<form id="dialogForm"><div class="row spread modal-head"><h2 id="sheet-title">${e(title)}</h2>${btn('close','','quiet','close','aria-label="关闭"')}</div>
    <div class="modal-body">${html}</div><div id="error" class="warning" role="alert"></div>
    ${submit?`<div class="modal-end">${btn('close','取消')}<button class="primary" type="submit">${e(submit)}</button></div>`:''}</form>`;
  if(!sheet.open)sheet.showModal();
  sheet.scrollTop=0;
}
function confirmAction(title,details,label,action){
  modal(title,`<p>${e(details)}</p>`,label,action);
}
function setBusy(value) {
  busy=value;
  if(value)document.body.setAttribute('aria-busy','true');else document.body.removeAttribute('aria-busy');
  if($('#send'))$('#send').disabled=value;
  if($('#message'))$('#message').readOnly=value;
  const progress=$('#progress');
  if(progress)progress.hidden=!value;
}
async function api(path,data) {
  const headers={'X-CampusPause':'1'};
  if(data)headers['Content-Type']='application/json';
  const response=await fetch(path,{headers,method:data?'POST':'GET',body:data?JSON.stringify(data):undefined,cache:'no-store'});
  const out=await response.json();
  if(!response.ok)throw Object.assign(new Error(out.error||'读取失败'),{status:response.status});
  return out;
}
async function load(space='personal'){
  const id=++seq;
  setBusy(true);
  try{
    const fresh=await api('/api/state?space='+space);
    if(id!==seq)return;
    state=fresh;typed='';sheet.close();render();
  }catch(err){
    if(id===seq)main.innerHTML=`<section class="panel page"><h2>暂时无法连接课间</h2><p>请检查本机服务是否还在运行。</p>${btn('reload','重新连接','primary','spin')}</section>`;
  }finally{if(id===seq)setBusy(false);}
}
async function change(op,params={},next=''){
  if(busy&&!['stop','new','consent','erase'].includes(op))return;
  const id=++seq;
  setBusy(true);
  try{
    const fresh=await api('/api/change',{space:state.space,revision:state.revision,op,request_id:crypto.randomUUID(),...params});
    if(id!==seq)return;
    state=fresh;
    if(['chat','retry','new','stop','erase','consent','delete'].includes(op))typed='';
    sheet.close();
    if(next&&route()!==next)history.replaceState(null,'','#'+next);
    render();
    const msg=state.notice||({undo:'已恢复上一版',apply:'已应用变化',feedback:'已记录反馈',delete:'已删除',draft:'草稿已更新',erase:'个人数据已清除',settings:'设置已更新',remember:state.remember?'已开启本机保存':'已移除磁盘副本'}[op]);
    toast(msg);
    const turn=state.turns.at(-1);
    $('#updates').textContent=msg||turn?.reply||'已更新';
    if(op==='chat'||op==='consent'||op==='new')$('#message')?.focus({preventScroll:true});
    if(['arrange','example','trial','propose','variant','apply','draft'].includes(op)&&route()==='today'){
      const selector=({draft:'[data-draft]',trial:'[data-preview]',propose:'[data-feedback]'})[op]||'[data-plan]';
      $(selector)?.scrollIntoView({block:'nearest'});
    }
  }catch(err){
    if(id!==seq)return;
    if(err.status===409){await load(state.space);toast('内容已变化，请核对最新卡片后再操作。');}
    else toast(err.status?err.message:'本机服务连接中断。请检查服务后刷新，核对上次操作。');
  }finally{if(id===seq)setBusy(false);}
}
function consent(){
  return `<div class="disclosure">${icon('shield')}<span>开始后，本轮消息、最近最多 16 轮合格对话、当前计划与回顾草稿、工具结果可能发送给 DeepSeek 并产生费用。明确改约直接生效，可以撤销。日记和反馈需确认保存。</span></div>${btn('start','开始对话','primary','chat')}`;
}
function chatPage(s){
  const active=s.settings.online, demo=!personal(), drafts=Object.keys(s.drafts).sort().reverse();
  const hasTurns=!!s.turns.length;
  const day=s.focus_day||s.day;
  const heading=demo?'示例空间':active?'智能对话':'个人空间';
  return `<div class="workspace">
    <section class="chat pane">
      <div class="chat-head row spread"><div class="row"><h2>${heading}</h2><span class="hint">${dateText(s.day)}</span></div>
       ${hasTurns||drafts.length||s.current?btn('new','新对话','text','plus'):''}</div>
      <div class="feed" tabindex="0" aria-label="对话与执行记录">
       ${demo?welcome(s)+`<div class="examples">${Object.entries(examples).map(([k,v])=>btn('example',v,k===s.example?'soft':'quiet','',`data-name="${k}"`)).join('')}</div>`:''}
       ${!demo&&(!active||!hasTurns)?welcome(s):''}
       ${s.turns.map(turnCard).join('')}
       <div class="row jumps">${drafts.length?btn('viewDraft','查看回顾草稿','soft','diary'):''}${s.current?btn('viewPlan','查看当前安排','soft','calendar'):''}</div>
       ${s.can_retry?btn('retry','重试上一条','quiet','spin'):''}
      </div>
      <div class="compose">
        <div class="row quick">${btn('arrange','安排空档','text','calendar')}${btn('editDiary','填写回顾','text','diary',dayAttr(day))}
          ${demo&&!active&&s.remote_available?btn('showConsent','开始对话','soft','chat'):''}
        </div>
        <div id="progress" role="status" hidden><span>正在处理…</span>${btn('stop','停止','quiet','stop')}</div>
        ${active?`<form id="compose"><textarea id="message" aria-label="消息" maxlength="1000" rows="2" placeholder="跟我聊聊，或者说说想怎么安排…" required>${e(typed)}</textarea>
          <button id="send" type="submit" aria-label="发送" class="primary">${icon('up')}</button></form>
          <small>DeepSeek · 最多 16 轮上下文 · 发送前请移除个人标识</small>`:
          `<small>${demo?'示例仅作演示，换一个示例会清空当前示例的改动。':'表单独立可用。智能对话未开启，不会向模型发送消息。'}</small>`}
      </div>
    </section>
    <aside class="side">
      ${drafts.map(day=>diaryCard(s,day)).join('')}
      ${planCard(s)}
      ${evidence(s)}
      ${drafts.length?'':`<section class="panel add"><div class="row spread"><h3>今天的回顾</h3>${icon('diary')}</div>
      <p class="hint">${s.diary.some(r=>r.day===s.day)?'今天已有记录，可以继续核对。':'在对话里说说今天的状态，或直接填写。保存前都能修改。'}</p>
      <a href="#diary" class="more">查看回顾 ${icon('arrow')}</a></section>`}
    </aside>
   </div>`;
}
function diaryPage(s){
  const old=s.diary.filter(d=>d.day<shift(s.day,-1)).sort((a,b)=>b.day.localeCompare(a.day));
  return `<section class="page"><div class="row spread"><h1>日常回顾</h1><a class="more" href="#today">回到对话 ${icon('arrow')}</a></div>
  <p class="hint">${personal()?(s.remember?'已开启本机保存。':'记录仅在本次会话保留。可在设置中开启本机保存。'):'示例空间 · 虚构记录'} 昨日补记不改变今天的计划。</p>
  <div class="diary-grid">${diaryCard(s,s.day)}${diaryCard(s,shift(s.day,-1))}</div>
  <section class="panel"><h3>根据已保存回顾估计</h3>
  <p class="hint">资料不完整就跳过。预测晚间体力偏低的概率，只用于活动排序。</p>
  <div class="row">${btn('forecast','看今天','quiet','','data-when="today"')}${btn('forecast','看明天','soft','','data-when="tomorrow"')}</div></section>
  ${s.forecast?evidence({...s,weather:null}):''}
  ${old.length?`<details class="panel"><summary>更早的记录 · ${old.length}</summary>
   ${old.map(r=>`<p>${e(r.day)} · 体力 ${r.q4} 分 ${btn('delete','删除','text danger','',dayAttr(r.day))}</p>`).join('')}</details>`:''}</section>`;
}
async function render(){
  if(!state)return;
  const page=route();
  $('#nav').innerHTML=Object.entries(tabs).map(([k,[label,glyph]])=>`<a href="#${k}" ${k===page?'aria-current="page"':''}>${icon(glyph)}${label}</a>`).join('');
  $('#tools').innerHTML=btn('space',personal()?'体验示例':'回到个人','quiet',personal()?'play':'undo')+btn('settings','设置','text','settings');
  if(page==='study'){
    main.innerHTML='<p class="loading">读取已完成的研究汇总…</p>';
    try{
      holdout??=await api('/holdout.json');
      if(route()===page)main.innerHTML=study(holdout);
    }catch{if(route()===page)main.innerHTML='<p class="loading">终评汇总暂时不可用。</p>';}
  }else{
    main.innerHTML=page==='diary'?diaryPage(state):chatPage(state);
    const feed=$('.feed');
    if(feed&&state.turns.length)feed.scrollTop=feed.scrollHeight;
    if(busy)setBusy(true);
  }
}
function preferences(){
  const pending=state.preference_pending;
  const items=Object.entries(state.preferences);
  modal('跨天偏好',`<p class="hint">每项单独确认后，在本机保存 30 天，只用于活动排序。当天的想法优先。</p>
    ${items.map(([k,v])=>`<div class="row spread"><b>${e(prefLabels[v.value])}</b>${btn('removePref','删除','text danger','',`data-field="${k}"`)}</div><small>${new Date(v.expires*1000).toLocaleDateString('zh-CN')} 到期</small>`).join('')}
    ${items.length?`<div class="row">${btn('skipPref','下次先不用','text')}${btn('disablePref','删除全部偏好','text danger')}</div>`:''}
    ${pending?`<div class="suggest"><b>确认保存「${e(prefLabels[pending.value])}」？</b><div class="row">${btn('confirmPref','确认保存偏好','primary')}${btn('dismissPref','取消','quiet')}</div></div>`:
    `<div class="form-grid">${Object.entries(prefLabels).map(([k,v])=>btn('choose',v,'quiet','',`data-value="${k}"`)).join('')}</div>`}`);
}
function settings(){
  const s=state,mine=personal();
  modal('设置',`<h3>智能对话</h3>
    ${s.settings.online?`<p>已开启 DeepSeek · 当前保留 ${s.history_count} 轮合格历史。</p>${btn('revoke','撤回授权','quiet','shield')}`:
      s.remote_available?consent():btn('setup','查看配置步骤','quiet','key')}
    <hr><h3>天气</h3><p class="hint">${mine?'开启实时天气后，查询会向 Open-Meteo 发送所选城市的固定坐标和日期，不读取设备定位。':'情景天气只用于示例。'} 修改设置会清除依赖旧天气的计划。</p>
    <div class="form-grid">${pick('source','来源',mine?{off:'关闭',live:'实时天气'}:{off:'关闭',clear:'晴天示例',rain:'雨天示例'},s.settings.source)}${pick('city','所在城市',options(s.cities),s.settings.city)}</div>
    ${mine?`<hr><h3>本机数据</h3><p class="hint">默认不写入磁盘。保存仅含已确认的日记和反馈，不含聊天原文。关闭后移除磁盘副本。</p>
    <div class="row">${btn('remember',s.remember?'关闭本机保存':'开启本机保存','quiet')}${btn('prefs','跨天偏好','quiet')}${btn('erase','清除个人数据','text danger')}</div>`:''}`,'保存天气设置',v=>change('settings',{values:v}));
}
function setup(){
  modal('配置 DeepSeek',`<ol class="steps"><li>在项目文件夹中把 <code>config.example</code> 复制为 <code>.env</code>。</li>
    <li>用文本编辑器在 <code>DEEPSEEK_API_KEY=</code> 后填入你的密钥，保存文件。也可以通过同名环境变量配置。</li>
    <li>重启本机服务，回到个人空间，阅读分享范围后再点“开始对话”。</li></ol>
    <p class="hint">请勿将密钥粘贴到聊天框、截图或发给他人。DeepSeek 按使用量收费。</p>${btn('reload','已重启，重新检查','primary','spin')}`);
}

function editDiary(day) {
  const s=state, d=s.drafts[day], before=d?.answers||s.diary.find(r=>r.day===day)||{};
  modal(dateText(day)+' · 核对回顾',diaryInputs(s,day),'更新草稿',v=>{
    const values={};
    for(const k of Object.keys(fields)){
      const n=Number(v[k])||null;
      if(n!==(before[k]||null)||d?.conflicts[k])values[k]=n;
    }
    if(!Object.keys(values).length)return sheet.close();
    return change('draft',{action:'form',...version(day),values});
  });
}
async function send(){
  const text=$('#message')?.value.trim();
  if(text&&!busy)await change('chat',{text},'today');
}
const clearTip='此操作将清除当前对话、计划、未保存的回顾和待确认的反馈。已保存的日记仍保留。';
async function act(b) {
  const {do:op,day,field,value,name,when}=b.dataset;
  if(op==='close')return sheet.close();
  if(op==='reload')return load(state?.space);
  if(!state||busy&&!['stop','space','new','settings','revoke','erase'].includes(op))return;
  const s=state,base_id=s.current?.id;
  const pref=async(action,data={})=>{
    await change('preference',{action,...data});
    if(state!==s&&['choose','delete','confirm','dismiss'].includes(action))preferences();
  };
  switch(op){
    case 'settings':return settings();
    case 'setup':return setup();
    case 'space':{
      const go=()=>{history.replaceState(null,'','#today');return load(personal()?'demo':'personal');};
      if(s.settings.online||s.current||s.turns.length||typed||Object.keys(s.drafts).length)
        return confirmAction('要切换空间吗？',clearTip+' 返回后要重新开启对话。','切换空间',go);
      return go();
    }
    case 'showConsent':return modal('在示例空间聊天',consent());
    case 'start':return change('consent',{enabled:true},'today');
    case 'new':
      if(s.current||Object.keys(s.drafts).length||typed)return confirmAction('开始新对话？',clearTip,'开始新对话',()=>change('new'));
      return change('new');
    case 'revoke':return confirmAction('撤回对话授权？',clearTip+' 已经发送的内容无法撤回。','撤回授权',()=>change('consent',{enabled:false}));
    case 'stop':case 'retry':return change(op);
    case 'example':return change(op,{name});
    case 'erase':return confirmAction('清除个人数据？','清除对话、安排、回顾、偏好和反馈，删除本浏览器身份的本机记录。此操作无法撤销。','确认清除',()=>change('erase',{confirmed:true}));
    case 'remember':return confirmAction(s.remember?'关闭本机保存？':'开启本机保存？',s.remember?'删除本机保存的日记和反馈，当前会话仍可使用。':'已确认的日记和反馈将保存在这台设备，本浏览器可再次读取。请勿在公用设备开启。','确认',()=>change('remember',{enabled:!s.remember}));
    case 'prefs':return preferences();
    case 'choose':return pref('choose',{field:['short','long'].includes(value)?'length':'company',value});
    case 'confirmPref':return pref('confirm',{confirmed:true});
    case 'dismissPref':return pref('dismiss');
    case 'removePref':return pref('delete',{field});
    case 'disablePref':return pref('disable');
    case 'skipPref':return pref('pause');
    case 'viewPlan':case 'viewDraft':{
      const card=$(op==='viewPlan'?'[data-plan]':'[data-draft]');
      if(card){card.tabIndex=-1;card.focus({preventScroll:true});card.scrollIntoView({block:'start'});}
      return;
    }
    case 'editDiary':return editDiary(day);
    case 'accept':case 'reject':case 'pause':case 'resume':
      return change('draft',{action:op,...version(day),...(field?{field}:{})});
    case 'discard':return confirmAction('丢弃这份草稿？','已保存的日记不变。','丢弃',()=>change('draft',{action:op,...version(day)}));
    case 'save':case 'saveUpdate':
      return change('save',{...version(day),confirmed:true,...(op==='saveUpdate'?{update:true,base_id}:{})});
    case 'delete':return confirmAction('要删除 '+day+' 的日记吗？',clearTip,'确认删除',()=>change('delete',{day,confirmed:true}));
    case 'forecast':return change('forecast',{values:{target_day:when}});
    case 'refresh':return change('refresh',{id:s.refresh_id});
    case 'undo':return change('undo',{id:base_id});
    case 'apply':return change('apply',{confirmed:true,id:s.preview.id});
    case 'feedback':return change('feedback',{confirmed:true,id:s.feedback_card.id});
    case 'short':case 'long':return change('variant',{values:{base_id,preference:op}});
    case 'arrange':return modal('安排一段空档',arrangeInputs(s),'生成安排',v=>change('arrange',{values:arrangeData(v)},'today'));
    case 'addBlock':{
      const blocks=$('#blocks'),i=blocks.childElementCount;
      if(i<8)blocks.insertAdjacentHTML('beforeend',block(s,i));
      if(i>=7)b.disabled=true;
      return;
    }
    case 'propose':return modal('活动反馈',feedbackInputs(s),'核对反馈',v=>change('propose',{values:{base_id,...v}}));
    case 'trial':return modal('试算变化',trialInputs(s),'只看结果',v=>{
      const values={base_id,change:v.change};
      if(['deadline','meeting'].includes(v.change))values.minutes=Number(v.minutes);
      if(v.change==='meeting')values.name=v.name;
      return change('trial',{values});
    });
  }
}
document.addEventListener('click',event=>{
  const b=event.target.closest('button[data-do]');
  if(b)act(b);
});
document.addEventListener('submit',event=>{
  event.preventDefault();
  if(event.target.id==='compose')return send();
  if(event.target.id==='dialogForm')return onSubmit?.(Object.fromEntries(new FormData(event.target)));
});
document.addEventListener('input',event=>{
  const el=event.target;
  if(el.id==='message')typed=el.value;
  if(el.name==='activity')$('#custom').hidden=el.value!=='custom';
  if(el.name==='change'){
    $('#minutes').hidden=!['deadline','meeting'].includes(el.value);
    $('#event').hidden=el.value!=='meeting';
  }
});
document.addEventListener('keydown',event=>{
  if(event.target.id==='message'&&event.key==='Enter'&&!event.shiftKey&&!event.isComposing&&event.keyCode!==229){
    event.preventDefault();send();
  }
});
window.addEventListener('hashchange',()=>{sheet.close();render();});
load();
