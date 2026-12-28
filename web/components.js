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
export const fields={q4:'身体精力',q2:'睡眠质量',q3:'专注程度',q5:'情绪精力',q6_7:'身体活动',q6_6:'社交活动'};
const bins=['0 分钟','1–59 分钟','1 至不足 2 小时','2 至不足 4 小时','4–8 小时','超过 8 小时'];
function scale(k,v) {return v?(k.startsWith("q6_")?bins[v-1]:v+' 分'):'未填';}
export const dateText=day=>new Intl.DateTimeFormat('zh-CN',{month:'long',day:'numeric',weekday:'long',timeZone:'UTC'}).format(new Date(day+'T00:00:00Z'));
export const shift=(day,n)=>new Date(Date.parse(day+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
const formAttrs=(day,k='')=>`data-day="${e(day)}" data-field="${e(k)}"`;
const labels={forecast:'六项预测',forecast_energy:'精力预测',get_weather:'城市天气',plan_activity:'活动排程',preview_change:'试算',update_diary_draft:'回顾草稿',propose_feedback:'反馈建议',arrange:'表单排程',trial:'试算',propose:'反馈',variant:'调整时长'};
const errors={off:'该项未启用',auth:'密钥未通过验证，请检查服务端配置。',balance:'服务余额不足。',rate:'请求过于频繁，请稍后再试。',network:'暂时连不上 DeepSeek，已完成的操作仍显示在卡片上。',empty:'服务没有返回内容。',malformed:'服务返回的格式无法处理。',incomplete:'回答未能完整生成。',request:'模型服务未接受本次请求。',limit:'本轮已达到调用上限。',inconsistent:'回复和已核实的结果不一致，请以卡片为准。',safety:'已暂停发送和排程。如有紧急危险，请立即联系身边可信任的人和当地紧急服务。',not_sent:'按你的要求，这条消息没有发送。',blocked:'这条消息没有发送。请移除凭据或受限请求后再试。'};
const status={ok:'已完成',needs_tool:'需前置结果',invalid:'未执行',infeasible:'无法排下',unavailable:'暂不可用',off:'已关闭',incomplete:'前一天六项不全',already_reviewed:'目标日已有回顾',replay_only:'事后补记，仅供回顾'};
function detail(row) {
  const s=row.summary;
  const result=[];
  if(s.first)result.push('首选 '+(s.first.title||'自选活动')+' · '+s.first.duration+' 分钟，'+s.first.return_at+' 返回');
  if(s.backup)result.push('备选 '+(s.backup.title||'自选活动')+' · '+s.backup.duration+' 分钟，'+s.backup.return_at+' 返回');
  if(s.probability!=null)result.push('晚间身体精力偏低概率 '+pct(s.probability)+'，参考线 '+pct(s.threshold));
  if(s.max_rain_pct!=null)result.push(s.temp_min+' 至 '+s.temp_max+' °C，最高降水概率 '+s.max_rain_pct+'%');
  if(s.answers_count!=null)result.push('已填 '+s.answers_count+' 项，建议 '+s.suggestions_count+' 项，未采用 '+s.ignored_count+' 项');
  if(s.label)result.push(s.label+(s.can_apply?' · 可以确认应用':' · 仅供试算'));
  if(s.confirmed===false)result.push('等待你确认');
  if(s.required?.length)result.push('还需 '+s.required.map(x=>labels[x.tool]||x.tool).join('、'));
  if(s.reason&&reasons[s.reason])result.push(reasons[s.reason]);
  if(row.params)result.push('参数　'+JSON.stringify(row.params));
  return result.map(x=>'<small>'+e(x)+'</small>').join('');
}
export function trace(t) {
  if(!t.trace.length&&!t.requests.length)return '';
  const n=t.requests.length;
  return `<details class="trace"><summary>${n?`模型 ${n} 次`:'表单操作'} · ${t.trace.length?`工具提议 ${t.trace.length} 次`:'直接回答'} · ${(t.ms/1000).toFixed(2)} 秒</summary>
    <small>${e(t.at)} · ${e(t.id)}</small>
    ${t.trace.map(row=>`<div><b>${e(labels[row.tool]||'未知工具')}</b> · ${e(status[row.status]||row.status)} · ${Math.round(row.ms)} ms
     <small>${row.committed?'已生效':row.cached?'复用':row.summary.tentative?'暂定，未发布':row.executed?'执行':'未执行'}${row.delivered?' · 结果已回传':''}${row.summary.source?' · '+e(row.summary.source):''}${row.summary.changed_by_forecast?' · 预测改变排序':''} ${e(row.summary.error)}</small>${detail(row)}</div>`).join('')}
    ${t.requests.map(r=>`<small>第 ${r.step} 次模型请求 · ${r.ok?'完成':e(errors[r.error]||r.error)} · ${Math.round(r.ms)} ms</small>`).join('')}
    ${n?`<small>随本轮提供的近期对话 ${t.context_pairs||0} 轮</small>`:''}</details>`;
}
export function turnCard(t) {
  const answer=t.reply;
  return `<article class="turn">
    ${t.question?`<p class="me">${e(t.question)}</p>`:''}
    <div class="answer">${t.engine==='deepseek'?'<img src="/icon.svg" alt="课间" width="25" height="25">':icon(t.engine==='form'?'calendar':'shield')}
      <div>${t.engine==='form'?`<b>${e(labels[t.command])}</b>`:''}${answer?`<p>${t.engine==='deepseek'?emphasis(answer):e(answer)}</p>`:''}
        ${t.private?'<small>仅本次显示，课间不保留这轮对话。</small>':''}
        ${t.status!=='ok'?`<p class="warning">${e(errors[t.status]||'本轮未完成，请稍后再试。')}</p>`:''}${trace(t)}</div>
    </div></article>`;
}
export function consent() {
  return `<div class="disclosure">${icon('shield')}<span>开始后，本轮消息、最近最多 32 对合格问答（含回顾）、当前计划、草稿和工具结果可能发给 DeepSeek 并产生费用。消息、近期问答和状态共约 14,000 字符，较早内容可能省略。明确改约可撤销，日记和反馈需你确认。可随时在设置中撤回。</span></div>${btn('start','开始对话','primary','chat')}`;
}
export function welcome(s) {
  const ready=s.remote_available, active=s.settings.online;
  if(s.space==='demo')return `<div class="intro compact"><span class="eyebrow">示例空间 · 虚构数据</span><h1>试试不同的空档</h1><p>选择示例就能查看计算结果。这里使用固定日期和情景天气。</p></div>`;
  if(active)return `<div class="intro"><img src="/icon.svg" alt="" width="46" height="46"><h1>今天想聊点什么？</h1><p>可以先聊聊近况，也可以直接说说哪段时间有空。</p></div>`;
  return `<section class="intro"><div class="intro-mark"><img src="/icon.svg" alt="" width="54" height="54"></div>
    <h1>${ready?'开始智能对话':'给课间留一点时间'}</h1>
    <p>${ready?'你可以直接聊近况、补回顾，或告诉我想怎么安排一段空档。':'配置 DeepSeek 后就能聊天、边聊边回顾，也能直接说出想改的安排。'}</p>
    ${ready?consent():
    `<div class="row center">${btn('setup','查看配置步骤','primary','key')}${btn('space','体验示例','quiet','play')}</div><small>暂时不配置，也能用表单排程和填写日记。</small>`}
  </section>`;
}

export function diaryCard(s,day) {
  const d=s.drafts[day], saved=s.diary.find(r=>r.day===day);
  const a=d?.answers||saved||{};
  const n=Object.keys(fields).filter(k=>a[k]).length;
  const attr=formAttrs(day);
  return `<section class="panel diary" data-draft="${e(day)}">
    <div class="row spread"><h3>${e(when(s,day))}的回顾</h3><span class="tag">${d?(d.state==='paused'?'已暂停':'草稿'):(saved?'已保存':'未填写')} · ${n}/6</span></div>
    <p class="hint">${e(day)} · ${d&&saved?'正在修订，保存前仍按旧记录判断资格。':''}${day<s.day&&(d||s.entered?.[day]>=s.day)?'补记可留作回顾，已错过今天的正式预测时间。':n===6?(d?'保存后再判断预测资格':'已填齐六项'):'只填体力也可保存，六项齐全才可用于次日预测。'}</p>
    ${d?.state==='paused'?btn('resume','继续回顾','primary','',attr):`
    <ul class="answers">${Object.entries(fields).map(([k,label])=>{
      const suggestion=d?.suggestions[k], fragment=d?.fragments[k], conflict=d?.conflicts[k],source=d?.sources[k]||s.origins?.[day]?.[k];
      return `<li><div class="row spread"><span>${label}</span><b class="${!a[k]?'muted':''}">${conflict?'请核对':d?.skipped.includes(k)&&!a[k]?'已跳过':e(scale(k,a[k]))}</b></div>
       ${a[k]&&source?`<small>${e(({accepted:'已采纳对话建议',manual:'表单填写',explicit:'本人明确回答'})[source])}</small>`:''}
       ${fragment?`<small>待核片段 · ${fragment.map(v=>v+' 分钟').join('、')}，尚未计作全天</small>`:''}
       ${conflict?`<small class="warning">有两个回答 · ${conflict.map(v=>scale(k,v)).join(' / ')}，请在表单改选。</small>`:''}
       ${suggestion?`<div class="suggest"><span>对话建议 · 待点选采纳</span><div class="row"><b>${scale(k,suggestion)}</b>${btn('accept','采纳','soft','check',formAttrs(day,k))}${btn('reject','跳过','text','',formAttrs(day,k))}</div></div>`:''}
       </li>`;
    }).join('')}</ul>
    <div class="row">${btn('editDiary',d?'表单核对':'填写表单','quiet','edit',attr)}
    ${d?btn('save','确认保存','primary','',attr+(d.can_save?'':' disabled')):''}</div>
    ${d?.can_save&&day===s.day&&s.current?.day===shift(s.day,1)?btn('saveUpdate','保存并更新明日安排','text','',attr):''}
    ${d&&Object.keys(d.suggestions).length?'<small>未采纳的建议不会随表保存。</small>':''}`}
    ${d?`<div class="row">${d.state==='active'?btn('pause','暂停','text','',attr):''}${btn('discard','丢弃草稿','text','',attr)}</div>`:saved?btn('delete','删除日记','text danger','',attr):''}
  </section>`;
}

const causes={user_preference:'按你的时长选择',current_feeling:'考虑了现在的感受',saved_review:'参考已填回顾',f6_forecast:'精力预测改变了排序',standard:'按常规顺序',undo:'恢复了上一版'};
const reasons={done:'顺利完成',tired:'太累了',conflict:'临时有事',dislike:'不喜欢',venue:'场地不可用',other:'其他原因'};
const timeline=lines=>`<ol class="lines">${(lines||[]).map(x=>`<li><time>${e(x.start)} – ${e(x.end)}</time> ${e(x.label)}</li>`).join('')}</ol>`;
function activity(x,secondary=false) {
  if(!x)return '';
  return `<div class="activity ${secondary?'alt':''}"><span class="eyebrow">${secondary?'备选':'首选'}</span>
    <h3>${e(x.title)}</h3><p>活动 ${x.duration} 分钟 · ${e(x.return_at)} 返回</p>
    <details><summary>共 ${x.total} 分钟 · 查看往返与准备</summary>
    ${timeline(x.timeline)}${(x.conditions||[]).map(text=>`<small>${e(text)}</small>`).join('')}
    ${x.estimated?.length?'<small>未指定的用时为估算。请按实际情况调整。</small>':''}</details></div>`;
}
const version=v=>`${e(v.window.join('–'))} · ${e(v.duration??'—')} 分钟 · ${e(v.return_at??'—')} 返回`;
const previewLine=v=>v.title?`${e(v.title)} · ${v.duration} 分钟 · ${e(v.return_at)} 返回${v.backup?`，备选 ${e(v.backup.title)} · ${e(v.backup.return_at)} 返回`:''}<br>截止 ${e(v.end)}${v.buffer?`，预留 ${e(v.buffer)} 分钟，${e(v.finish_by)} 前结束活动`:''}`:'这次条件下无法排入活动';
export function planCard(s) {
  const r=s.current,p=r?.plan,v=s.preview,f=s.feedback_card,b=s.pending?.plan;
  return `${b?`<section class="panel"><h3>这个时段排不下</h3><p class="hint">${e(b.start)} – ${e(b.end)} · ${e(b.agenda?.issue||b.excluded?.[0]?.reason||'请检查时段和所需时间')}。${r?'原计划仍保留。':''}</p>${btn('arrange','更改条件','quiet','edit')}</section>`:''}
   ${r?`<section class="panel plan" data-plan="${e(r.id)}">
    <div class="row spread"><h3>${e(when(s,r.day))}的安排</h3>${s.can_undo?btn('undo','撤销','text','undo'):'<span class="tag green">已生效</span>'}</div>
    <p class="slot">${icon('clock')} ${e(p.start)} – ${e(p.end)} · 预留 ${p.buffer||0} 分钟</p>
    ${r.last_change?`<details open class="diff"><summary>${e(causes[r.cause]||'安排有变化')}</summary><small>之前　${version(r.last_change.before)}</small><small>现在　${version(r.last_change.after)}</small></details>`:''}
    ${activity(p.first)}${activity(p.backup,true)}
    ${p.agenda?.segments?.length?`<details><summary>整段时间线</summary>${timeline(p.agenda.segments)}</details>`:''}
    ${p.excluded?.length?`<details><summary>未选的活动</summary>${p.excluded.map(x=>`<small>${e(x.title)} · ${e(x.reason)}</small>`).join('')}</details>`:''}
    <p class="hint">${e(causes[r.cause]||'根据时段和要求安排')}${r.forecast_used&&!r.changed_by_forecast?'，精力预测未改变排序':''}。</p>
    <div class="row"><div class="seg">${btn('short','短版','quiet')}${btn('long','常规版','quiet')}</div>${btn('trial','试算','soft')}${btn('propose','反馈','quiet')}</div>
   </section>`:!b?`<section class="panel add"><div class="row spread"><h3>当前安排</h3>${icon('calendar')}</div><p class="hint">${s.outdated?'原计划的依据已变化，请重新安排。':'还没有计划。只要一段空档和想做的事，就可以开始。'}</p>${btn('arrange','用表单安排','quiet','plus')}${s.refresh_id?btn('refresh','重试更新','soft','spin'):''}</section>`:''}
    ${v?`<section class="panel" data-preview><span class="tag">试算 · 未采用</span><h3>${e(v.label)}</h3><p>原来　${previewLine(v.before)}</p><p>假设　${previewLine(v.after)}</p><small>可用时长变化 ${e(v.available_delta)} 分钟。${e(v.note)}</small>${v.can_apply?btn('apply','确认应用这个变化','primary','check'):''}</section>`:''}
    ${f?`<section class="panel" data-feedback><h3>要记录这次反馈吗？</h3><p>${f.choice==='backup'?'备选':'首选'} · ${e(f.title)} · ${e(reasons[f.reason])}</p>${btn('feedback','确认记录反馈','primary','check')}</section>`:''}`;
}
export function evidence(s){
  const f=s.forecast,w=s.weather;
  const a=f?.status==='ok';
  return `${f?`<section class="panel"><div class="row spread"><h3>晚间体力偏低</h3><span class="tag">${e(f.day)}</span></div>
    ${a?`<div class="figure">${pct(f.probability)}</div><p class="hint">六项网络估算 · ${f.short_first?'达到':'低于'} ${pct(f.threshold)} 短版参考线。只是排序参考。</p>
    <details><summary>依据和敏感性</summary><small>前一日六项 + 较早 ${f.observations} 次体力回顾。保持其他项不变，单项降低或升高一档后的概率如下，不能解释为因果。</small>
    ${Object.entries(f.sensitivity).map(([k,v])=>`<small>${fields[k]}　↓ ${v.lower==null?'—':pct(v.lower)}　 ↑ ${v.higher==null?'—':pct(v.higher)}</small>`).join('')}</details>`:
    `<p class="hint">${e(status[f.status]||'资料不适用')}，本次没有预测。仍可直接安排。</p>`}</section>`:''}
    ${w?`<section class="panel"><div class="row spread"><h3>${e(w.city)}天气</h3><span class="tag">${w.source==='scenario'?'情景示例':w.ok?'Open-Meteo':'未获取'}</span></div>
    <p class="hint">${e(w.day)} · ${e(w.start)} – ${e(w.end)}</p>${w.ok?(w.hours||[]).map(x=>`<small>${e(x.time)}　${e(x.temp)} °C　降雨概率 ${e(x.rain)}%</small>`).join(''):'<small>未获取该时段天气，出发前请自行核实。</small>'}</section>`:''}`;
}
export const examples={reading:'阅读与精力',walk:'散步与往返',study:'一个人自习',partial:'只填了体力',empty:'没有日记',rain:'下雨换室内',pool:'游泳与准备',agenda:'组会和报告'};
export function study(h) {
  const models=[['rule28','个人基线'],['light','一题网络 · 历史'],['full','六题网络 F6']];
  const delta=h.deltas.full_vs_light;
  return `<section class="study page">
  <span class="eyebrow">冻结终评 · 历史汇总</span><h1>六题网络学到了什么？</h1>
  <p>用前一天的六项回答和更早的体力记录，估计次日晚间身体精力评分为 1 或 2 的概率。这个数只在合适的活动里影响排序。</p>
  <section class="panel"><h2>同一批 ${h.models.full.people} 人 · ${h.complete_pairs.toLocaleString()} 对相邻日期</h2>
  <div class="metrics"><b>方法</b><b>个人内 AUC</b><b>Brier</b><b>准确率</b>
  ${models.map(([key,title])=>{const m=h.models[key];return `<span>${title}</span><strong>${m.within_auc.toFixed(4)}</strong><span>${m.brier.toFixed(4)}</span><span>${pct(m.accuracy)}</span>`;}).join('')}</div>
  <p>个人内 AUC 衡量同一个人的高低风险日能否分开，越高越好，有两种标签的 ${h.models.full.auc_students} 人参与。Brier 衡量概率误差，越低越好。</p>
  <p class="hint">六题相对一题的个人内 AUC 差值为 +${delta.auc_gain.toFixed(4)}，区间为 ${delta.auc_lo.toFixed(4)} 至 ${delta.auc_hi.toFixed(4)}，跨过零，尚不能断言六题稳定胜出。</p></section>
  <section class="panel"><h2>哪些数据会进入预测？</h2>
  <p>前一天的身体精力、睡眠、专注、情绪精力、身体活动和社交活动，再加上更早的体力统计与个人参照。23 维输入经过 16 和 8 个单元的隐藏层，合并三组训练结果后校准。</p>
  <p>只有在目标日开始前保存了完整回顾，且目标日没有回顾时，才会做正式预测。模型只读，不在你的设备上训练。</p>
  <small>这里展示已完成的研究汇总，不使用你的记录，不执行对照模型。</small></section></section>`;
}
export const pick=(name,label,items,current='')=>`<label>${e(label)}<select name="${e(name)}">${Object.entries(items).map(([k,v])=>`<option value="${e(k)}" ${String(k)===String(current)?'selected':''}>${e(v)}</option>`).join('')}</select></label>`;
const input=(name,label,type='number',attrs='')=>`<label>${e(label)}<input name="${e(name)}" type="${type}" ${attrs}></label>`;
export const tick=(name,label,on=false)=>`<label class="tick"><input type="checkbox" name="${name}" ${on?'checked':''}>${e(label)}</label>`;
export const options=a=>Object.fromEntries(a.map(x=>[x,x]));
export function diaryInputs(s,day) {
  const d=s.drafts[day], a=d?.answers||s.diary.find(r=>r.day===day)||{};
  return `<p class="hint">1 分最低，5 分最高。两项时长请选当天总量。空白表示不填，点下一步只更新草稿。</p>${Object.keys(fields).map(k=>{
    const values=k.startsWith('q6_')?bins:['1 分','2 分','3 分','4 分','5 分'];
    const opts=['暂不填',...values];
    return pick(k,fields[k],Object.fromEntries(opts.map((v,i)=>[i,v])),d?.conflicts[k]?0:a[k]||0);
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
