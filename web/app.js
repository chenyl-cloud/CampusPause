import {arrangeData,arrangeInputs,basicFields,block,btn,consent,dateText,diaryCard,diaryInputs,e,energyChart,evidence,examples,feedbackInputs,fields,guideCard,icon,options,pick,planCard,sampleChat,shift,study,trialInputs,turnCard,welcome} from './components.js';

const $=s=>document.querySelector(s);
const main=$('#main'),sheet=$('#sheet'),notice=$('#toast');
let state,holdout,timer,seq=0,busy=false,typed='',onSubmit;
const tabs={today:['对话','chat'],diary:['回顾','diary'],study:['模型对照','bars']};
const route=()=>Object.hasOwn(tabs,location.hash.slice(1))?location.hash.slice(1):'today';
const personal=()=>state.space==='personal';
const dayAttr=day=>`data-day="${e(day)}"`;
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
    if(['chat','retry','new','stop','erase','consent'].includes(op))typed='';
    sheet.close();
    if(next&&route()!==next)history.replaceState(null,'','#'+next);
    render();
    const msg=state.notice||({undo:'已恢复上一版',apply:'已应用变化',feedback:'已记录反馈',delete:'已删除该日记录',diary_save:'回顾已更新',diary_undo:'已撤回上次修改',erase:'个人数据已清除',settings:'设置已更新',remember:state.remember?'已开启本机保存':'已移除磁盘副本'}[op]);
    toast(msg);
    const turn=state.turns.at(-1);
    $('#updates').textContent=msg||turn?.reply||'已更新';
    if(op==='chat'||op==='consent'||op==='new')$('#message')?.focus({preventScroll:true});
    if(['arrange','example','trial','propose','variant','apply','diary_save'].includes(op)&&route()==='today'){
      const selector=({diary_save:'[data-diary]',trial:'[data-preview]',propose:'[data-feedback]'})[op]||'[data-plan]';
      $(selector)?.scrollIntoView({block:'nearest'});
    }
  }catch(err){
    if(id!==seq)return;
    if(err.status===409){await load(state.space);toast('内容已变化，请核对最新卡片后再操作。');}
    else toast(err.status?err.message:'本机服务连接中断。请检查服务后刷新，核对上次操作。');
  }finally{if(id===seq)setBusy(false);}
}

function chatPage(s){
  const active=s.settings.online, demo=!personal();
  const hasTurns=!!s.turns.length;
  const heading=demo?'示例空间':active?'智能对话':'个人空间';
  const focusDay=s.focus_day||s.yesterday;
  return `${guideCard(s)}<div class="workspace">
    <section class="chat pane">
      <div class="chat-head row spread"><div class="row"><h2>${heading}</h2><span class="hint">${dateText(s.day)}</span></div>
       ${hasTurns||s.current?btn('new','新对话','text','plus'):''}</div>
      <div class="feed" tabindex="0" aria-label="对话与执行记录">
       ${demo?welcome(s)+`<div class="examples">${Object.entries(examples).map(([k,v])=>btn('example',v,k===s.example?'soft':'quiet','',`data-name="${k}"`)).join('')}</div>`:''}
       ${!demo&&!hasTurns?welcome(s):''}
       ${s.turns.map(turnCard).join('')}
       <div class="row jumps">${btn('viewDiary','查看状态卡','soft','diary')}${s.current?btn('viewPlan','查看当前安排','soft','calendar'):''}</div>
       ${s.can_retry?btn('retry','重试上一条','quiet','spin'):''}
      </div>
      <div class="compose">
        <div class="row quick">${btn('arrange','安排空档','text','calendar')}${btn('quickBasic','填写昨日四项','text','diary',dayAttr(s.yesterday))}
          ${!active&&s.remote_available?btn(demo?'showConsent':'start','开启对话','soft','chat'):''}
        </div>
        <div id="progress" role="status" hidden><span>正在处理…</span>${btn('stop','停止','quiet','stop')}</div>
        ${active?`<form id="compose"><textarea id="message" aria-label="消息" maxlength="1000" rows="2" placeholder="跟我聊聊昨天或今天，或者说说想怎么安排空档…" required>${e(typed)}</textarea>
          <button id="send" type="submit" aria-label="发送" class="primary">${icon('up')}</button></form>
          <small>DeepSeek · 32 轮记忆 · 聊天更新的状态随时可改或撤回</small>`:
          `<small>${demo?'示例仅作演示，切换示例会重置当前示例改动。':'开启对话后可直接自然交流；未开启时表单与状态卡仍可独立使用。'}</small>`}
      </div>
    </section>
    <aside class="side">
      ${planCard(s)}
      ${evidence(s)}
      ${diaryCard(s,focusDay)}
    </aside>
   </div>`;
}

function diaryPage(s){
  const old=s.diary.filter(d=>d.day<s.yesterday).sort((a,b)=>b.day.localeCompare(a.day));
  return `<section class="page"><div class="row spread"><h1>日常回顾</h1><a class="more" href="#today">回到对话 ${icon('arrow')}</a></div>
  <p class="hint">${personal()?(s.remember?'已开启本机保存。':'记录仅在本次会话保留，可在设置中开启本机保存。'):'示例空间 · 虚构记录'} 填齐昨天六项（基础四项 + 对话或手动补全专注与情绪），当天补记也可立即运行六题网络。</p>
  ${energyChart(s)}
  <div class="diary-grid">${diaryCard(s,s.yesterday)}${diaryCard(s,s.day)}</div>
  <section class="panel"><h3>运行六题精力估计</h3>
  <p class="hint">前一日六项齐备即可计算晚间身体精力偏低概率，仅用于活动常规版与短版排序参考。</p>
  <div class="row">${btn('forecast','估算今天','soft','','data-when="today"')}${btn('forecast','估算明天','quiet','','data-when="tomorrow"')}</div></section>
  ${s.forecast?evidence({...s,weather:null}):''}
  ${old.length?`<details class="panel"><summary>更早的记录 · ${old.length}</summary>
   ${old.map(r=>`<p>${e(r.day)} · ${r.q4?'体力 '+r.q4+' 分':'已记录部分项'} ${btn('delete','删除','text danger','',dayAttr(r.day))}</p>`).join('')}</details>`:''}</section>`;
}

async function render(){
  if(!state)return;
  const page=route();
  const hadExpandedGuide=page==='today'&&!!$('section.panel.guide');
  const prevChatTop=hadExpandedGuide?$('.chat')?.getBoundingClientRect().top:null;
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
    if(hadExpandedGuide&&!$('section.panel.guide')&&prevChatTop!=null){
      const nextChatTop=$('.chat')?.getBoundingClientRect().top;
      if(nextChatTop!=null&&nextChatTop<prevChatTop)window.scrollBy(0,nextChatTop-prevChatTop);
    }
    const feed=$('.feed');
    if(feed&&state.turns.length)feed.scrollTop=feed.scrollHeight;
    if(hadExpandedGuide&&!$('section.panel.guide')&&state.turns.length){
      const lastTurn=feed?.querySelector('.turn:last-of-type');
      if(lastTurn&&lastTurn.getBoundingClientRect().top<0)lastTurn.scrollIntoView({block:'nearest'});
    }
    if(busy)setBusy(true);
  }
}

function preferences(){
  const pending=state.preference_pending;
  const items=Object.entries(state.preferences);
  modal('跨天偏好',`<p class="hint">每项单独确认后在本机保存 30 天。可选择仅用于本机排序，或同时让 DeepSeek 在对话中作软性参考；当下意愿始终优先。</p>
    ${items.map(([k,v])=>`<div class="pref-row"><div class="row spread"><b>${e(prefLabels[v.value])}</b><div class="row">${btn('togglePrefScope',v.scope==='chat'?'改为仅本机':'允许对话参考','text','',`data-field="${k}" data-value="${v.scope==='chat'?'ranking':'chat'}"`)}${btn('removePref','删除','text danger','',`data-field="${k}"`)}</div></div><small>${v.scope==='chat'?'本机排序 + 对话参考':'仅本机排序'} · ${new Date(v.expires*1000).toLocaleDateString('zh-CN')} 到期</small></div>`).join('')}
    ${items.length?`<div class="row">${btn('skipPref','下次先不用','text')}${btn('disablePref','删除全部偏好','text danger')}</div>`:''}
    ${pending?`<div class="suggest"><b>确认保存「${e(prefLabels[pending.value])}」？</b>
      <label class="tick"><input type="checkbox" id="prefChatScope" ${pending.scope==='chat'?'checked':''}>也让 DeepSeek 在对话中参考（软性参考，当下意愿优先）</label>
      <div class="row">${btn('confirmPref','确认保存偏好','primary')}${btn('dismissPref','取消','quiet')}</div></div>`:
    `<div class="form-grid">${Object.entries(prefLabels).map(([k,v])=>btn('choose',v,'quiet','',`data-value="${k}"`)).join('')}</div>`}`);
}

function settings(){
  const s=state,mine=personal();
  modal('设置',`<h3>智能对话</h3>
    ${s.settings.online?`<p>已开启 DeepSeek · 当前保留 ${s.history_count} 轮历史。</p>${btn('revoke','撤回授权','quiet','shield')}`:
      s.remote_available?consent():btn('setup','查看配置步骤','quiet','key')}
    <hr><h3>天气</h3><p class="hint">${mine?'开启实时天气后，按所选城市中心向 Open-Meteo 查询逐时预报，不读取设备定位。':'情景天气只用于示例。'}</p>
    <div class="form-grid">${pick('source','来源',mine?{off:'关闭',live:'实时天气'}:{off:'关闭',clear:'晴天示例',rain:'雨天示例'},s.settings.source)}${pick('city','所在城市',options(s.cities),s.settings.city)}</div>
    ${mine?`<hr><h3>本机数据</h3><p class="hint">默认仅当前会话保存。开启后保存回顾与反馈到本机，不含聊天原文。</p>
    <div class="row">${btn('remember',s.remember?'关闭本机保存':'开启本机保存','quiet')}${btn('prefs','跨天偏好','quiet')}${btn('erase','清除个人数据','text danger')}</div>`:''}`,'保存天气设置',v=>change('settings',{values:v}));
}

function setup(){
  modal('配置 DeepSeek',`<ol class="steps"><li>在项目目录把 <code>config.example</code> 复制为 <code>.env</code>。</li>
    <li>在 <code>DEEPSEEK_API_KEY=</code> 后填入密钥并保存（或设置同名环境变量）。</li>
    <li>重启 <code>python3 run.py</code>，回到个人空间点击「开启对话」。</li></ol>
    <p class="hint">请勿将密钥粘贴到聊天框、截图或发给他人。</p>${btn('reload','已重启，重新检查','primary','spin')}`);
}

function openDiaryModal(day,basicOnly=false) {
  const s=state, before=s.diary.find(r=>r.day===day)||{};
  const set=basicOnly?basicFields:fields;
  modal(dateText(day)+(basicOnly?' · 基础四项':' · 编辑六项回顾'),diaryInputs(s,day,basicOnly),'保存并刷新预测',v=>{
    const values={};
    for(const k of Object.keys(set)){
      const n=Number(v[k])||null;
      if(n!==(before[k]||null))values[k]=n;
    }
    if(!Object.keys(values).length)return sheet.close();
    return change('diary_save',{day,values});
  });
}

async function send(){
  const text=$('#message')?.value.trim();
  if(text&&!busy)await change('chat',{text},'today');
}
const clearTip='此操作将清除当前对话、计划和待确认反馈，已记录的回顾保留。';

async function act(b) {
  const {do:op,day,field,value,name,when,id}=b.dataset;
  if(op==='close')return sheet.close();
  if(op==='reload')return load(state?.space);
  if(!state||busy&&!['stop','space','new','settings','revoke','erase'].includes(op))return;
  const s=state,base_id=s.current?.id;
  const pref=async(action,data={})=>{
    await change('preference',{action,...data});
    if(state!==s&&['choose','delete','confirm','dismiss','scope'].includes(action))preferences();
  };
  switch(op){
    case 'settings':return settings();
    case 'setup':return setup();
    case 'space':{
      const go=()=>{history.replaceState(null,'','#today');return load(personal()?'demo':'personal');};
      if(s.settings.online||s.current||s.turns.length||typed)
        return confirmAction('要切换空间吗？',clearTip+' 返回后可重新开启对话。','切换空间',go);
      return go();
    }
    case 'showConsent':return modal('在示例空间开启对话',consent());
    case 'start':return change('consent',{enabled:true},'today');
    case 'fillSample':{
      typed=sampleChat(s);
      const box=$('#message');
      if(box){box.value=typed;box.focus();}
      return;
    }
    case 'new':
      if(s.current||typed)return confirmAction('开始新对话？',clearTip,'开始新对话',()=>change('new'));
      return change('new');
    case 'revoke':return confirmAction('撤回对话授权？',clearTip+' 已发出的内容无法撤回。','撤回授权',()=>change('consent',{enabled:false}));
    case 'stop':case 'retry':return change(op);
    case 'example':return change(op,{name});
    case 'erase':return confirmAction('清除个人数据？','清除对话、安排、回顾、偏好和反馈。此操作无法撤销。','确认清除',()=>change('erase',{confirmed:true}));
    case 'remember':return confirmAction(s.remember?'关闭本机保存？':'开启本机保存？',s.remember?'删除本机保存的回顾和反馈，当前会话仍保留。':'回顾和反馈将保存在这台设备，请勿在公用设备开启。','确认',()=>change('remember',{enabled:!s.remember}));
    case 'prefs':return preferences();
    case 'choose':return pref('choose',{field:['short','long'].includes(value)?'length':'company',value});
    case 'confirmPref':return pref('confirm',{confirmed:true,scope:$('#prefChatScope')?.checked?'chat':'ranking'});
    case 'togglePrefScope':return pref('scope',{field,scope:value});
    case 'dismissPref':return pref('dismiss');
    case 'removePref':return pref('delete',{field});
    case 'disablePref':return pref('disable');
    case 'skipPref':return pref('pause');
    case 'viewPlan':case 'viewDiary':{
      const card=$(op==='viewPlan'?'[data-plan]':'[data-diary]');
      if(card){card.tabIndex=-1;card.focus({preventScroll:true});card.scrollIntoView({block:'start'});}
      return;
    }
    case 'quickBasic':return openDiaryModal(day||s.yesterday,true);
    case 'editDiary':return openDiaryModal(day||s.yesterday,false);
    case 'undoDiary':return change('diary_undo',{...(id?{id}:{}),...(day?{day}:{})});
    case 'delete':return confirmAction('清除 '+day+' 的回顾？','将清除该日记录并刷新预测。','确认清除',()=>change('delete',{day,confirmed:true}));
    case 'forecast':return change('forecast',{values:{target_day:when}});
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
  if(event.target.id==='message'&&event.key==='Enter'&&!event.shiftKey){
    if(event.isComposing||event.keyCode===229)return;
    event.preventDefault();send();
  }
});
window.addEventListener('hashchange',()=>{sheet.close();render();});
load();
