// Only constant markup enters templates directly. All user, model and tool values are escaped.
export const e = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Allow only emphasis, after escaping. Never interpret links, tags or attributes.
const emphasis = value => e(value).replace(/\*\*([^*\n]+?)\*\*/g,'<strong>$1</strong>');
const paths = {
  chat:'M20 15a3 3 0 0 1-3 3H9l-5 3V6a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3z M8 9h8m-8 4h5',
  calendar:'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2 M8 3v4m8-4v4M3 10h18 M8 15h3m3 0h2',
  diary:'M6 21h13V3H6a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3zm13-5H6a3 3 0 0 0-3 3M8 8h6m-6 4h4',
  bars:'M3 3v18h18M8 16v-4m5 4V5m5 11V9', plus:'M12 5v14M5 12h14',
  settings:'M3 7h4m4 0h10M3 17h10m4 0h4M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0m6 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  arrow:'M4 12h16m-7-7 7 7-7 7',up:'M12 20V4m-7 7 7-7 7 7', edit:'m4 15-1 6 6-1L21 8l-5-5zM13 6l5 5', close:'M6 6l12 12M6 18 18 6',
  undo:'M9 5l-6 6 6 6M3 11h12a6 6 0 0 1 6 6v2', play:'M5 3l15 9-15 9z',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2', check:'M4 13l5 5L20 6',
  key:'M14 14a6 6 0 1 0-4-4l-7 7v4h4v-3h3v-2zM16 8h.1',
  spin:'M20 12a8 8 0 1 1-8-8M17 5l4-1-1 4', stop:'M6 6h12v12H6z',
  cloud:'M6 18a4 4 0 0 1 0-8 6 6 0 0 1 11-1 4.5 4.5 0 1 1 1 9z',
  shield:'M12 2 3 6v5q0 8 9 11 9-3 9-11V6zM8 12l3 3 5-6'
};
export function icon(name) {
  return `<svg aria-hidden="true" class="icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
}
export const btn=(op,label,style='quiet',glyph='',data='')=>`<button type="button" data-do="${op}" class="${style}" ${data}>${glyph?icon(glyph):''}${e(label)}</button>`;
const pct=n=>(n*100).toFixed(1)+'%';
const when=(state,d)=>d===state.day?'今天':d>state.day?'明天':'昨天';
export const basicFields={q4:'身体精力',q2:'睡眠质量',q6_7:'身体活动',q6_6:'社交活动'};
export const dialogueFields={q3:'专注程度',q5:'情绪精力'};
export const fields={q4:'身体精力',q2:'睡眠质量',q3:'专注程度',q5:'情绪精力',q6_7:'身体活动',q6_6:'社交活动'};
const bins=['0 分钟','1–59 分钟','1 至不足 2 小时','2 至不足 4 小时','4–8 小时','超过 8 小时'];
function scale(k,v) {return v?(k.startsWith('q6_')?bins[v-1]:v+' 分'):'未填';}
export const dateText=day=>new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long',timeZone:'UTC'}).format(new Date(day+'T00:00:00Z'));
export const shift=(day,n)=>new Date(Date.parse(day+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
const dayAttr=day=>`data-day="${e(day)}"`;
const labels={forecast:'六项预测',forecast_energy:'精力预测',get_weather:'城市天气',plan_activity:'活动排程',preview_change:'假设试算',update_diary:'更新回顾',propose_feedback:'反馈建议',arrange:'表单排程',trial:'假设试算',propose:'反馈',variant:'调整时长'};
const errors={off:'该项未启用',auth:'密钥未通过验证，请检查服务端配置。',balance:'服务余额不足。',rate:'请求过于频繁，请稍后再试。',network:'暂时连不上 DeepSeek，已完成的操作仍显示在卡片上。',empty:'服务没有返回内容。',malformed:'服务返回的格式无法处理。',incomplete:'回答未能完整生成。',request:'模型服务未接受本次请求。',limit:'本轮已达到调用上限。',inconsistent:'回复出现格式异常，请重试或以卡片为准。',safety:'已暂停发送和排程。如有紧急身体不适或危险，请立即联系身边可信任的人或寻求专业医疗与紧急帮助。',not_sent:'按你的要求，这条消息没有发送。',blocked:'这条消息没有发送。请移除凭据或受限请求后再试。'};
const status={ok:'已完成',needs_tool:'需前置结果',invalid:'未执行',infeasible:'无法排下',unavailable:'暂不可用',off:'已关闭',incomplete:'前一天六项未齐',already_reviewed:'目标日已有体力回顾'};
const triggers={model:'智能体主动调用',auto:'补齐后自动计算',cached:'复用已有结果'};

function beijingClock() {
  try {
    const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(new Date()).map(x=>[x.type,x.value]));
    return {day:`${parts.year}-${parts.month}-${parts.day}`,hm:`${parts.hour==='24'?'00':parts.hour}:${parts.minute}`};
  } catch {return null;}
}

export function sampleChat(s) {
  let now=s?.now||'10:00';
  if(s?.space==='personal'){
    const bj=beijingClock();
    if(bj&&bj.day===s.day)now=bj.hm;
  }
  if(now<'16:30')return '昨天赶报告，一页得来回看好几遍，心情也一直很低落。今天下午五点到六点想读会儿书，给我留十分钟。';
  if(now<'20:30')return '昨天赶报告，一页得来回看好几遍，心情也一直很低落。今天晚上九点到十点想读会儿书，给我留十分钟。';
  return '昨天赶报告，一页得来回看好几遍，心情也一直很低落。帮我看看今天晚间的低精力估计是多少，主要受哪一项影响？';
}

function detail(row) {
  const s=row.summary||{};
  const result=[];
  if(s.first)result.push('首选 '+(s.first.title||'自选活动')+' · '+s.first.duration+' 分钟，'+s.first.return_at+' 返回');
  if(s.backup)result.push('备选 '+(s.backup.title||'自选活动')+' · '+s.backup.duration+' 分钟，'+s.backup.return_at+' 返回');
  if(s.probability!=null)result.push('晚间身体精力偏低概率 '+pct(s.probability)+'，参考线 '+pct(s.threshold)+(s.trigger&&triggers[s.trigger]?' · '+triggers[s.trigger]:''));
  if(s.forecast?.status==='ok'){
    const prefix=row.tool==='update_diary'?'触发 F6 自动计算 ':'引用本次 F6 预测 ';
    result.push(prefix+pct(s.forecast.probability)+'（参考线 '+pct(s.forecast.threshold)+'）');
  }
  if(s.max_rain_pct!=null)result.push(s.temp_min+' 至 '+s.temp_max+' °C，最高降水概率 '+s.max_rain_pct+'%');
  if(s.filled_count!=null)result.push('已齐 '+s.filled_count+'/6 项'+(s.summary?' · '+s.summary:''));
  if(s.label)result.push(s.label+(s.can_apply?' · 可以确认应用':' · 仅供试算'));
  if(s.confirmed===false)result.push('等待你确认');
  if(s.required?.length)result.push('还需 '+s.required.map(x=>labels[x.tool]||x.tool).join('、'));
  if(s.reason&&reasons[s.reason])result.push(reasons[s.reason]);
  if(row.params)result.push('参数　'+JSON.stringify(row.params));
  return result.map(x=>'<small>'+e(x)+'</small>').join('');
}

function trailSteps(t) {
  if(!t.trace?.length||t.private)return [];
  const steps=[];
  for(const row of t.trace){
    const s=row.summary||{};
    if(row.tool==='update_diary'&&row.ok){
      steps.push(`更新回顾 ${s.filled_count ?? '?'}/6`);
      if(s.forecast?.status==='ok')steps.push(`F6 自动计算 ${pct(s.forecast.probability)}`);
    }else if(row.tool==='forecast_energy'&&row.ok&&s.probability!=null){
      steps.push(`${row.cached?'复用 F6':'调用 F6'} ${pct(s.probability)}`);
    }else if(row.tool==='get_weather'){
      if(row.ok&&s.temp_min!=null){
        const temp=s.temp_min===s.temp_max?`${s.temp_min}°C`:`${s.temp_min}–${s.temp_max}°C`;
        steps.push(`${row.cached?'复用天气':s.source==='open-meteo'?'实时天气':'情景天气'} ${temp}`);
      }else if(row.status==='unavailable'){
        steps.push('天气暂不可用');
      }
    }else if(row.tool==='plan_activity'){
      if(row.committed||(row.ok&&!s.tentative)){
        if(s.first)steps.push(`${s.first.title||'安排'} ${s.first.duration} 分钟`);
        else if(s.state==='removed')steps.push('撤销安排');
      }else if(row.status==='infeasible'){
        steps.push('时段冲突');
      }
    }else if(row.tool==='preview_change'&&row.ok&&s.label){
      steps.push(`试算 · ${s.label}`);
    }else if(row.tool==='propose_feedback'&&row.ok){
      steps.push('生成反馈卡');
    }
  }
  return steps;
}

export function trace(t) {
  if(!t.trace.length&&!t.requests.length)return '';
  const n=t.requests.length;
  const steps=trailSteps(t);
  const summaryHtml=steps.length
    ?`<span class="trail">${steps.map(x=>`<span class="step">${e(x)}</span>`).join('<span class="sep" aria-hidden="true">→</span>')}</span><span class="meta-time">${(t.ms/1000).toFixed(2)} 秒</span>`
    :`${n?`模型 ${n} 次`:'表单操作'} · ${t.trace.length?`工具调用 ${t.trace.length} 次`:'直接回答'} · ${(t.ms/1000).toFixed(2)} 秒`;
  return `<details class="trace"><summary>${summaryHtml}</summary>
    <small>${e(t.at)} · ${e(t.id)} · 模型 ${n} 次 · 工具调用 ${t.trace.length} 次</small>
    ${t.trace.map(row=>`<div><b>${e(labels[row.tool]||row.tool)}</b> · ${e(status[row.status]||row.status)} · ${Math.round(row.ms)} ms
     <small>${row.committed?'已生效':row.cached?'复用':row.summary?.tentative?'暂定':row.executed?'执行':'未执行'}${row.delivered?' · 结果已回传':''}${row.summary?.source?' · '+e(row.summary.source):''}${row.summary?.changed_by_forecast?' · 预测改变排序':''} ${e(row.summary?.error)}</small>${detail(row)}</div>`).join('')}
    ${t.requests.map(r=>`<small>第 ${r.step} 次模型请求 · ${r.ok?'完成':e(errors[r.error]||r.error)} · ${Math.round(r.ms)} ms</small>`).join('')}
    ${n?`<small>上下文提供近期对话 ${t.context_pairs||0} 轮</small>`:''}</details>`;
}

export function diaryBar(change) {
  if(!change||!change.summary)return '';
  if(change.undone)return `<div class="diary-bar undone"><span>已撤回 · ${e(change.summary)}</span></div>`;
  return `<div class="diary-bar"><span>${e(change.summary)}</span><div class="row">${btn('editDiary','修改','text','',dayAttr(change.day))}${btn('undoDiary','撤回','text','',`data-id="${e(change.id)}" ${dayAttr(change.day)}`)}</div></div>`;
}

export function turnCard(t) {
  const answer=t.reply;
  return `<article class="turn">
    ${t.question?`<p class="me">${e(t.question)}</p>`:''}
    <div class="answer">${t.engine==='deepseek'?'<img src="/icon.svg" alt="课间" width="25" height="25">':icon(t.engine==='form'?'calendar':'shield')}
      <div>${t.engine==='form'?`<b>${e(labels[t.command]||t.command)}</b>`:''}${answer?`<p>${t.engine==='deepseek'?emphasis(answer):e(answer)}</p>`:''}
        ${t.diary_change?diaryBar(t.diary_change):''}
        ${t.private?'<small>仅本次显示，不写入回顾与后续对话历史。</small>':''}
        ${t.status!=='ok'?`<p class="warning">${e(errors[t.status]||'本轮未完成，请稍后再试。')}</p>`:''}${trace(t)}</div>
    </div></article>`;
}

export function consent() {
  return `<p class="hint">开启后会将对话发给 DeepSeek，可能产生费用。聊天可更新回顾，你随时能改或撤回。</p>
    <div class="row">${btn('start','开启对话','primary','chat')}</div>
    <details class="more-info"><summary>查看数据范围与说明</summary><small>开启后发送本轮消息、最近最多 32 对对话（约 14,000 字符）、当前计划与工具结果；若你在跨天偏好中选择允许对话参考，也会附带所选偏好。可随时在设置中撤回授权。</small></details>`;
}

export function guideCard(s) {
  if(s.space!=='personal')return '';
  const y=s.diary_yesterday||{};
  const step1=s.settings.online;
  const step2=!!y.basic_complete;
  const step3=!!y.complete;
  if(step1&&step2&&step3)return '';
  const steps=[
    {
      done:step1,
      title:'1. 开启智能对话',
      hint:s.remote_available?'开启后会将对话发给 DeepSeek，可能产生费用。聊天可更新回顾，你随时能改或撤回。':'请先把 DeepSeek 密钥写进本机 .env 后重启服务。',
      action:step1?'':(s.remote_available?btn('start','开启对话','primary','chat'):btn('setup','查看配置步骤','primary','key')),
    },
    {
      done:step2,
      title:'2. 填昨天的四项基础记录',
      hint:'身体精力、睡眠质量、身体活动时长、社交时长，点一下就能填完，也可以直接聊。',
      action:step2?'':btn('quickBasic','快速填四项','soft','edit',dayAttr(s.yesterday)),
    },
    {
      done:step3,
      title:'3. 聊聊昨天，自动补齐专注与情绪',
      hint:'直接聊聊昨天的感受和今天想做的事，助手自动估计专注与情绪并触发六题网络预测。',
      action:step3||!step1?'':btn('fillSample','填入示例话术','quiet','chat'),
    },
  ];
  const doneCount=steps.filter(x=>x.done).length;
  const body=`<ol class="guide-steps">${steps.map(item=>`<li class="${item.done?'done':''}">
      <div class="guide-text"><b>${item.done?icon('check'):''}${e(item.title)}</b><small>${item.done?'已完成':e(item.hint)}</small></div>
      ${item.action}
    </li>`).join('')}</ol>
    ${!step1&&s.remote_available?'<details class="more-info"><summary>隐私与授权说明</summary><small>发送本轮消息、最多 32 对历史对话（约 14,000 字符）、当前状态及获准用于对话的跨天偏好给 DeepSeek；敏感标识自动过滤，随时可在设置撤回。跨夜保留记录可在设置中开启本机保存。</small></details>':''}`;
  if(step1&&s.turns?.length){
    return `<details class="panel guide compact" aria-label="开始前三步"><summary class="guide-summary"><span><b>开始前三步</b> · ${doneCount}/3 已完成</span><small>点击展开补填昨日记录</small></summary>${body}</details>`;
  }
  return `<section class="panel guide" aria-label="开始前三步">
    <div class="row spread"><h2>开始前三步</h2><span class="tag">${doneCount}/3 已完成</span></div>${body}
  </section>`;
}

export function welcome(s) {
  if(s.space==='demo')return `<div class="intro compact"><span class="eyebrow">示例空间 · 虚构数据</span><h1>试试不同的空档</h1><p>选择示例就能查看六题网络与排程的联动效果。这里使用固定日期和情景天气。</p></div>`;
  if(s.settings.online)return `<div class="intro compact"><img src="/icon.svg" alt="" width="42" height="42"><h1>今天想聊点什么？</h1><p>可以先聊聊昨天或今天的状态，也可以直接告诉我哪段时间有空。</p></div>`;
  return '';
}

export function diaryCard(s,day) {
  const info=day===s.yesterday?s.diary_yesterday:day===s.day?s.diary_today:null;
  const saved=s.diary.find(r=>r.day===day)||{};
  const a=info?.answers||saved;
  const origins=info?.origins||s.origins?.[day]||{};
  const n=Object.keys(fields).filter(k=>a[k]).length;
  const attr=dayAttr(day);
  const renderRow=([k,label],isDialogue)=>{
    const val=a[k];
    const src=origins[k];
    const badge=val?(src==='dialogue'?'<span class="pill">对话估计</span>':src==='explicit'?'<small>对话告知</small>':''):`<small>${isDialogue?'待对话自动补全（也可手动填）':'待填写'}</small>`;
    return `<li><div class="row spread"><span>${e(label)}</span><b class="${!val?'muted':''}">${e(scale(k,val))}</b></div>${badge}</li>`;
  };
  const hasChange=s.last_diary_change&&s.last_diary_change.day===day;
  return `<section class="panel diary" data-diary="${e(day)}">
    <div class="row spread"><h3>${e(when(s,day))}的状态</h3><span class="tag ${n===6?'green':''}">${n}/6 ${n===6?'已齐 · 可预测':'待补全'}</span></div>
    <p class="hint">${e(day)} · 基础四项点选速填，专注与情绪聊完自动补齐，六项齐备即可运行六题网络。</p>
    <div class="group-title">基础四项</div>
    <ul class="answers">${Object.entries(basicFields).map(x=>renderRow(x,false)).join('')}</ul>
    <div class="group-title">对话补全两项</div>
    <ul class="answers">${Object.entries(dialogueFields).map(x=>renderRow(x,true)).join('')}</ul>
    <div class="row">
      ${btn('quickBasic',n===0?'填写基础四项':'修改四项','quiet','edit',attr)}
      ${btn('editDiary','编辑全部六项','text','',attr)}
      ${hasChange?btn('undoDiary','撤回上次修改','text','undo',`data-id="${e(s.last_diary_change.id)}" ${attr}`):''}
    </div>
    ${n>0?btn('delete','清除这一天','text danger','',attr):''}
  </section>`;
}

export function energyChart(s) {
  const days=Array.from({length:14},(_,i)=>shift(s.day,i-13));
  const byDay=Object.fromEntries((s.diary||[]).map(r=>[r.day,r]));
  const filled=days.filter(d=>byDay[d]?.q4).length;
  return `<section class="panel chart-panel" aria-label="近 14 天身体精力趋势">
    <div class="row spread"><h3>近 14 天身体精力</h3><span class="hint">1–5 分 · 已记 ${filled} 天</span></div>
    ${filled?`<div class="energy-bars">${days.map(d=>{
      const q4=byDay[d]?.q4;
      const pctH=q4?q4*20:0;
      const cls=q4?(q4<=2?'bar-fill low':'bar-fill'):'bar-fill empty';
      return `<div class="bar-col" title="${e(d)} ${q4?q4+' 分':'未填'}">
        <span class="bar-val">${q4||'–'}</span>
        <div class="bar-track"><span class="${cls}" style="height:${pctH}%"></span></div>
        <span class="bar-day">${e(d.slice(8))}</span>
      </div>`;
    }).join('')}</div>
    <small>橙色为 1–2 分（偏低），蓝色为 3–5 分，空白为未填身体精力。仅展示实填记录，不插值。</small>`
    :'<p class="hint">还没有身体精力记录。填完昨天或今天的基础四项后，这里会显示近 14 天的趋势变化。</p>'}
  </section>`;
}

const causes={user_preference:'按你的时长选择',current_feeling:'优先参考此刻感受',saved_review:'参考今日回顾',f6_forecast:'六题精力预测优先了短版',standard:'按常规顺序',undo:'已恢复上一版'};
const reasons={done:'顺利完成',tired:'太累了',conflict:'临时有事',dislike:'不喜欢',venue:'场地不可用',other:'其他原因'};
const timeline=lines=>`<ol class="lines">${(lines||[]).map(x=>`<li><time>${e(x.start)} – ${e(x.end)}</time> ${e(x.label)}</li>`).join('')}</ol>`;
function activity(x,secondary=false) {
  if(!x)return '';
  return `<div class="activity ${secondary?'alt':''}"><span class="eyebrow">${secondary?'备选':'首选'}</span>
    <h3>${e(x.title)}</h3><p>活动 ${x.duration} 分钟 · ${e(x.return_at)} 返回</p>
    <details><summary>共 ${x.total} 分钟 · 查看往返与准备</summary>
    ${timeline(x.timeline)}${(x.conditions||[]).map(text=>`<small>${e(text)}</small>`).join('')}
    ${x.estimated?.length?'<small>未指定的用时为估算，可按实际情况调整。</small>':''}</details></div>`;
}
const version=v=>`${e(v.window.join('–'))} · ${e(v.duration??'—')} 分钟 · ${e(v.return_at??'—')} 返回`;
const previewLine=v=>v.title?`${e(v.title)} · ${v.duration} 分钟 · ${v.return_at} 返回${v.backup?`，备选 ${e(v.backup.title)} · ${e(v.backup.return_at)} 返回`:''}<br>截止 ${e(v.end)}${v.buffer?`，预留 ${e(v.buffer)} 分钟，${e(v.finish_by)} 前结束活动`:''}`:'这次条件下无法排入活动';

export function ephemeralPlanCard(s) {
  const ep=s.ephemeral_plan;
  if(!ep?.plan)return '';
  const p=ep.plan;
  return `<section class="panel plan ephemeral" data-ephemeral-plan>
    <div class="row spread"><h3>${e(when(s,ep.day))}的临时建议</h3><span class="tag">仅本次建议 · 刷新不保留</span></div>
    <p class="slot">${icon('clock')} ${e(p.start)} – ${e(p.end)} · 预留 ${p.buffer||0} 分钟</p>
    ${activity(p.first)}${activity(p.backup,true)}
    <small>按拒记要求，这条建议不保存也不影响原有正式计划。</small>
  </section>`;
}

export function planCard(s) {
  const r=s.current,p=r?.plan,v=s.preview,f=s.feedback_card,b=s.pending?.plan;
  return `${ephemeralPlanCard(s)}${b?`<section class="panel"><h3>这个时段排不下</h3><p class="hint">${e(b.start)} – ${e(b.end)} · ${e(b.agenda?.issue||b.excluded?.[0]?.reason||'请检查时段和所需时间')}。${r?'原计划仍保留。':''}</p>${btn('arrange','更改条件','quiet','edit')}</section>`:''}
   ${r?`<section class="panel plan" data-plan="${e(r.id)}">
    <div class="row spread"><h3>${e(when(s,r.day))}的安排</h3>${s.can_undo?btn('undo','撤销','text','undo'):'<span class="tag green">已生效</span>'}</div>
    <p class="slot">${icon('clock')} ${e(p.start)} – ${e(p.end)} · 预留 ${p.buffer||0} 分钟</p>
    ${s.plan_forecast_stale?(s.forecast?.status==='ok'&&s.forecast.day===r.day?'<p class="stale-note">预测已更新，原计划暂未调整。如需按新状态重排，在对话里说「按这个重新帮我排」即可。</p>':r.day===s.day&&s.diary_today?.answers?.q4?'<p class="stale-note">今天已有本人体力自评，不再重复预测；原计划已按当时依据保留。</p>':'<p class="stale-note">昨天的记录尚未填齐，暂时没有新预测。原计划已按当时依据保留。</p>'):''}
    ${r.last_change?`<details open class="diff"><summary>${e(causes[r.cause]||'安排有变化')}</summary><small>之前　${version(r.last_change.before)}</small><small>现在　${version(r.last_change.after)}</small></details>`:''}
    ${activity(p.first)}${activity(p.backup,true)}
    ${p.agenda?.segments?.length?`<details><summary>整段时间线</summary>${timeline(p.agenda.segments)}</details>`:''}
    ${p.excluded?.length?`<details><summary>未选的活动</summary>${p.excluded.map(x=>`<small>${e(x.title)} · ${e(x.reason)}</small>`).join('')}</details>`:''}
    <p class="hint">${e(causes[r.cause]||'根据时段和要求安排')}${r.forecast_used&&!r.changed_by_forecast?'，精力预测未改变常规排序':''}。</p>
    <div class="row"><div class="seg">${btn('short','短版','quiet')}${btn('long','常规版','quiet')}</div>${btn('trial','试算','soft')}${btn('propose','反馈','quiet')}</div>
   </section>`:!b&&!s.ephemeral_plan?`<section class="panel add"><div class="row spread"><h3>当前安排</h3>${icon('calendar')}</div><p class="hint">${s.outdated?'原计划的天气依据已过期，请重新安排。':'还没有安排。在对话里说说空档和想做的事，或用表单直接排。'}</p>${btn('arrange','用表单安排','quiet','plus')}</section>`:''}
    ${v?`<section class="panel" data-preview><span class="tag">试算 · 未采用</span><h3>${e(v.label)}</h3><p>原来　${previewLine(v.before)}</p><p>假设　${previewLine(v.after)}</p><small>可用时长变化 ${e(v.available_delta)} 分钟。${e(v.note)}</small>${v.can_apply?btn('apply','确认应用这个变化','primary','check'):''}</section>`:''}
    ${f?`<section class="panel" data-feedback><h3>要记录这次反馈吗？</h3><p>${f.choice==='backup'?'备选':'首选'} · ${e(f.title)} · ${e(reasons[f.reason])}</p>${btn('feedback','确认记录反馈','primary','check')}</section>`:''}`;
}

function sensCell(val,p0,thr) {
  if(val==null)return '<span class="muted">—</span>';
  const diff=(val-p0)*100;
  const cross=(val>=thr)!==(p0>=thr);
  const sign=diff>=0?'+':'';
  return `${pct(val)} <span class="delta ${diff<0?'down':'up'}">${sign}${diff.toFixed(2)}pp${cross?' · 跨线':''}</span>`;
}

export function evidence(s){
  const f=s.forecast,w=s.weather;
  const a=f?.status==='ok';
  const tags=[];
  if(f?.retrospective)tags.push('今日补记');
  if(f?.dialogue_fields?.length)tags.push('含对话估计');
  let relation='，仅用于排序参考';
  if(a){
    const matched=s.current&&s.current.day===f.day&&!s.plan_forecast_stale&&s.current.energy?.id===f.id;
    if(matched){
      relation=s.current.changed_by_forecast?'，本次已优先短版':(s.current.forecast_used?'，已参考，未改变本次排序':'，仅用于排序参考');
    }else if(s.current&&s.current.day===f.day&&s.plan_forecast_stale){
      relation='，预测已更新，原计划暂未调整';
    }
  }
  const probPct=a?Math.min(100,Math.max(0,f.probability*100)):0;
  const thrPct=a?Math.min(100,Math.max(0,f.threshold*100)):40;
  return `${f?`<section class="panel" data-forecast><div class="row spread"><h3>晚间体力偏低估计</h3><span class="tag">${e(f.day)}</span></div>
    ${a?`<div class="figure">${pct(f.probability)}</div>
    <div class="prob-meter" role="img" aria-label="低精力估计 ${pct(f.probability)}，参考线 ${pct(f.threshold)}">
      <div class="prob-fill ${f.short_first?'high':''}" style="width:${probPct.toFixed(1)}%"></div>
      <div class="prob-mark" style="left:${thrPct.toFixed(1)}%" title="短版参考线 ${pct(f.threshold)}"></div>
    </div>
    <div class="row spread prob-scale"><small>0%</small><small>参考线 ${pct(f.threshold)}</small><small>100%</small></div>
    <p class="hint">六题网络 F6 · ${f.short_first?'达到':'低于'} ${pct(f.threshold)} 短版参考线${relation}。</p>
    ${tags.length?`<div class="row">${tags.map(t=>`<span class="pill">${e(t)}</span>`).join('')}</div>`:''}
    <details><summary>模型依据与单项敏感度</summary><small>输入：前一日六项 + 较早 ${f.observations} 天个人体力参照。固定其他项不变，单项变动一档时的预测变化如下（反映模型敏感度，非因果）：</small>
    ${Object.entries(f.sensitivity||{}).map(([k,v])=>`<small class="sens-row"><b>${fields[k]}</b>${f.inputs?.[k]?` (${e(scale(k,f.inputs[k]))})`:''}　↓ ${sensCell(v.lower,f.probability,f.threshold)}　｜　↑ ${sensCell(v.higher,f.probability,f.threshold)}</small>`).join('')}</details>`:
    `<p class="hint">${e(status[f.status]||'资料尚未齐备')}，暂未运行预测，仍可直接安排活动。</p>`}</section>`:''}
    ${w?`<section class="panel"><div class="row spread"><h3>${e(w.city)}天气</h3><span class="tag">${w.source==='scenario'?'情景示例':w.ok?'Open-Meteo':'未获取'}</span></div>
    <p class="hint">${e(w.day)} · ${e(w.start)} – ${e(w.end)}</p>${w.ok?(w.hours||[]).map(x=>`<small>${e(x.time)}　${e(x.temp)} °C　降雨概率 ${e(x.rain)}%</small>`).join(''):'<small>未获取该时段天气，出发前请自行核实。</small>'}</section>`:''}`;
}

export const examples={reading:'阅读与精力',walk:'散步与往返',study:'一个人自习',partial:'缺项示例',empty:'没有日记',rain:'下雨换室内',pool:'游泳与准备',agenda:'组会和报告'};

export function study(h) {
  const models=[['rule28','个人基线'],['light','一题网络 · 历史'],['full','六题网络 F6']];
  const delta=h.deltas.full_vs_light;
  return `<section class="study page">
  <span class="eyebrow">冻结终评 · 历史汇总</span><h1>六题网络学到了什么？</h1>
  <p>用前一天的六项记录和更早的体力统计，估计次日晚间全天身体精力评分为 1 或 2 的概率，并在合适活动中辅助常规版与短版排序。</p>
  <section class="panel"><h2>同一批 ${h.models.full.people} 人 · ${h.complete_pairs.toLocaleString()} 对相邻日期</h2>
  <div class="metrics"><b>方法</b><b>个人内 AUC</b><b>Brier</b><b>准确率</b>
  ${models.map(([key,title])=>{const m=h.models[key];return `<span>${title}</span><strong>${m.within_auc.toFixed(4)}</strong><span>${m.brier.toFixed(4)}</span><span>${pct(m.accuracy)}</span>`;}).join('')}</div>
  <p>个人内 AUC 衡量同一个人的高低风险日能否分开，越高越好（${h.models.full.auc_students} 人参与）。Brier 衡量概率误差，越低越好。</p>
  <p class="hint">六题相对一题的个人内 AUC 差值为 +${delta.auc_gain.toFixed(4)}（95% 区间 ${delta.auc_lo.toFixed(4)} 至 ${delta.auc_hi.toFixed(4)}）。预测只作排序辅助，不替代本人当下感受。</p></section>
  <section class="panel"><h2>模型与在线协作说明</h2>
  <p>23 维输入（前一日六项 + 历史体力统计与个人参照）经 16→8 隐藏层三模型集成与温度校准。权重完全冻结，仅在本机前向推断。</p>
  <p>在线使用时支持基础四项速填 + 对话补齐专注与情绪，也支持当天补填昨日记录立即体验预测；离线终评则严格按前一日事前记录独立评估。</p></section></section>`;
}

export const pick=(name,label,items,current='')=>`<label>${e(label)}<select name="${e(name)}">${Object.entries(items).map(([k,v])=>`<option value="${e(k)}" ${String(k)===String(current)?'selected':''}>${e(v)}</option>`).join('')}</select></label>`;
const input=(name,label,type='number',attrs='')=>`<label>${e(label)}<input name="${e(name)}" type="${type}" ${attrs}></label>`;
export const tick=(name,label,on=false)=>`<label class="tick"><input type="checkbox" name="${name}" ${on?'checked':''}>${e(label)}</label>`;
export const options=a=>Object.fromEntries(a.map(x=>[x,x]));

export function diaryInputs(s,day,basicOnly=false) {
  const saved=s.diary.find(r=>r.day===day)||{};
  const set=basicOnly?basicFields:fields;
  const tip=basicOnly
    ?'先填四项基础记录，保存后立即生效；专注与情绪在聊天中自动补齐（也可切到全部六项手动微调）。'
    :'1 分最低，5 分最高；活动和社交选全天总量。保存后立即更新并自动刷新预测。';
  return `<p class="hint">${tip}</p>${Object.keys(set).map(k=>{
    const values=k.startsWith('q6_')?bins:['1 分','2 分','3 分','4 分','5 分'];
    const opts=['暂不填',...values];
    return pick(k,set[k],Object.fromEntries(opts.map((v,i)=>[i,v])),saved[k]||0);
  }).join('')}`;
}

const activities={auto:'帮我选择',read:'阅读',walk:'散步',study:'自习',review:'复习',rest:'休息',pause:'小憩',stretch:'舒展',music:'听歌',run:'跑步',cycle:'骑行',basketball:'篮球',badminton:'羽毛球',gym:'健身',swim:'游泳',meal:'吃饭',coffee:'咖啡',chat:'聊天',custom:'自定义活动'};
const mins=(k,label,min=0)=>input(k,label,'number',`min="${min}" max="720" inputmode="numeric" placeholder="分钟"`);
const clock=(k,label,value='')=>input(k,label,'time',value?`value="${value}" required`:'');
function costs(prefix=''){
  return `<div class="form-grid">${mins(prefix+'duration','活动净时长',1)}${mins(prefix+'travel','往返合计') }${mins(prefix+'prep','准备合计')}${mins(prefix+'shorter','可接受的短版',1)}</div>
   <p class="hint">留空按常规估算。需分开填写时，请给出下面两段的时间。</p>
   <div class="form-grid">${mins(prefix+'outbound','去程')}${mins(prefix+'inbound','返程')}${mins(prefix+'before','事前准备')}${mins(prefix+'after','事后整理')}</div>`;
}
export function arrangeInputs(s){
  const p=s.current?.plan;
  const {auto,custom,...alts}=activities;
  return `<div class="form-grid">${pick('day','哪一天',{today:'今天',tomorrow:'明天'},s.current?.day>s.day||(!p&&s.now>='17:00')?'tomorrow':'today')}${pick('activity','想做什么',activities)}
  ${clock('start','开始',p?.start||'17:00')}${clock('end','最晚返回',p?.end||'18:00')}</div>
  <div id="custom" hidden>${input('custom_title','活动名称 · 请勿填个人信息','text','maxlength="24"')}</div>
  <details><summary>时长、往返和准备</summary>${mins('buffer','最后预留')}${costs()}</details>
  <details><summary>备选活动与单独用时</summary>${pick('alternative','备选',{'':'由系统选择',...alts})}${costs('alt_')}${tick('no_backup','不要备选')}</details>
  <details><summary>固定事项与必做任务</summary>
  <div id="blocks">${block(s,0)}</div>${btn('addBlock','增加固定事项','text','plus')}
  ${pick('order','活动相对固定事项',{'':'不限',before:'在之前',after:'在之后'})}
  <div class="form-grid">${pick('task','必做任务',{'':'无',...options(s.tasks)})}${mins('taskMinutes','需要时间',1)}</div>
  ${tick('taskBefore','先做任务再开始活动')}</details>
  <details><summary>结伴、地点与偏好</summary><div class="form-grid">${pick('company','结伴',{any:'都可以',solo:'独处',together:'一起'})}
  ${pick('place','地点',{any:'不限',inside:'室内',outside:'倾向室外',outside_only:'限室外'})}
  ${pick('feeling','此刻状态',{unknown:'未说明',tired:'有点累',good:'有精神'})}
  ${pick('preference','时长偏好',{auto:'不限',short:'短版',long:'常规版'})}
  ${pick('pool','泳池开放',{unknown:'未核实',open:'已开放',closed:'已关闭'})}</div>${tick('exclusive','只安排指定活动')}</details>
  ${tick('skip_forecast','本次不用精力预测')}${s.settings.source!=='off'?tick('skip_weather','本次不用天气'):''}`;
}
export function block(s,i){
  return `<div class="block">${pick('block'+i,'事项',{'':'无',...options(s.events)})}<div class="form-grid">${clock('from'+i,'开始')}${clock('to'+i,'结束')}</div></div>`;
}
export function arrangeData(v){
  const data={day:v.day,start:v.start,end:v.end,activity:v.activity};
  for(const k of ['company','place','preference','feeling','pool','alternative']){
    if(v[k]&&!['auto','any','unknown'].includes(v[k]))data[k]=v[k];
  }
  if(v.activity==='custom')data.custom_title=v.custom_title.trim();
  if(v.buffer)data.buffer=Number(v.buffer);
  for(const k of ['no_backup','exclusive','skip_forecast','skip_weather'])if(v[k])data[k]=true;
  function cost(prefix){
    const obj={},legs={};
    for(const k of ['duration','prep','travel','shorter'])if(v[prefix+k])obj[k]=Number(v[prefix+k]);
    for(const k of ['outbound','inbound','before','after'])if(v[prefix+k])legs[k]=Number(v[prefix+k]);
    if(Object.keys(legs).length)obj.legs=legs;
    return obj;
  }
  Object.assign(data,cost(''));
  const alt=cost('alt_');
  if(Object.keys(alt).length)data.alternative_costs=alt;
  const blocks=[];
  for(let i=0;i<8;i++){
    if(v['block'+i])blocks.push({name:v['block'+i],start:v['from'+i],end:v['to'+i]});
  }
  if(blocks.length||v.task){
    data.agenda={blocks};
    if(v.order)data.agenda[v.order]=true;
    if(v.task)data.agenda.task={name:v.task,duration:Number(v.taskMinutes),before:!!v.taskBefore};
  }
  return data;
}
export function trialInputs(s){
  const events=s.current?.plan.agenda?.blocks||[];
  return `${pick('change','只改一个条件',{deadline:'提前返回',...(events.length?{meeting:'固定事项延长'}:{}),rain:'天气转雨',tired:'今天很累',fresh:'精神很好',baseline:'去掉精力预测'})}
  <div id="minutes">${mins('minutes','变动分钟数',1)}</div>
  <div id="event" hidden>${pick('name','哪件事',options(events.map(x=>x.name)))}</div>`;
}
export function feedbackInputs(s) {
  return pick('choice','针对哪个活动',{first:s.current.plan.first.title,...(s.current.plan.backup?{backup:s.current.plan.backup.title}:{})})+pick('reason','情况',reasons);
}
