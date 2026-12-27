import { scene } from './scenes.js';

export const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const pct = (v) => (v * 100).toFixed(1) + '%';
export const dateLabel = (day) => {
  const d = new Date(day + 'T12:00:00');
  return `${d.getMonth() + 1}月${d.getDate()}日 周${'日一二三四五六'[d.getDay()]}`;
};
const paths = {
  today:
    'M3 7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM7 2v4m10-4v4M3 10h18M8 15l3 3 5-5',
  diary: 'M12 6Q8 3 2 5v14q6-2 10 1c3-2 6-2 10-1V5q-6-2-10 1zm0 0v14M5 9h3M5 13h3',
  logs: 'M8 5H6a3 3 0 0 0-3 3v11a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8a3 3 0 0 0-3-3h-2m-8-2h8v4H8zM7 12h10m-10 4h7',
  study: 'M8 3h8M10 3v6l-7 10q-1 2 2 2h14q3 0 2-2L14 9V3M7 14h10',
  gear: 'M10 2h4l.8 2.5 2 .9 2.4-1.1 2 3.4-1.9 2 .2 2.3L22 14l-1.5 3.7-2.8-.1-1.6 1.6L16 22h-4l-1-2-2.7-.7-2 1.1-2.7-3 1.1-2.6L4 13 2 12.2V8.5l2.8-.5 1.4-1.9-.6-2.2 3.1-1.4 1.4 1.7M15.5 12a3.5 3.5 0 1 0-7 0a3.5 3.5 0 0 0 7 0',
  chat: 'M21 14a4 4 0 0 1-4 4H9l-6 4V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Zm-14-5h10m-10 4h6',
  plus: 'M12 5v14M5 12h14',
  refresh: 'M3 11a9 9 0 0 1 15-6l3 3M21 3v5h-5m5 5a9 9 0 0 1-15 6l-3-3m0 5v-5h5',
  send: 'M12 20V4M5 11l7-7 7 7',
  next: 'M4 12h16m-6-6 6 6-6 6',
  arrow: 'M6 18 18 6M6 6h12v12',
  right: 'M9 5l7 7-7 7',
  down: 'M5 9l7 7 7-7',
  pin: 'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0Zm-5 0a3 3 0 1 1-6 0a3 3 0 0 1 6 0',
  edit: 'M4 16 16 4l4 4L8 20l-5 1zM14 6l4 4M13 21h8',
  clock: 'M21.5 12a9.5 9.5 0 1 1-19 0a9.5 9.5 0 0 1 19 0ZM12 6v6l4 2',
  check: 'M4 12l5 5L20 6',
  close: 'M6 6l12 12M6 18 18 6',
  shield: 'M12 2 3 6v6q0 6 9 10 9-4 9-10V6ZM8 12l3 3 5-6',
  sun: 'M17 12a5 5 0 1 1-10 0a5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  rain: 'M6 15a5 5 0 0 1-1-10q6-7 12 1a5 5 0 1 1 1 9m-9-1-2 5m7-5-3 8m7-4-1 3',
  energy: 'M13 2 4 14h7l-1 8 10-13h-8z',
  sliders: 'M3 7h6m6 0h6m-18 10h10m6 0h2M9 4h6v6H9zm4 10h6v6h-6z',
  swap: 'M3 8h18l-4-4M21 16H3l4 4',
  walk: 'M10 5a2 2 0 1 0 4 0a2 2 0 1 0-4 0M6 13l2-4 4-1 4 5h3m-8-4-1 6 5 2 1 5M9 16l-4 5',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.3M3 12h.3M3 18h.3',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v6m0-10v.3',
  tune: 'M8 3v18M3 8h10M16 3v18M11 16h10',
  save: 'M4 14v5q0 2 2 2h12q2 0 2-2v-5M12 3v13m-5-5 5 5 5-5',
  trash: 'M3 6h18M6 6l1 15h10l1-15M10 10v7m4-7v7M9 6V3h6v3',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  dots: 'M4 12h.2m7.7 0h.2m7.7 0h.2',
  flag: 'M4 22V4q3-2 8 0t8 0v10q-3 2-8 0t-8 0',
  back: 'M19 12H4m7 7-7-7 7-7',
  lock: 'M5 10H19v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 4v3',
  calendar: 'M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM7 2v4m10-4v4M3 10h18',
  branch:
    'M6 8v8M6 16c0-6 12-1 12-8M9 5a3 3 0 1 1-6 0a3 3 0 1 1 6 0M9 19a3 3 0 1 1-6 0a3 3 0 1 1 6 0M21 5a3 3 0 1 1-6 0a3 3 0 1 1 6 0',
};
export const icon = (key, n = 18) =>
  `<svg class="i i-${key}" width="${n}" height="${n}" viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="${paths[key] || paths.info}"/></svg>`;
export const act = (id, content, cls = '', arg = '', attrs = '') =>
  `<button type="button" data-act="${id}" data-arg="${esc(arg)}" class="${cls}" ${attrs}>${content}</button>`;
export const ib = (id, key, title, arg = '', cls = '') =>
  act(id, icon(key), 'icon-btn ' + cls, arg, `title="${esc(title)}" aria-label="${esc(title)}"`);
export const opt = (obj, current) =>
  Object.entries(obj)
    .map(
      ([v, k]) => `<option value="${esc(v)}" ${String(current) === v ? 'selected' : ''}>${esc(k)}</option>`,
    )
    .join('');
export const select = (name, values, chosen, attrs = '') =>
  `<select name="${name}" ${attrs}>${opt(values, chosen)}</select>`;
export const label = (text, control, cls = '') =>
  `<label class="field ${cls}"><span>${text}</span>${control}</label>`;
export const dateShift = (day, n) => {
  const d = new Date(day + 'T12:00:00Z');
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
export const feedback = {
  done: '顺利完成',
  tired: '太累了',
  conflict: '临时有事',
  dislike: '不喜欢这项活动',
  venue: '场地不可用',
  other: '其他原因',
};
export const names = {
  auto: '帮我选',
  walk: '校园散步',
  review: '整理笔记',
  pause: '原地歇一会儿',
  swim: '游泳',
  read: '读书',
  study: '自习',
  rest: '休息',
  stretch: '舒展',
  chat: '找朋友聊聊',
  meal: '吃饭',
  coffee: '喝杯咖啡',
  run: '慢跑',
  cycle: '骑行',
  basketball: '篮球',
  badminton: '羽毛球',
  gym: '健身房',
  music: '听音乐',
  custom: '自定活动',
};
export const titles = {
  ...names,
  long_walk: '校园大圈',
  short_walk: '校园小圈',
  walk_fixed: '校园散步',
  read: '读几页书',
  short_read: '短时阅读',
  study: '专注自习',
  short_study: '短时自习',
  pause: '小憩',
  review: '整理笔记',
};
export const kinds = {
  preview: '计划试算',
  cancel: '取消安排',
  diary: '本机日记草稿',
  review: '核对上次安排',
  plan: '安排活动',
  clarify: '补充条件',
  listen: '倾听',
  weather: '天气查询',
  energy: '精力预测',
  feedback: '确认反馈',
  confirm: '核对反馈',
  safety: '暂停安排',
  blocked: '拒绝越权',
};
export const tools = {
  preview_plan: '计划试算',
  forecast_energy: '精力预测',
  plan_activity: '活动安排',
  get_weather: '逐时天气',
  record_feedback: '记录反馈',
};
export const engines = {
  local: '本地处理',
  deepseek: 'DeepSeek',
  form: '条件表单',
  fallback: '本地接管',
  verified_template: '本机核验文本',
};
export const modes = { off: '关闭预测', auto: '自动选择', light: '一题版', full: '六题版' };
export const sources = { off: '天气关闭', live: '实时预报', clear: '情景 · 少雨', rain: '情景 · 有雨' };
export const pages = { today: '今日安排', diary: '精力日记', logs: '运行记录', study: '模型对照' };
export const activeTurn = (c) => c.current && c.turns.find((t) => t.plan?.id === c.current);
const exampleLabels = {
  agenda: '报告、组会与散步',
  pool: '游泳与组会',
  walk: '散步与体感',
  reading: '阅读与精力',
  rain: '避开降雨',
  study: '自习与独处',
  empty: '首次使用',
  partial: '日记缺项',
};
export const sampleInfo = {
  agenda: '先排必做事项，再切换精力预测、情景天气，试试会议延长。',
  pool: '在换洗、往返和组会之间留出时间。再试试提前开会。',
  walk: '看全天预测如何改变路线，再用当下体感调整。',
  reading: '虚构日记接近 40% 提醒线。点开精力概率，查看单项改变一档时的变化。',
  rain: '逐小时查看情景预报，改选可行的室内活动。',
  study: '优先满足独处意愿，并留出会前准备时间。',
  empty: '没有任何日记，只按时间、天气和要求安排。',
  partial: '昨晚没有填完六项，自动退回一题版。',
};
export const exampleList = () =>
  `<p class="hint">示例均为虚构，固定在 2026 年 12 月 24 日。切换会重置示例对话和临时修改，不影响你的个人空间。</p><div class="example-list">${Object.entries(
    exampleLabels,
  )
    .map(([k, v]) =>
      act(
        'example',
        `<span><b>${v}</b><small>${sampleInfo[k]}</small></span>${icon('right')}`,
        'example-option',
        k,
      ),
    )
    .join('')}</div>`;
export function header(c, page) {
  document.title = pages[page] + ' · 课间 CampusPause';
  document.querySelector('#nav').innerHTML = Object.entries(pages)
    .map(([k, v]) => `<a href="#${k}" ${page === k ? 'aria-current="page"' : ''}>${icon(k)}${v}</a>`)
    .join('');
  const demo = c.space === 'demo';
  document.querySelector('#tools').innerHTML =
    `<div class="segment" aria-label="数据空间">${['demo', 'personal'].map((s, i) => act('space', i ? '我的空间' : '体验示例', '', s, `aria-pressed="${i ? !demo : demo}"`)).join('')}</div>${ib('settings', 'gear', '设置与隐私')}`;
}
export function subhead(c, title, desc, action = '') {
  return `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(desc)}</p></div><div class="actions">${action}</div></div>`;
}
function resumedSlot(c) {
  if (c.resume_expired) return '<p class="note">昨天计划的时段已结束。接下来哪段时间有空？</p>';
  const slot = c.resume;
  if (!slot) return '';
  return `<div class="session-note"><strong>继续昨天安排的${esc(names[slot.activity])}？</strong>
    <p>今天 ${esc(slot.start)}–${esc(slot.end)}。只带入这段空档和活动。请先核对路程与日程，确认后按剩余时间重算。</p>
    <div>${act('resume', '确认沿用并重算', 'soft')}${act('form', '重新填条件', 'link')}</div></div>`;
}

function diaryProgress(c, day, changes = {}) {
  const combined = { ...c.diary.find((r) => r.day === day), ...changes };
  const fields = Object.keys(qNames);
  const missing = fields.filter(k => !combined[k]);
  return { count: fields.length - missing.length, missing, combined };
}

function draftCards(c) {
  return Object.entries(c.drafts || {}).map(([day, row]) => {
    const paused = c.paused?.[day];
    const changes = c.draft_changes?.[day] || {};
    const conflicts = Object.keys(changes).filter(k => changes[k][0] === row[k]);
    const values = Object.keys(qNames).filter(k => row[k]).map(k => {
      const value = v => k.startsWith('q6') ? bins[v] : v + ' 分';
      const change = changes[k];
      if (!change) return qNames[k] + ' ' + value(row[k]);
      return qNames[k] + ' ' + value(change[0]) +
        (conflicts.includes(k) ? ' 或 ' + value(change[1]) + '（待核对）' : ' → ' + value(row[k]));
    }).join('，');
    const { count, missing } = diaryProgress(c, day, row);
    const episodes = Object.entries(c.segments?.[day] || {})
      .map(([field, entry]) => qNames[field] + ' ' + entry.minutes.join('、') + ' 分钟')
      .join('，');
    const hint = conflicts.length ? '有不同的回答，暂时保留原值。可以直接更正或打开草稿核对。'
      : missing.includes('q4') ? '还缺全天身体精力自评。'
      : !missing.length ? '六项已填齐，请核对后保存。'
      : '可以直接保存。还可补充' + missing.map(k => qNames[k]).join('、') + '。';
    return `<section class="session-note" aria-label="本机会话草稿">
      <div class="draft-label">${icon('diary',16)}<strong>${day === c.day ? '今天' : '昨天'}的回顾</strong>
        <small>${count} / 6 · ${paused?'已暂停':'未保存'}</small></div>
      ${!paused && values ? `<p>${esc(values)}</p>` : ''}
      ${paused ? '' : `<p>${hint}</p>`}
      ${!paused && episodes ? `<p>${esc(episodes)}。这些片段还没算入全天，请核对总时长。</p>` : ''}
      <div>${act('editDraft', paused?'继续填写':'核对日记草稿', 'soft', day)}
      ${c.focus?.day===day && c.focus.task==='review'?'':act('say','接着聊','link','继续'+(day===c.day?'今天':'昨天')+'的回顾')}
      ${paused?'':act('pauseDraft','跳过日记','link',day)}
      ${act('discardDraft','放弃','link',day)}</div></section>`;
  }).join('');
}

export function today(c, draft) {
  const demo = c.space === 'demo',
    t = activeTurn(c);
  const city = c.facts.city || c.settings.city;
  const details = `<span class="context">${icon('calendar', 16)}${dateLabel(c.day)}</span><i></i><span class="context">${icon('pin', 16)}${esc(city)}</span><i></i><span class="context">${esc(sources[c.settings.source])}</span>`;
  const status = demo
    ? act('examples', icon('grid', 16) + '切换示例' + icon('down', 15), 'inline-btn')
    : act('settings', icon('sliders', 16) + '调整设置', 'inline-btn');
  return `<div class="dayline"><div class="dayinfo"><h1>${demo ? '课间安排' : '我的安排'}</h1>${details}</div>
    <div class="actions">${demo ? '<span class="muted demo-note">虚构日记与天气</span>' : `<span class="muted demo-note">${c.remember ? '本机保存日记与反馈' : '仅此会话'}</span>`}${status}</div></div>
    <div class="desk">
      <section class="card chat-panel" aria-label="活动对话">
        <div class="chat-head row"><div class="agent-name"><span class="live-dot"></span><h2>活动助手</h2>
        <span class="small">${c.settings.online ? (c.settings.chat_memory ? 'DeepSeek · 闲聊记忆开' : 'DeepSeek 已启用') : '本地模式'}</span></div>
        ${act('new', icon('plus', 16) + '新对话', 'ghost')}</div>
        ${demo && c.example === 'pool' && c.turns.length === 1 ? startActions(c) : ''}
        <div class="messages" id="messages" tabindex="0" aria-label="对话内容">
        ${c.turns.length ? c.turns.map((r, i) => bubble(c, r, i)).join('') : emptyChat(c)}
        ${resumedSlot(c)}${draftCards(c)}${pendingPreference(c)}</div>
        <div class="bottom">${suggestions(c, t)}
          <form id="composer" class="composer">
            <textarea id="question" name="text" rows="2" maxlength="1000" placeholder="${c.turns.at(-1)?.kind === 'listen' ? '接着说，我在听…' : '聊聊近况，或告诉我空档时间…'}" aria-label="输入安排或问题" required>${esc(draft)}</textarea>
            <div class="row">${act('form', icon('sliders', 16) + '填写条件', 'compose-edit')}
              <div class="sendrow"><span class="muted hint-enter">Enter 发送</span><button type="submit" class="send" aria-label="发送消息" title="发送消息">${icon('send', 20)}</button></div>
            </div>
          </form>
        </div>
      </section>
      <div class="right-col" id="current-plan" tabindex="-1">${planCard(c, t)}${evidence(c, t)}</div>
    </div>`;
}

// Adapted from the three entry points in Bi-Tianrui's dialogue-network-loop.
// These actions are independent. A score is always the person's own report.
function gettingStarted(c, progress) {
  if (c.space !== 'personal' || (c.settings.online && progress.count === 6)) return '';
  const { count, combined } = progress;
  const prompt = combined.q3 && combined.q5 ? '已填专注和情绪精力，可随时核对。'
    : '说出自己评的分数，确认后才会保存。';
  const connection = c.settings.online ? '已启用 DeepSeek' : c.remote_available ? '已配置，可按需开启' : '不配密钥也能用';
  return `<details class="first-guide">
    <summary>联网、问卷和对话补充怎么用？</summary>
    <ul>
      <li>${act('settings','联网对话','link')}<span>${connection}</span></li>
      <li>${act('recordToday','今天的问卷','link')}<span>${count ? '已填 ' + count + ' / 6 项' : '今晚记下体力，明天可用来预测。'}</span></li>
      <li>${act('giveState','对话补充','link')}<span>${prompt}</span></li>
    </ul></details>`;
}
function startActions(c) {
  const demo = c.space === 'demo';
  const progress = diaryProgress(c, c.day);
  const diaryAction = !progress.count ? '记录今天' : progress.count === 6 ? '查看今天' : '继续填写';
  return `<div class="starter" aria-label="开始使用">
    <div class="starter-hint">${demo ? '示例数据 · 切到「我的空间」用自己的日程' : '时间和想法都可以直接说'}
      ${act('settings', c.settings.online ? '已联网' : '无需密钥', 'link')}</div>
    <div class="start-actions">
      ${act('form', icon('calendar', 16) + '安排活动', 'start-link')}
      ${act('say', icon('diary', 16) + '边聊边记', 'start-link','边聊边记今天吧。')}
      ${act('say', icon('chat', 16) + '只想聊聊', 'start-link', '我只想聊聊，先别安排')}
    </div>
    ${act('recordToday',diaryAction+' · 用表单','link')}
    ${gettingStarted(c, progress)}
  </div>`;
}
function emptyChat(c) {
  return `<div class="intro"><img width="45" height="45" src="/icon.svg" alt="">
    <h3>现在想聊点什么？</h3>
    <p>想说说刚才的事，我会先听。<br>想安排活动，告诉我哪段时间有空就好。</p>
    ${startActions(c)}
  </div>`;
}
const finishVerb = (item) => item.outside || item.travel ? '返回' : '结束';
export function trialOptions(c, t) {
  const p = t.plan;
  const options = [
    ...(p.agenda?.blocks.filter((b) => b.name === '组会').length === 1
      ? [['meeting', 'calendar', '组会延长 15 分钟', '重新找一段连续空档']]
      : []),
    ['deadline', 'clock', '提前 10 分钟' + finishVerb(p.first), '保留往返和准备时间'],
    ...(t.energy ? [['baseline', 'study', '不参考精力预测', '看看预测改变了什么']] : []),
    ['rain', 'rain', '外面下雨', '对比可用的室内活动'],
    ['tired', 'energy', '我现在有点累', '优先考虑轻松的版本'],
    ['fresh', 'sun', '我现在精神很好', '看看常规时长是否合适'],
  ];
  return `<p class="hint">当前安排为 ${esc(p.first.title)}，预计 ${p.first.return_at} ${finishVerb(p.first)}。选一项变化，与原安排对比。</p>
    <div class="trial-options">${options.map(([id, key, title, sub]) => act('trial', icon(key, 21) + `<span><b>${title}</b><small>${sub}</small></span>` + icon('right', 16), 'trial-item', id)).join('')}</div>
    <div class="note">${icon('lock', 14)} 仅使用本机已有信息，试算不联网。只有时间变更可以确认改约，确认后会重新核对。</div>`;
}

function comparison(c, r, i) {
  const p = r.preview;
  if (!p) return '';
  const part = (s, label) => `<div><small>${label}</small><b>${esc(s.title || '暂时排不下')}</b>
      ${s.kind ? `<small>${s.depart_at || s.start} 出发</small><strong>${s.return_at} <span>返回</span></strong>` : '<strong>—</strong>'}
      <small>可用 ${s.available} 分钟</small></div>`;
  const latest = c.current === p.base_id && i === c.turns.length - 1;
  return `<div class="comparison-result" tabindex="-1" role="group" aria-label="试算对比">${part(p.before, '原安排')}${icon('next', 16)}${part(p.after, '试算后')}</div>${p.can_apply && latest ? act('reviewPreview', icon('calendar', 16) + '确认改约', 'soft', r.id) : ''}`;
}

function bubble(c, r, i) {
  const showConfirm = r.kind === 'confirm' && r.for_plan === c.current && i === c.turns.length - 1;
  const feedbackButton = showConfirm
    ? act('feedback', icon('check', 14) + '核对并确认记录', 'soft', [r.reason, r.choice || 'first', r.followup_feeling || ''].join('/'))
    : '';
  const detail = r.trace.length
    ? act('trace', icon('branch', 15) + r.trace.length + ' 个工具' + icon('right', 13), 'chip', r.id)
    : '';
  const query = r.kind === 'energy' ? r.energy : r.kind === 'weather' ? r.weather : null;
  const standalone = query
    ? r.outdated
      ? '<small class="micro">历史查询 · 条件已变</small>'
      : act('queryDetail', esc(query.day) + ' · 单独查询' + icon('right', 14), 'link', r.id)
    : '';
  const latestPlan = r.plan?.first && r.plan.id === c.current && c.turns.at(-1) === r;
  const used = latestPlan && r.trace.find(e => e.tool === 'plan_activity')?.params;
  const signals = used ? [
    {solo:'想独处', together:'想有人一起'}[used.company],
    {good:'现在有精神', tired:'现在有点累'}[used.feeling],
  ].filter(Boolean) : [];
  const heard = signals.length ? `<div class="heard">参考了「${signals.join('、')}」 ${act('form','调整','link')}</div>` : '';
  const why = latestPlan ? act('say', '为什么这样排？', 'link plan-why', '为什么这样排？') : '';
  const sub = `${standalone}${heard}${why}<div class="meta">${detail}<span>${engines[r.engine]}${r.remote?.chat_pairs ? ' · 参考了 ' + r.remote.chat_pairs + ' 轮闲聊' : ''} · ${r.ms >= 1000 ? (r.ms / 1000).toFixed(1) + ' s' : Math.max(1, Math.round(r.ms)) + ' ms'}</span></div>`;
  const p = r.plan;
  const shortcut =
    p && p.id === c.current ? act('jump', '查看安排 ' + icon('down', 14), 'link mobile-link') : '';
  return `<article class="dialogue"><div class="mine">${esc(r.question)}</div><div class="answer">
    <img width="29" height="29" src="/icon.svg" alt="助手"><div class="response"><p>${esc(r.reply)}</p>${comparison(c, r, i)}${feedbackButton}${sub}${shortcut}</div>
  </div></article>`;
}
function suggestions(c, t) {
  let items = [];
  const f = c.facts;
  if (c.focus?.task === 'review') {
    const list = c.focus.field.startsWith('q6') ? [] : ['1 很低','2 较低','3 一般','4 较高','5 很高'];
    return '<div class="prompts review-choices">'+list.map((s,i)=>act('say',s,'quick',String(i+1))).join('')+
      act('say','跳过此项','quick','跳过')+act('say','先停一下','quick','先停一下')+'</div>';
  }
  if (c.focus?.task === 'date') return '<div class="prompts">'+['今天','昨天'].map(s=>act('say',s,'quick',s)).join('')+'</div>';
  if (c.turns.at(-1)?.kind === 'listen' && !c.undated && !c.period_window) return '';
  if (c.facts.agenda && c.turns.at(-1)?.kind === 'plan') {
    const meeting = c.facts.agenda.blocks.find((e) => e.name === '组会');
    const demo = c.space === 'demo' && c.example === 'agenda';
    const extras = [];
    if (demo && c.settings.mode === 'off') extras.push(act('demoAdjust', '试用六题预测', 'quick', 'full'));
    if (t?.plan.changed_by_model && c.facts.feeling !== 'good') items.push('我现在精神很好');
    if (demo && c.settings.source === 'clear' && c.settings.mode !== 'off')
      extras.push(act('demoAdjust', '切换雨天，恢复自动排序', 'quick', 'rain'));
    if (meeting && t) items.push('组会延长 15 分钟');
    if (c.turns.at(-1).plan.replaces) items.push('撤销刚才的改约');
    if (!t) items.push('调整返回时间到 19:00');
    if (!items.length) items.push('我现在有点累');
    return `<div class="prompts">${extras.join('')}${items.map((q) => act('say', esc(q), 'quick', q)).join('')}</div>`;
  }
  if (c.period_window) items = ['上午', '下午', '换个时间'];
  else if (c.undated) items = ['今天', '昨天', '跳过日记'];
  else if (!c.turns.length) items = ['现在有 40 分钟，想放松一下', '明天下午三点到四点想自习'];
  else if (c.turns.at(-1).kind === 'safety') items = [];
  else if (c.turns.at(-1).awaiting === 'start') items = ['17:00', '下午四点半', '现在出发'];
  else if (c.turns.at(-1).awaiting === 'end') items = ['30 分钟', '1 小时', '18:30'];
  else if (c.turns.at(-1).kind === 'clarify') items = ['现在有 40 分钟', '明天 17:00 到 18:00', '先听我说'];
  else if (t?.plan.first.kind === 'swim') items = ['组会提前 20 分钟', '泳池没开，换一个', '改成室内自习'];
  else if (t?.plan.first.kind === 'short_walk')
    items = ['现在精神很好，想走大圈', '我想在室内休息', '换一个活动'];
  else if (t?.plan.first.kind === 'long_walk')
    items = ['有点累，想走小圈', '外面下雨了，重新安排', '换一个活动'];
  else if (['short_read', 'short_study'].includes(t?.plan.first.kind))
    items = ['现在精神很好，想选常规版', '预留 15 分钟', '换一个活动'];
  else if (f.start && f.end) items = ['留出 10 分钟', '换个活动', '我现在有点累'];
  else items = ['现在有 30 分钟，想放松', '看一下今天的精力预测'];
  return items.length
    ? `<div class="prompts">${items.map((q) => act('say', esc(q), 'quick', q)).join('')}</div>`
    : '';
}

function dayRows(a, detailed = false) {
  const rows = detailed ? a.segments : a.segments.filter((x) => x.type !== 'gap' && x.type !== 'buffer');
  return `<div class="agenda-rows" aria-label="按时间排列的日程">${rows
    .map(
      (r) =>
        `<div class="agenda-row entry-${r.type}"><time>${r.start} – ${r.end}</time>
      <span>${esc(r.label)}</span><small>${r.minutes} 分</small></div>`,
    )
    .join('')}</div>`;
}

function journeyNotes(p) {
  const o = p.first;
  const family = (k) => (k?.includes('walk') ? 'walk' : k?.replace(/^short_/, ''));
  const terms = [];
  if (o.wait) terms.push(`等 ${o.wait} 分钟再出发`);
  if (o.activity_start) terms.push(`${o.activity_start}–${o.activity_end} 活动`);
  if (p.latest && o.latest_leave && family(p.requested) === family(o.kind))
    terms.push(p.latest === 'leave' ? `最晚 ${o.latest_leave} 离开场地` : `最晚 ${o.latest_depart} 出发`);
  return terms.length
    ? `<div class="journey-readout">${terms.map((x) => `<span>${esc(x)}</span>`).join('')}</div>`
    : '';
}

function costing(o) {
  const splits = [];
  const measured = [];
  if (o.travel) ((o.split_travel ?? true) ? splits : measured).push('往返');
  if (o.prep) ((o.split_prep ?? true) ? splits : measured).push('准备与收尾');
  const notes = [];
  if (o.estimated?.includes('duration')) notes.push('采用默认活动时长');
  notes.push(...o.conditions);
  if (measured.length) notes.push(measured.join('、') + '按你填写的分段耗时计算');
  if (splits.length) notes.push(splits.join('、') + '按合计平分，单数分钟多出的一分钟计入后一段');
  if (!notes.length) notes.push('活动时长按你的输入计算');
  return esc(notes.join('。') + '。');
}

function agendaSummary(p) {
  const a = p.agenda;
  const info = a.clashes ? '<p class="conflict-warning">固定事项有重叠，按合并时段扣除。</p>' : '';
  const label = a.after ? '事项后' : a.before ? '事项前' : '连续';
  return `${info}${dayRows(a)}
    <div class="slot-info"><span>${label}可用 <strong>${p.available}</strong> 分钟</span>
      <span>${a.buffer ? '预留 ' + a.buffer + ' 分钟 · ' : ''}${a.end} 截止</span></div>`;
}

function changeLine(c, t) {
  const p = t.plan;
  const previous = c.turns
    .slice(0, c.turns.indexOf(t))
    .findLast((item) => item.plan?.agenda && item.plan.day === p.day);
  if (!previous) return '';
  const a = previous.plan,
    old = a.first,
    now = p.first;
  const times = a.available !== p.available ? `空档 ${a.available} → ${p.available} 分钟` : '';
  const title = old?.kind !== now?.kind ? `${old?.title || '未排活动'} → ${now?.title || '未排活动'}` : '';
  const when =
    !title && old && now && old.return_at !== now.return_at ? `返回 ${old.return_at} → ${now.return_at}` : '';
  const detail = [times, title, when].filter(Boolean).join(' · ');
  return detail ? `<p class="plan-delta">${esc(detail)}</p>` : '';
}

function planCard(c, t) {
  const last = c.turns.at(-1);
  if (!t) {
    const none = last?.plan && !last.plan.first;
    if (none && last.plan.agenda) {
      const a = last.plan.agenda;
      return `<section class="card no-plan agenda-empty">
        <span class="eyebrow">${a.start} – ${a.end}</span>
        <h2>没有合适的活动空档</h2>${changeLine(c, last)}
        <p>${esc(a.issue || '当前条件下没有可行活动。')}</p>
        ${dayRows(a, true)}
        <div class="row">${act('trace', '查看原因', 'link', last.id)}${act('form', '调整日程', 'primary')}</div>
      </section>`;
    }
    const note =
      last?.kind === 'safety'
        ? '已暂停活动安排'
        : none
          ? '暂无可行安排'
          : last?.kind === 'feedback'
            ? '反馈已记录'
            : c.turns.some((r) => r.plan)
              ? '等待重新安排'
              : '这里会显示你的安排';
    const prompt =
      last?.kind === 'safety'
        ? '请优先照顾自己的安全。'
        : none
          ? '请再核对时段、场地或活动条件。'
          : last?.kind === 'clarify'
            ? last.reply
            : '可以用对话补充时间和活动，或直接填写条件。';
    return `<section class="card no-plan"><div class="empty-hero">${scene('park')}</div><div><h2>${note}</h2><p>${esc(prompt)}</p>
    ${last?.kind === 'safety' ? '' : act('form', icon('sliders', 16) + '填写活动条件', 'primary')}${none ? act('trace', '查看原因', 'link', last.id) : ''}</div></section>`;
  }
  const p = t.plan,
    o = p.first,
    b = p.backup;
  const window = p.available + p.buffer;
  const table = [
    ['等候', o.wait, 'waiting'],
    ['往返', o.travel, 'travel'],
    ['准备与收尾', o.prep, 'prep'],
    ['活动', o.duration, 'activity'],
    ['机动', o.spare, 'spare'],
    ['预留', p.buffer, 'reserve'],
  ].filter((r) => r[1]);
  const label = p.day === c.day ? '今日' : '明日';
  const remaining = o.spare + p.buffer;
  const uncertain = o.conditions.some((x) => /需先确认|请先确认|未计往返/.test(x));
  const limit = uncertain
    ? `<span class="time-tag pending">${icon('info', 14)}条件待确认</span>`
    : `<span class="time-tag">${icon('check', 14)}${finishVerb(o) === '返回' ? '预计可返回' : '时间够用'}</span>`;

  const pieces = o.timeline
    .map(
      (e) =>
        `<span class="stripe ${e.label === o.title ? 'activity' : ['去程', '返程'].includes(e.label) ? 'travel' : 'prep'}" style="flex:${e.minutes}" title="${esc(e.label)} · ${e.minutes} 分钟"></span>`,
    )
    .join('');
  const backup = b
    ? `<div class="alternate"><span class="mini-icon">${icon(b.kind.includes('walk') ? 'walk' : 'swap', 21)}</span>
    <div><b>备选 · ${esc(b.title)}</b><small>共 ${b.total} 分钟　预计 ${b.return_at} ${finishVerb(b)}</small>${b.conditions?.length ? `<small class="cost-caveat">${esc(b.conditions.join('，'))}</small>` : ''}</div>
    ${act('backup', '选这个' + icon('right', 14), 'ghost blue')}</div>`
    : '';
  return `<section class="card plan${p.agenda ? ' has-agenda' : ''}" data-plan-id="${esc(p.id)}">
    <div class="hero">${scene(o.kind, t.weather?.wet)}
      <div class="hero-copy">
        <div class="hero-eyebrow">${label}首选　${limit}</div>
        <h2 class="${o.title.length > 9 ? 'long-title' : ''}">${esc(o.title)}</h2>
        <p>${icon('clock', 17)}${o.timeline[0].start} – ${o.return_at}<i></i>共 ${o.total} 分钟</p>
      </div>
      ${ib('form', 'edit', '调整计划', '', 'edit-plan')}
    </div>
    <div class="plan-content">
      <div class="row"><h3>${p.agenda ? '当日时间轴' : '时间分配'}</h3>${act('timeline', '逐段查看' + icon('right', 14), 'link')}</div>
      ${
        p.agenda
          ? changeLine(c, t) + agendaSummary(p)
          : `<div class="budget" aria-label="空档共 ${window} 分钟">${o.wait ? `<span class="stripe waiting" style="flex:${o.wait}" title="出发前等候 ${o.wait} 分钟"></span>` : ''}${pieces}${o.spare ? `<span class="stripe spare" style="flex:${o.spare}"></span>` : ''}${p.buffer ? `<span class="stripe reserve" style="flex:${p.buffer}"></span>` : ''}</div>
      <div class="legend">${table.map(([key, n, cls]) => `<span><i class="${cls}"></i>${key} <b>${n}</b> 分</span>`).join('')}</div>
      <div class="deadline">${icon('flag', 16)}<div>${p.end} 前${finishVerb(o)}<span>·</span>${remaining ? `还剩 <strong>${remaining} 分钟</strong>${p.buffer ? '（含预留 ' + p.buffer + ' 分钟）' : ''}` : '刚好赶上，没有余量'}</div></div>`
      }
      ${journeyNotes(p)}
      ${uncertain ? `<p class="cost-caveat">${esc(o.conditions.filter((x) => /需先确认|请先确认|未计往返/.test(x)).join('，'))}</p>` : ''}
      ${backup}
      <div class="plan-actions">${act('why', icon('info', 16) + '看依据', 'secondary') + act('trialOptions', icon('branch', 16) + '先试算', 'secondary') + act('feedback', icon('check', 17) + '反馈执行情况', 'primary')}</div>
    </div>
  </section>`;
}

function evidence(c, t) {
  // While a plan is active both cards belong to that same plan. A separate
  // query has its own dated link in the chat and never replaces just one card.
  const last = c.turns.at(-1);
  const recent = !t && !last?.outdated ? last : null;
  const e = c.settings.mode === 'off' ? null : (recent?.kind === 'energy' ? recent.energy : t?.energy);
  const w = c.settings.source === 'off' ? null : (recent?.kind === 'weather' ? recent.weather : t?.weather);
  const eCaption = e
    ? `${e.requested_mode === 'auto' ? '自动 · ' : ''}${modes[e.mode]} · ${e.retrospective ? '补记回放' : e.observations + ' 天参照'}${e.fallback ? ' · 缺项' : ''}`
    : c.settings.mode === 'off'
      ? '可在日记中开启'
      : ({replay: '补记仅供回放', review: '已有当天回顾', missing: '缺前一天身体精力', off: '按要求跳过'}[
          recent?.kind === 'energy' ? recent.forecast_status : t?.forecast_status
        ] || '查看记录条件');
  let weatherTitle = w?.ok
    ? `${Math.min(...w.hours.map((h) => h.temp))}°${w.hours.length > 1 ? ' – ' + Math.max(...w.hours.map((h) => h.temp)) + '°' : ''}`
    : w
      ? '预报不可用'
      : c.settings.source === 'off'
        ? '未开启'
        : '无需查询';
  const wCaption = w?.ok
    ? `${w.source === 'scenario' ? '情景' : '预报'} · 降水最高 ${Math.max(...w.hours.map((h) => h.rain))}%`
    : w
      ? '本轮未使用天气'
      : '查看天气设置';
  return `<section class="evidence" aria-label="本轮依据">
    ${act(
      'energy',
      `<div class="e-label">${icon('energy', 16)}全天低精力概率${icon('right', 14)}</div>
    <div class="e-main"><strong>${e ? pct(e.probability) : '未预测'}</strong>${e ? `<span class="tiny-bar"><i style="width:${e.probability * 100}%"></i></span>` : ''}</div>
    <small>${eCaption}</small>`,
      'card evidence-btn',
      recent?.kind === 'energy' ? recent.id : t?.id || '',
    )}
    ${act(
      'weather',
      `<div class="e-label">${icon(w?.wet ? 'rain' : 'sun', 17)}${esc(w?.city || c.settings.city)}天气${icon('right', 14)}</div>
    <div class="e-main"><strong>${weatherTitle}</strong></div><small>${wCaption}</small>`,
      'card evidence-btn',
      recent?.kind === 'weather' ? recent.id : t?.id || '',
    )}
  </section>`;
}

export function timeline(t) {
  const p = t.plan,
    o = p.first;
  const overview = p.agenda
    ? `<p class="hint">${esc(dateLabel(p.day))} · ${p.start} – ${p.end} · ${esc(p.id)}</p>
      ${dayRows(p.agenda, true)}<h3>活动含往返</h3>`
    : `<p class="hint">${esc(dateLabel(p.day))} · ${p.start} – ${p.end}，共 ${p.available + p.buffer} 分钟</p>`;
  const wait = o.wait
    ? `<div class="step"><time>${p.agenda?.slot_start || p.start}</time><b>出发前等候</b><span>${o.wait} 分钟</span></div>`
    : '';
  return `${overview}${journeyNotes(p)}<div class="steps">${wait}${o.timeline.map((x) => `<div class="step"><time>${x.start}</time><b>${esc(x.label)}</b><span>${x.minutes} 分钟</span></div>`).join('')}
  <div class="step last"><time>${o.return_at}</time><b>${finishVerb(o)}</b><span>${o.spare} 分钟机动</span></div>
  <div class="step last"><time>${p.agenda?.slot_end || p.end}</time><b>${p.agenda ? '活动空档结束' : '截止'}</b><span>${p.agenda ? '日程已核对' : p.buffer ? '已预留 ' + p.buffer + ' 分钟' : '未另设预留'}</span></div></div>
  <p class="note">${costing(o)}</p>
  ${p.backup ? `<details class="optional"><summary>查看备选用时 <small>与首选二选一</small></summary><p class="micro">${p.backup.timeline.map((x) => `${x.start}–${x.end} ${esc(x.label)} ${x.minutes} 分钟`).join('<br>')}</p><p class="note">${costing(p.backup)}</p></details>` : ''}
  ${act('form', '修改时间与开销', 'primary wide')}`;
}

export function why(t) {
  const p = t.plan,
    o = p.first;
  const context = t.trace.find((x) => x.tool === 'plan_activity')?.params || {};
  const positions = p.model_changes?.map((k) => (k === 'first' ? '首选' : '备选')).join('和');
  const reason = {
    diary: '已有当天的精力回顾，使用你的记录，不重新预测。',
    feeling: '本轮出现了明确的当下体感，优先参考你的感受。',
    preference: '优先尊重你指定的长短偏好。',
    forecast: p.changed_by_model
      ? `同一活动的两个时长都可行。全天低精力概率为 ${pct(t.energy.probability)}，达到 40% 提醒线，优先展示短版。模型改变了${positions || '顺序'}。`
      : '预测达到提醒线，但没有改变前两项的顺序。',
    standard:
      t.forecast_status === 'replay'
        ? '前一天的日记是补记的。本轮仅依据可用时间和活动条件安排。'
        : t.energy && !p.comparable?.length
          ? '候选中没有两种同时可行、可以互换的时长，预测没有改变排序。'
          : t.energy && !t.energy.short_first
            ? '全天低精力概率低于 40%，保留常规顺序。'
            : '满足你的时间和活动偏好后，按预设顺序排列。',
  }[p.reason];
  const blocked = p.excluded.slice(0, 5);
  const who = t.energy
    ? (t.energy.requested_mode === 'auto' ? '自动选择 · ' : '') +
      (t.energy.mode === 'full' ? '六题日记和历史' : '身体精力和历史') +
      (t.energy.fallback ? '（扩展项缺失）' : '')
    : { off: '已关闭', missing: '缺前一天的记录', replay: '补记只供回放', review: '已有当日回顾' }[
        t.forecast_status
      ] || '未获得分数';
  const sky = t.weather?.ok
    ? t.weather.source === 'scenario'
      ? '情景天气'
      : '逐时预报'
    : t.weather
      ? '预报缺失，暂缓户外'
      : context.skip_weather
        ? '按要求不查天气'
        : '未使用预报';
  const evidence = t.energy && !p.changed_by_model ? '概率未改变前两项顺序' : '';
  return `<div class="basis-panel"><div class="row"><h3>数据用途</h3><small>${esc(p.id)}</small></div>
    <p><b>用于预测</b>　${who}</p>
    <p><b>用于规划</b>　${p.agenda ? '日程与活动开销' : '时间与活动要求'}、${sky}${p.changed_by_model ? '、精力预测' : ''}${p.reason === 'feeling' ? '、当前体感' : ''}</p>
    ${evidence ? `<p><b>仅展示</b>　${evidence}</p>` : ''}
    ${p.agenda?.clashes ? '<p><b>冲突</b>　固定时段重叠处只扣一次</p>' : ''}
    <p class="micro">未使用手环数据。预测目标是全天自评分。</p></div>
    <h3>先检查时间和要求</h3><p>${esc(o.title)}需要 ${o.travel} 分钟往返、${o.prep} 分钟准备与收尾、${o.duration} 分钟活动。扣除 ${p.buffer} 分钟预留，空档还有 ${p.available} 分钟。</p>
  ${context.company === 'solo' ? '<p>按独处意愿排除了需要同伴的活动。</p>' : ''}
  ${o.conditions.length ? `<p class="note">${esc(o.conditions.join('，'))}。</p>` : ''}
  ${blocked.length ? `<h3>未采用的选项</h3><ul>${blocked.map((a) => `<li>${esc(a.title)} · ${esc(a.reason)}</li>`).join('')}</ul>` : ''}
  <h3>再决定先后顺序</h3><p>${reason}</p><div class="compare-row"><span>排序前</span><b>${p.standard_order.map((k) => titles[k]).join(' → ')}</b></div>
  <div class="compare-row"><span>排序后</span><b>${p.options
    .slice(0, 2)
    .map((v) => titles[v.kind])
    .join(' → ')}</b></div>
  <p class="hint">全天预测不判断即时体力，也不决定能否运动。时长与路线是可编辑的计划假设。</p>${act('trace', '查看调用记录 ' + icon('right', 14), 'link', t.id)}`;
}

function sensitivity(e) {
  if (!e.sensitivity) return '';
  const cell = (v) => {
    if (v == null) return '<td aria-label="已到边界">—</td>';
    const change = 100 * (v - e.probability);
    const crossed = v >= e.threshold !== e.short_first;
    return `<td${crossed ? ' class="crossed"' : ''}>${pct(v)}<small>${change > 0 ? '+' : ''}${change.toFixed(1)}${crossed ? ' *' : ''}</small></td>`;
  };
  return `<details class="sensitivity"><summary>目标日前一天的回答变一档，预测会怎样？</summary>
    <p class="micro">固定其他回答和历史，分别重新计算。小字是相对本次预测的百分点变化，* 表示跨过提醒线。</p>
    <table><thead><tr><th>日记项目</th><th>降低一档</th><th>提高一档</th></tr></thead>
    <tbody>${Object.entries(e.sensitivity)
      .map(([key, v]) => `<tr><td>${esc(qNames[key])}</td>${cell(v.lower)}${cell(v.higher)}</tr>`)
      .join('')}</tbody></table>
    <p class="micro">— 表示已到量表边界。各项变化不能相加，也不能证明因果关系。试算只在本机进行，不会修改日记。</p>
    </details>`;
}

export function energyDetails(c, t) {
  if (t?.outdated || c.settings.mode === 'off')
    return '<p>日记或预测设置已变更，请按当前条件重新查询。</p>' + act('diary','打开精力日记','primary');
  const e = t?.energy;
  if (!e && t?.forecast_status === 'replay')
    return `<p>前一天的日记在目标日才补填。正式安排没有使用补记分数。可单独查看回放，当前计划会保留。</p>${act('predict', '查看补记回放', 'primary')}`;
  if (!e && t?.forecast_status === 'review')
    return '<p>目标日已经有本人回顾，直接参考已知记录，不再预测这一天。</p>';
  if (!e && t?.forecast_status === 'missing')
    return `<p>没有前一天的身体精力评分。本次跳过预测，仍可安排活动。</p>${act('recordToday','记录今天','primary')}`;
  if (!e && t?.model_failure) return '<p>模型未能完成推断，本轮按时间和个人要求安排。</p>';
  if (!e && t?.forecast_status === 'off')
    return '<p>已关闭或按你的要求跳过精力预测。本轮没有用日记排序。</p>';
  if (!e)
    return `<p>${c.settings.mode === 'off' ? '日记预测未开启。' : c.diary.some((d) => d.day === c.day) ? '今天已有回顾，不再预测今天。' : '只有在已授权、有前一天记录、且需要评估时才会计算。'}无评分时也可以规划。</p>${act('diary', '打开精力日记', 'primary')}`;
  return `<span class="eyebrow">${esc(e.day)} · ${modes[e.mode]} · ${e.backend === 'torch' ? 'PyTorch' : '本机 Python'}</span><div class="big-number">${pct(e.probability)}</div>
    <p>当天结束时，把全天身体精力评为 1 或 2 分（满分 5 分）的估计概率。</p>
    <div class="compare-row"><span>本轮设置</span><b>${e.requested_mode === 'auto' ? '自动选择' : e.fallback ? '六题版' : modes[e.mode]}</b></div>
    <div class="compare-row"><span>实际使用</span><b>${modes[e.mode]}${e.mode === 'full' ? ' · F6' : ' · Q1'}</b></div>
    ${e.requested_mode === 'auto' ? '<p class="micro">' + (e.mode === 'full' ? '前一天六项都齐全。' : '前一天有身体精力评分，但缺少部分补充项。') + '</p>' : ''}
    <div class="compare-row"><span>过去 28 天的有效参照</span><b>${e.observations} 天</b></div>
    <div class="compare-row"><span>平滑后的个人基线</span><b>${pct(e.prior)}</b></div>
    <div class="compare-row"><span>排序提醒线</span><b>${e.retrospective ? '回放不参与排序' : '40% · ' + (e.short_first ? '已达到' : '未达到')}</b></div>
    ${e.excluded_late ? `<p class="micro">已排除在目标日或之后才补记的 ${e.excluded_late} 条历史记录。</p>` : ''}
    ${sensitivity(e)}
    <p class="note">${e.retrospective ? '包含目标日才补记的信息，仅供回放。' : ''}${e.fallback ? '目标日前一天的六项未填全，本轮改用一题版。' : ''}${e.observations < 7 ? '个人参照不足一周，请谨慎参考。' : ''}目标日前一天单独输入，更早的记录用作个人参照。模型对个人日间波动的辨别有限，不能判断当下体力。</p>
    ${act('diary', '查看日记', 'secondary')} ${
      c.example === 'reading'
        ? act('compareReading', '对照原始阅读示例', 'primary')
        : act('study', '对照模型', 'primary')
    }`;
}

export function weatherDetails(c, t) {
  const w = t?.outdated || c.settings.source === 'off' ? null : t?.weather;
  if (!w)
    return `<p>${c.settings.source === 'off' ? '天气服务已关闭。' : '本轮没有请求天气。室内活动可直接按时间安排。'}</p>${act('settings', '天气设置', 'primary')}`;
  return `<p class="hint">${esc(w.city)} · ${esc(w.day)} · ${w.start} – ${w.end}</p>
    ${w.ok ? `<div class="weather-list">${w.hours.map((h) => `<div class="weather-row">${icon(h.rain >= 50 || h.code >= 51 ? 'rain' : 'sun')}<b>${h.time}–${h.until}</b><span>${h.temp}℃</span><span>降水 ${h.rain}%</span><span>代码 ${h.code}</span></div>`).join('')}</div>` : '<p>未取得完整预报，无法判断是否有雨。</p>'}
    <p class="note">${w.source === 'scenario' ? '示例天气由本机生成，与当天真实预报无关。' : '天气数据来自 <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a>，按城市中心查询。'}气温取每段开始时的数值，降水取对应整小时。降水概率达到 50% 或天气代码达到 51 时优先室内。这是规划规则，无法保证实地天气。</p>
    <p class="hint">处理于 ${esc(w.fetched_at.slice(0, 19).replace('T', ' '))}　UTC+8</p>${act('settings', '更改天气来源', 'secondary')}`;
}

const input = (name, type, value, attrs = '') =>
  `<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}>`;
export const switcher = (name, title, caption, checked, disabled = false) => `<label class="switch-row">
  <span><b>${title}</b><small>${caption}</small></span>
  <input type="checkbox" name="${name}" role="switch" ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''}>
</label>`;
export const footer = (message = '保存') =>
  `<div class="formfoot">${act('close', '取消', 'secondary')}<button type="submit" class="primary">${message}</button></div>`;

const labelMap = (text) => Object.fromEntries(text.split(' ').map((w) => [w, w]));
const eventNames = labelMap('组会 班会 例会 开会 会议 上课 实验课 课程 答辩 讲座 约见 其他固定事项');
const taskNames = labelMap(
  '写报告 写作业 做作业 写论文 写代码 做实验 复习 学习 自习 背单词 整理笔记 提交作业 准备汇报 补实验记录 填写表格 必做任务',
);

export function fixedRow(block = {}) {
  return `<div class="fixed-row">
    ${label('固定事项', select('fixedName', eventNames, block.name))}
    ${label('开始', input('fixedStart', 'time', block.start || '', 'required'))}
    ${label('结束', input('fixedEnd', 'time', block.end || '', 'required'))}
    ${act('removeBlock', '移除', 'link destructive')}
  </div>`;
}

function agendaFields(a, f) {
  const task = a?.task;
  const pending = f.pending_event;
  const rows = [...(a?.blocks || [])];
  if (pending && rows.length < 8 && !rows.some((x) => x.name === pending))
    rows.push({ name: pending, start: f.pending_begin || '' });
  const timing = a?.before
    ? 'before'
    : a?.after
      ? 'after'
      : a?.prefer_before
        ? 'prefer_before'
        : f.pending_position || 'any';
  return `<details class="agenda-editor" ${a || pending ? 'open' : ''}>
    <summary>固定日程与必做任务 <small>${a ? '已带入，点击收起' : '选填'}</small></summary>
    <p class="micro">同一天内先留出固定时段和截止前预留，再找连续空档。可加一项必做任务。</p>
    ${pending ? `<p class="cost-caveat pending-hint">请补充「${esc(pending)}」的起止时间。若已取消，可在对话里说明。</p>` : ''}
    <div id="fixed-list">${rows.map(fixedRow).join('')}</div>
    ${act('addBlock', '＋ 添加固定时段', 'link')}
    <div class="fields">
      ${label('必做任务', select('taskName', { '': '不安排', ...taskNames }, task?.name))}
      ${label('需连续（分）', input('taskMinutes', 'number', task?.duration || '', 'min="1" max="720" step="1" inputmode="numeric" placeholder="必做时填写"'))}
      ${label('任务时机', select('taskTiming', { before: '固定事项前', any: '最早够用的空档' }, task?.before === false ? 'any' : 'before'))}
      ${label('活动时机', select('slotTiming', { any: '任务后最长空档', before: '固定事项前', prefer_before: '优先在事项前', after: '固定事项后' }, timing))}
    </div>
    <p class="micro">删除固定时段并取消必做任务可清除日程。移除或调整后点击「计算安排」才生效。</p>
  </details>`;
}

function journeyFields(f, detail, num, item) {
  const split = detail.legs || {};
  const gate = f.pool_hours;
  const loop =
    item?.kind?.includes('walk') && item.kind !== 'walk_fixed'
      ? item.kind
      : !item && f.walk_choices?.length === 1
        ? f.walk_choices[0]
        : '';
  const customLoops = !item && f.walk_choices?.length > 1;
  const has = Object.keys(split).length || gate || f.latest || loop || customLoops || detail.shorter;
  return `<details class="journey-editor" ${has ? 'open' : ''}>
    <summary>分段耗时与场地 <small>${has ? '已带入' : '选填'}</small></summary>
    <p class="micro">去程与返程、准备与收尾各为一组。填写一组后合计会自动更新。清空整组可改回合计。</p>
    <div class="fields">
      ${num('outbound', '去程（分）', split.outbound)}
      ${num('inbound', '返程（分）', split.inbound)}
      ${num('before', '开始前准备（分）', split.before)}
      ${num('after', '结束后收尾（分）', split.after)}
      ${label('开放时间', input('gateOpen', 'time', gate?.start), 'pool-hours')}
      ${label('关闭时间', input('gateClose', 'time', gate?.end), 'pool-hours')}
      ${label('最晚时刻', select('latest', { none: '无需倒推', depart: '最晚几点出发', leave: '最晚离开场地' }, item ? 'none' : f.latest))}
      ${num('shorter', '可接受短版（分）', detail.shorter)}
      ${label('散步路线', select('walk_loop', { ...(customLoops ? { '': '保留原大小圈顺序' } : {}), any: '按偏好选择', long_walk: '只走大圈', short_walk: '只走小圈' }, loop || (customLoops ? '' : 'any')), 'walk-choice span-all')}
    </div>
    <p class="micro pool-hours">开放时间由你确认。准备、游泳、收尾都要落在开放时段内，去程和返程另算。</p>
    <p class="micro">只有原时长放不下时才尝试你指定的短版。未填短版时，固定时长不会被自行缩减。</p>
    ${customLoops ? `<p class="micro loop-costs">已记录${f.walk_choices.map((id) => `${id === 'long_walk' ? '大圈' : '小圈'} ${f.walk_minutes?.[id] ?? '默认'} 分钟`).join('、')}。改活动时长可另选一条路线。</p>` : ''}
  </details>`;
}

export function formFields(c, item = null) {
  const f = c.facts,
    personal = c.space === 'personal';
  const k = item?.kind,
    walk = k?.includes('walk');
  const kind = item ? (walk ? 'walk' : k.replace(/^short_/, '')) : f.activity || 'auto';
  const detail = !item
    ? f
    : kind === f.alternative
      ? f.alternative_costs || {}
      : kind === f.activity
        ? f
        : {};
  const variant =
    item && !detail.walk_minutes?.[k] && ['short_walk', 'long_walk', 'short_study', 'short_read'].includes(k);
  const pref = variant ? (k.startsWith('short') ? 'short' : 'long') : f.preference || 'auto';
  const quick = personal && c.now > '22:50';
  const start = f.start || (personal && !quick ? c.now : '17:00');
  let end = f.end;
  if (!end) {
    const [h, m] = start.split(':').map(Number);
    end = `${String(Math.min(h + 1, 23)).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  }
  const num = (key, title, v) =>
    label(
      title,
      input(
        key,
        'number',
        v,
        `inputmode="numeric" step="1" min="${['duration', 'shorter'].includes(key) ? 1 : 0}" max="720" placeholder="自动"`,
      ),
    );
  const override = !!item;
  const alternatives = Object.fromEntries(
    Object.entries(names).filter(([id]) => !['auto', 'custom'].includes(id)),
  );
  const policy = override ? 'auto' : f.no_backup ? 'only' : f.exclusive ? 'named' : 'auto';
  return `<form id="arrange" class="stack">
    <div class="fields">
    ${label('哪一天', select('when', { today: '今天', tomorrow: '明天' }, f.when || (quick ? 'tomorrow' : 'today')))}
    ${label('首选活动', select('activity', names, kind))}
    ${label('活动名称', input('custom_title', 'text', f.custom_title || '', 'maxlength="24" placeholder="如 社团布置"'), 'span-all custom-title')}
    ${label('空档开始', input('start', 'time', start, 'required'))}
    ${label('最晚返回', input('end', 'time', end, 'required'))}
    ${num('duration', '活动时长（分）', variant ? '' : (item?.duration ?? f.duration))}
    ${num('buffer', '额外预留（分）', f.buffer ?? 0)}
    ${num('travel', '往返合计（分）', item?.travel ?? f.travel)}
    ${num('prep', '准备与收尾（分）', item?.prep ?? f.prep)}
    </div>
    <p class="micro" id="estimate">留空时按活动默认值计算。</p>
    ${journeyFields(f, detail, num, item)}
    ${agendaFields(f.agenda, f)}
    <div class="fields">
    ${label('现在的体感', select('feeling', { unknown: '没有说明', good: '精神不错', tired: '有点累' }, f.feeling))}
    ${label('长短偏好', select('preference', { auto: '没有偏好', short: '短一点', long: '常规长度' }, pref))}
    ${label('同伴', select('company', { any: '均可', solo: '想独处', together: '希望结伴' }, f.company))}
    ${label('场地', select('place', { any: '均可', inside: '只选室内', outside: '偏好室外', outside_only: '只选室外' }, f.venue_only ? 'any' : f.place))}
    ${label('活动范围', select('policy', { auto: '允许其他活动', named: '只考虑指定活动', only: '只要一项，不另选' }, policy))}
    ${label('备选活动', select('alternative', { '': '自动选择', ...alternatives }, override ? '' : f.alternative), 'alternative-field')}
    ${label('泳池状态', select('pool', { unknown: '尚未确认', open: '已确认开放', closed: '暂不可用' }, f.pool), 'pool-status span-all')}
    </div>
    <p class="micro">表单在本机重新计算。${override ? '已带入备选活动的时间。' : ''}活动时长、往返和准备仅针对首选。保持两个活动不变时保留备选的原有时间开销。自定活动默认在室内进行。</p>
    ${footer('计算安排')}</form>`;
}

const usual = { solo: '通常想独处', together: '通常想结伴', short: '通常选短版', long: '通常选常规版' };
function pendingPreference(c) {
  const pending = c.preference_pending;
  if (!pending || !c.preferences_enabled) return '';
  return `<div class="session-note" aria-label="偏好确认">
    <strong>${usual[pending.value]}</strong>
    <p>只在这台设备上保留 30 天，用于活动排序。可以随时删改。</p>
    ${act('preference','确认记住','soft','confirm')}${act('preference','这次不存','link','dismiss')}</div>`;
}

export function preferencePanel(c) {
  const enabled = c.preferences_enabled;
  const items = Object.entries(c.preferences || {}).map(([field,p]) => {
    const d = new Date(p.expires*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'});
    return `<div class="row"><div><strong>${usual[p.value]}</strong>
      <p class="micro">${p.source === 'chat' ? '对话' : '设置'}确认 · ${esc(d)} 到期</p></div>
      ${act('preference','删除','link destructive','delete-'+field)}</div>`;
  }).join('');
  return `<section id="preferences" aria-label="跨天偏好">
    <div class="row"><strong>跨天偏好</strong>
      ${act('preference',enabled ? '关闭并删除' : '开启偏好确认',enabled ? 'link destructive':'soft',enabled?'disable':'enable')}</div>
    <p class="micro">逐项确认后，只在本机保留 30 天。用于活动排序，这次说的要求优先。共用浏览器的人也能看到。</p>
    ${enabled ? `<div>${items}
      <div class="preference-choices">${Object.entries(usual).map(([v,title]) => act('preference',title,'quick','choose-'+v)).join('')}</div>
      ${pendingPreference(c)}
      ${items ? (c.preference_pause ? '<p class="micro">下一次安排暂停使用偏好。</p>' : act('preference','下次安排暂停使用','link','pause')) : ''}
      </div>` : ''}</section>`;
}

export function settings(c) {
  const s = c.settings,
    demo = c.space === 'demo';
  const opts = demo
    ? { clear: '示例 · 少雨', rain: '示例 · 有雨', off: '关闭' }
    : c.offline
      ? { off: '已禁用联网' }
      : { off: '关闭', live: 'Open-Meteo 逐时预报' };
  const remote = c.remote_available
    ? '已检测到本机配置。启用后向 DeepSeek 发送经筛选的消息和必要上下文，组织计划回复只发送占位符。日记、预测分数与天气结果留在本机。调用可能收费。'
    : c.offline
      ? '启动时已禁用外部服务。'
      : '本机未配置密钥。可以直接使用本地模式。';
  return `<form class="stack" id="settings">
    <p class="hint">当前是${demo ? '体验示例' : '个人空间'}。修改天气或预测设置会使之前的计划失效。</p>
    <div class="fields">
    ${label('所在城市', select('city', Object.fromEntries(c.cities.map((x) => [x, x])), s.city))}
    ${label('天气来源', select('source', opts, s.source))}
    </div>
    <p class="micro">${demo ? '示例使用本地生成的天气。切换到我的空间可查询实际预报。' : c.offline ? '这次以离线模式启动，未联网查询。' : '启用天气后，将城市中心坐标与日期发给 Open-Meteo，不发送精确位置和日记。'}预测在本机完成。</p>
    ${switcher('forecast', '使用全天精力预测', '默认自动选择。前一天填全六项用六题版，缺少补充项用一题版，没填身体精力就跳过。', s.mode !== 'off')}
    <details class="mode-preference" ${s.mode === 'off' ? 'hidden' : ''}>
      <summary>高级设置 · ${s.mode === 'off' ? modes.auto : modes[s.mode]}</summary>
      ${label('预测方式', select('mode', { auto: '按记录自动选择', light: '一题版 · 身体精力与历史', full: '六题版 · 缺项时用一题版' }, s.mode === 'off' ? 'auto' : s.mode))}
    </details>
    ${switcher('online', '使用 DeepSeek 对话', remote, s.online, !c.remote_available)}
    <div id="chat-consent" ${s.online ? '' : 'hidden'}>
      ${switcher('chat_memory', '接续最近两轮闲聊', '仅在闲聊时，把开启后通过筛查的问答原文带给 DeepSeek。计划、日记与工具结果不参与。关闭或新建对话会清空接续内容。', s.chat_memory, !c.remote_available || !s.online)}
      ${s.chat_memory ? `<p class="micro">本次对话有 ${c.recent_count || 0} 对闲聊可接续。清除引用后，屏幕上的历史仍保留。要移除历史，可点新对话。</p>${act('clearMemory','清除闲聊引用','link')}` : ''}
      <p class="micro">筛查可能遗漏姓名等信息，请勿输入隐私。关闭后，已发出的内容无法撤回。</p>
    </div>
    <details class="key-help"><summary>如何在本机配置 DeepSeek？</summary>
      <p>无需密钥也能对话、规划和运行本机预测。可选的 DeepSeek 对话会使用你的 API 额度，可能产生费用。</p>
      <ol><li>在 <code>run.py</code> 同一目录，将 <code>config.example</code> 复制为 <code>.env</code>。</li>
      <li>只在本机文件的 <code>DEEPSEEK_API_KEY=</code> 右侧填入密钥，或设置同名环境变量。</li>
      <li>重启服务，启动时不要带 <code>--offline</code>，回到这里开启对话并保存。</li></ol>
      <p>请勿把密钥粘进聊天、截图或提交到仓库。天气可单独开启。</p>
    </details>
    ${demo ? '' : switcher('remember', '本机保存日记和反馈', '保存在本机 SQLite 文件中，未加密。此浏览器以 Cookie 找回记录。关闭会删除已存副本，当前会话暂时保留。', c.remember)}
    <p class="micro">聊天记录仅存于服务内存，重启或闲置 8 小时后清除。不要输入姓名、账号等隐私内容。${demo ? '' : '清理浏览器前请在此删除本机记录。'}</p>
    ${demo ? '' : preferencePanel(c)}
    ${demo ? '' : act('erase', '清空个人数据', 'link destructive')}
    ${footer('保存设置')}</form>`;
}
export function feedbackForm(t, reason, choice = 'first', feeling='') {
  const p = t.plan,
    map = { first: p.first.title };
  if (p.backup) map.backup = p.backup.title;
  return `<form id="feedback" class="stack">
   ${label('实际尝试的安排', select('choice', map, choice))}
   ${label('执行结果', select('reason', { '': '请选择', ...feedback }, reason || '', 'required'))}
   ${feeling==='tired'?'<label class="followup"><input type="checkbox" name="followup_feeling" value="tired" checked>现在还有点累，仅供本次对话参考</label>':''}
   <p class="note">计划 ${esc(p.id)} · 反馈与当前安排绑定。只影响本次对话的后续建议，不修改精力日记或训练标签。</p>
   <input type="hidden" name="plan_id" value="${esc(p.id)}">
   ${footer('确认记录')}</form>`;
}

const qNames = {
  q4: '身体精力',
  q2: '睡眠质量',
  q3: '专注程度',
  q5: '情绪精力',
  q6_7: '身体活动时长',
  q6_6: '社交时长',
};
const bins = {
  '': '未填写',
  1: '无',
  2: '不足 1 小时',
  3: '1 到 2 小时',
  4: '2 到 4 小时',
  5: '4 到 8 小时',
  6: '超过 8 小时',
};
const scores = { '': '未填写', 1: '1 · 很低', 2: '2 · 较低', 3: '3 · 一般', 4: '4 · 较高', 5: '5 · 很高' };
export function diaryDraft(c, row, inline = false) {
  const found = c.diary.find((r) => r.day === row.day);
  const changes = {...(c.draft_changes?.[row.day]||{})};
  const sources=Object.entries(row).filter(([key])=>qNames[key]).map(([key,value])=>{
    const labels=key.startsWith('q6')?bins:scores;
    return '<li>'+qNames[key]+' · '+esc(labels[value])+'（本人回答）</li>';
  }).join('');
  const segments=Object.entries(c.segments?.[row.day]||{}).map(([key,item])=>
    '<p>'+qNames[key]+' · '+item.minutes.map(n=>esc(n)+' 分钟').join('、')+
      (item.ambiguous?'。有重叠或更正，请选全天档位。留空会保留原记录。':'。这只是其中一段，请按全天总时长选一档，也可以留空。')+'</p>').join('');
  if (found) for (const k of Object.keys(qNames)) {
    if (found[k] && row[k] && found[k]!==row[k] && !changes[k]) changes[k]=[found[k],row[k]];
  }
  const conflicts = Object.entries(changes).map(([k,[old,v]])=>{
    const labels = k.startsWith('q6') ? bins : scores;
    return `<li>${qNames[k]}　${esc(labels[old])} → ${esc(labels[v])}</li>`;
  }).join('');
  return (
    '<p class="note">只在本机提取明确的分数与时长。' +
    (found ? '该日已有记录，未提及的项目沿用原值。' : '缺项可以留空，冲突项请核对。') +
    '请逐项核对。</p>' + segments + (sources?'<details><summary>查看填写依据</summary><ul>'+sources+'</ul></details>':'') +
    (conflicts ? `<div class="session-note"><strong>请核对这些变化</strong><ul>${conflicts}</ul>明确改过的项目已更新，有疑问的项目保留原值。请在下方选定后保存。</div>`:'') +
    dailyForm(c, { ...found, ...row }, !inline)
  );
}
function dailyForm(c, row, isDraft = false) {
  const filled = !!c.diary.find((v) => v.day === row.day);
  return `<form id="diary" class="stack"><div class="row"><h2>${filled ? '编辑回顾' : '记录一天'}</h2>${isDraft ? '' : act('day', '昨天', 'link', c.yesterday)}</div>
    ${label('回顾日期', input('day', 'date', row.day, `min="1900-01-01" max="${c.day}" ${isDraft ? 'readonly' : ''} required`))}
    <fieldset><legend>全天身体精力</legend><div class="rating">${['很低', '较低', '一般', '较高', '很高'].map((v, i) => `<label><input type="radio" name="q4" value="${i + 1}" ${row.q4 === i + 1 ? 'checked' : ''} required><span>${i + 1}<small>${v}</small></span></label>`).join('')}</div></fieldset>
    <details ${c.settings.mode === 'full' || Object.keys(qNames).slice(1).some(k => row[k]) ? 'open' : ''} class="optional"><summary>补充五项 <small>选填，用于六题版</small></summary>
      <div class="fields">${Object.entries(qNames)
        .slice(1)
        .map(([k, v]) =>
          label(v, select(k, k.startsWith('q6') ? bins : scores, row[k] || ''), k === 'q5' ? 'span-all' : ''),
        )
        .join('')}</div>
    </details>
    <p class="micro">今晚回顾今天，明天可以使用。今天补写昨天，只能回放今天的预测。缺项可留空。${c.tentative?.day===row.day && c.tentative.plan===c.current ? "保存后将用已核对的分数重算明天的暂定安排。":"只需复核用到这条记录的安排。已有记录会保留，主动改为“未填写”才会清除该项。"}</p>
    <div class="formfoot">${isDraft ? act('close','继续对话','secondary') : ''}${filled && !isDraft ? act('delete', '删除这天', 'ghost destructive', row.day) : ''}<button class="primary" type="submit">${filled ? '更新回顾' : '保存回顾'}</button></div>
  </form>`;
}
function chart(c) {
  const n = 14,
    days = Array.from({ length: n }, (_, i) => dateShift(c.day, i - n + 1));
  return `<div class="bars">${days
    .map((d, i) => {
      const row = c.diary.find((r) => r.day === d);
      return act(
        'day',
        `<span class="track"><span class="height ${row && row.q4 <= 2 ? 'low' : ''}" style="height:${row ? row.q4 * 19 : 2}%"><small>${row?.q4 || '–'}</small></span></span><span>${d.slice(-2)}</span>`,
        'bar-button',
        d,
        `aria-label="${d} ${row ? row.q4 + ' 分' : '未填'}"`,
      );
    })
    .join('')}</div>`;
}
export function diaryPage(c, chosen) {
  const day = chosen || c.day,
    row = c.diary.find((v) => v.day === day) || { day };
  const pending = c.drafts?.[day];
  const editor = !pending
    ? dailyForm(c, row)
    : c.paused?.[day]
      ? `<div class="session-note"><strong>${esc(dateLabel(day))} · 草稿已暂停</strong>
        <p>未保存的内容不会用于预测。继续核对或放弃草稿后，可以编辑当天的回顾。</p>
        <div>${act('editDraft', '继续核对', 'soft', day)}${act('discardDraft', '放弃草稿', 'link', day)}</div></div>`
      : `<div class="diary-pending">已带入对话草稿，尚未保存${act('pauseDraft', '暂停', 'link', day)}</div>` +
        diaryDraft(c, pending, true);
  const history = c.diary
    .map(
      (r) =>
        `<tr><td>${r.day}</td>${Object.keys(qNames)
          .map((k) => `<td>${r[k] ?? '–'}</td>`)
          .join('')}<td>${ib('day', 'edit', '编辑 ' + r.day, r.day)}</td></tr>`,
    )
    .join('');
  return (
    subhead(
      c,
      '精力日记',
      c.space === 'demo'
        ? '当前是虚构记录，编辑不会写入个人空间。'
        : '今晚记今天，明天可用。只填身体精力也可以。',
      act('settings', icon('sliders', 16) + modes[c.settings.mode], 'secondary') +
        act('beginReview', '边聊边记', 'soft') + act('day', icon('plus', 15) + '记录今天', 'primary', c.day),
    ) +
    `<div class="diary-layout">
    <section class="card edit-day" id="editor">
      ${editor}
    </section>
    <div class="history">
      <section class="card padded"><div class="row"><h2>近 14 天的身体精力</h2><span class="small">1 – 5 分</span></div>
        ${chart(c)}
        <div class="row chart-key"><span>橙色表示 1–2 分，空白表示未填</span><span>共 ${c.diary.length} 天</span></div></section>
      <section class="card padded history-table"><div class="row"><h2>全部回顾</h2>${act('predict', '查看全天预测' + icon('right', 14), 'link')}</div>
        ${history ? `<div class="overflow"><table><thead><tr><th>日期</th><th>身体</th><th>睡眠</th><th>专注</th><th>情绪</th><th>活动</th><th>社交</th><th></th></tr></thead><tbody>${history}</tbody></table></div>` : '<p class="hint">今晚记下今天的感受，明天就有一条可用的记录。</p>'}
        <p class="micro">活动、社交为时长档位 1–6。其他为自评 1–5 分。缺项显示为短横线。${c.remember ? '本机保存已开启。' : '记录只在当前会话留存。'}</p>
      </section>
      ${
        c.feedback.length
          ? `<section class="card padded"><h2>活动反馈</h2>${[...c.feedback]
              .reverse()
              .map(
                (v) =>
                  `<div class="compare-row"><span>${esc(v.at.slice(0, 10))} · ${titles[v.activity]}</span><b>${feedback[v.reason]}</b></div>`,
              )
              .join('')}</section>`
          : ''
      }
    </div></div>`
  );
}

export function exportLog(c) {
  // No free text, city, notes, or individual answers in the exported diagnostics.
  return {
    format: 2,
    scope: c.space,
    events: c.turns.map((t) => ({
      id: t.id,
      at: t.at,
      kind: t.kind,
      plan_id: t.plan?.id,
      replaces: t.plan?.replaces || undefined,
      trial_parent: t.preview?.base_id,
      applied_trial: t.from_preview,
      agenda: t.plan?.agenda && {
        fixed: t.plan.agenda.blocks.length,
        task: !!t.plan.agenda.task,
        available: t.plan.available,
        conflicts: t.plan.agenda.clashes,
        feasible: !!t.plan.first,
      },
      timing:
        c.space === 'demo' && t.plan?.first
          ? {
              total: t.plan.first.total,
              wait: t.plan.first.wait || 0,
              spare: t.plan.first.spare,
              segments: t.plan.first.timeline.map((s) => s.minutes),
              supplied_travel_legs: t.plan.first.split_travel === false && !!t.plan.first.travel,
              supplied_prep_legs: t.plan.first.split_prep === false && !!t.plan.first.prep,
            }
          : undefined,
      ms: t.ms,
      engine: t.engine,
      remote: t.remote && {
        calls: t.remote.calls,
        checks: t.remote.issues.length,
        added: t.remote.added?.length,
        removed: t.remote.removed?.length,
      },
      tools: t.trace.map((x) => ({
        tool: x.tool,
        id: x.id,
        at: x.at,
        ok: x.ok,
        ms: x.ms,
        attempts: x.attempts,
        params: Object.fromEntries(
          Object.entries(x.params).filter(([k]) =>
            ['mode', 'source', 'activity', 'when', 'energy_id', 'weather_id', 'plan_id', 'choice'].includes(
              k,
            ),
          ),
        ),
      })),
    })),
  };
}

const fieldLabels = {
  start: '出发',
  end: '返回',
  when: '日期',
  city: '城市',
  activity: '首选',
  alternative: '备选',
  travel: '往返',
  prep: '准备',
  buffer: '预留',
  duration: '活动时长',
  pool: '泳池状态',
  preference: '长短偏好',
  feeling: '体感',
  company: '同伴',
  place: '场地',
  mood: '心情',
};
const issueLabels = {
  invalid_sequence: '工具顺序或格式无效',
  duplicate_dependency: '重复工具',
  unknown_dependency: '出现未知工具',
  dependency_adjustment: '按权限和候选条件调整工具',
  explicit_intent: '与明确意图冲突，使用本地判断',
  unavailable: '服务暂不可用',
  invalid_response: '返回格式有误',
  unsupported_response: '回答包含未核实的内容',
  ungrounded_detail: '计划外的描述',
  evidence_mismatch: '编号或占位符不一致',
  timeout: '请求超时',
  single_tool_required: '需要一个明确意图',
  invalid_fields: '字段不符合约定',
};

function remoteTrace(t) {
  const m = t.remote;
  if (!m) return '';
  const phases = { ...tools, listen: '倾听', ask_feedback: '请求确认反馈' };
  const route = (items) => esc(items.map((x) => tools[x] || x).join(' → ') || '无工具');
  const fields = (items) => esc(items.map((x) => fieldLabels[x] || x).join('、'));
  const issues = m.issues.map(({ reason }) => {
    const match = reason.match(/^(unconfirmed|conflict)_(.*)$/);
    if (match) return fields([match[2]]) + (match[1] === 'conflict' ? '与本机识别冲突' : '缺少明确依据');
    return esc(issueLabels[reason] || reason);
  });
  const clarification = t.kind === 'clarify' && m.route === 'plan_activity';
  return `<div class="note"><b>DeepSeek · ${m.calls} 次请求 · ${esc(phases[m.route] || '未取得有效意图')}</b>
    <p>原始提议　${m.route ? route(m.proposed) : '未通过校验'}</p>
    ${m.normalized ? `<p>规范顺序　${route(m.normalized)}</p>` : ''}
    <p>实际使用　${route(m.executed)}</p>
    ${m.compose ? `<p>计划回复　${m.compose.fallback ? '核验未通过，采用本机文案' : m.compose.first_valid ? '首次核验通过' : '重试后通过'} · ${m.compose.attempts} 次请求</p>
      <small>仅发送占位符、临时编号和备选标记，具体内容在本机填入。</small>` : ''}
    ${clarification ? '<p>先补充条件，暂不执行规划。</p>' : ''}
    ${m.added?.length ? `<p>程序补充　${route(m.added)}</p>` : ''}
    ${m.removed?.length && !clarification ? `<p>没有执行　${route(m.removed)}</p>` : ''}
    ${m.accepted?.length ? `<p>从原话补充　${fields(m.accepted)}</p>` : ''}
    ${m.confirmed?.length ? `<p>双方一致　${fields(m.confirmed)}</p>` : ''}
    ${m.rejected?.length ? `<p>未采用提议　${fields(m.rejected)}</p>` : ''}
    ${issues.length ? `<small>核验记录　${issues.join('，')}</small>` : ''}</div>`;
}

export function traceDetail(t) {
  if (!t) return '<p class="hint">这段对话还没有运行记录。</p>';
  const proposal = remoteTrace(t);
  return `<div class="detail"><span class="eyebrow">${engines[t.engine]} · ${t.ms} ms</span>
    <h3>${esc(t.question)}</h3><p class="hint">${esc(t.at.slice(0, 19).replace('T', ' '))}　UTC+8 · ${esc(t.id)}</p>${proposal}
    <div class="trace-list">${
      t.trace
        .map(
          (x, i) => `<div class="trace-step">
      <span class="num">${i + 1}</span>
      <div><div class="row"><strong>${tools[x.tool]}</strong><small class="${x.ok ? 'ok' : 'err'}">${x.ok ? '成功' : '未取得结果'} · ${x.ms} ms</small></div>
      <p>${esc(x.summary)}</p>
      <details><summary>${esc(x.tool)}　${esc(x.id)}</summary>
      <pre>${esc(JSON.stringify({ at: x.at, ...x.params, attempts: x.attempts }, null, 2))}</pre></details></div></div>`,
        )
        .join('') || '<p>这一步未调用工具。</p>'
    }</div>
    <div class="note">${esc(t.reply)}</div></div>`;
}

export function logPage(c, id) {
  const turns = [...c.turns].reverse(),
    t = turns.find((x) => x.id === id) || turns[0];
  return (
    subhead(
      c,
      '运行记录',
      '会话最多保留 60 轮，包含当前安排。耗时包含工具调用，不含浏览器绘制。',
      act('export', icon('save', 16) + '导出简化记录', 'secondary') +
        act('archive', icon('branch', 15) + '验证回放', 'primary'),
    ) +
    `<div class="log-layout"><section class="card log-rows">${turns.map((r, i) => act('chooseTrace', `<div class="row"><b>${kinds[r.kind]}</b><small>${r.at.slice(11, 19)}</small></div><span>${esc(r.question)}</span><small>${r.trace.length} 个工具 · ${engines[r.engine]}</small>`, 'log-select ' + (t.id === r.id ? 'selected' : ''), r.id)).join('') || '<p class="padded">暂无记录</p>'}</section>
   <section class="card padded">${traceDetail(t)}</section></div>
   <p class="micro">简化记录只用于排查问题，保留时间、工具名、活动类型、调用次数和编号。聊天原文、位置、日记分数、预测概率与参数核验细节均不导出。完整虚构样例可在「验证回放」查看。</p>`
  );
}

const light = 'residual_Q1_28_day',
  full = 'residual_F6_28_day';
const modelNames = {
  rule_constant: '常数概率',
  rule_yesterday: '仅看昨天',
  rule_smooth7: '七日平滑',
  lr_F6_28_day: '逻辑回归 · 六题 28 天',
  'tree_F6-H_28_day': '树模型 · 六题历史 28 天',
  mlp_F6: '基础神经网络 · 六题',
  residual_B3_28_day: '残差网络 · 三题',
  [light]: '残差网络 · 一题',
  [full]: '残差网络 · 六题',
};
const labModes = { off: '关闭预测', smooth: '七日平滑', light: '一题版', three: '三题对照', full: '六题版' };
const scenarios = { first: '无额外要求', override: '现在精神好', tired: '现在有点累', wet: '预报有雨' };
function reliability(ds, choice) {
  const rows = ds.reliability[choice.model]
    .map((r) => {
      const band = `${Math.round(100 * r.left)}–${Math.round(100 * r.right)}%`;
      const support = `${r.people} 人 · ${r.n.toLocaleString('en-US')} 对`;
      return `<div class="cal-row">
      <div><b>${band}</b><small>${support}</small></div>
      ${
        r.n
          ? `<div class="cal-lines" aria-hidden="true"><i style="width:${100 * r.predicted}%"></i><i style="width:${100 * r.observed}%"></i></div>
      <div class="cal-values"><span><span class="sr-only">平均预测 </span>${pct(r.predicted)}</span><span><span class="sr-only">实际比例 </span>${pct(r.observed)}</span></div>`
          : '<span>无记录</span>'
      }</div>`;
    })
    .join('');
  return `<section class="card padded lab">
    <div class="row"><h2>预测概率与实际比例相符吗？</h2>
    <span class="badge">${choice.model === light ? '一题版' : '六题版'} · ${choice.scheme === 'time' ? '按日期前推' : '按人分组五折'}</span></div>
    <p class="hint">按预测值每 10 个百分点分组。比较同一组里模型给出的平均概率和实际出现低精力的比例。两条线越接近，说明这组的平均预测与观察结果越一致。当前校准误差 ECE 为 ${pct(ds.scores[choice.model].ece)}。</p>
    <div class="cal-key"><span>平均预测</span><span>实际比例</span></div>
    <div class="calibration">${rows}</div>
    <p class="micro">人数与相邻日对数为原始计数，比例沿用开发集逐人等权的口径。一个人可能出现在多组。两端的样本通常较少，不能把某一组的结果当作个人保证。切换上方的验证方式和提醒模型可以更新此图。</p>
    </section>`;
}

function v6Study(data, { v6Scheme, v6Mode }) {
  const panel = data[v6Scheme][v6Mode];
  const device = !!panel.total;
  const fmt = (n) => n.toLocaleString('en-US');
  const models = device
    ? ['六题日记', '加记录可用性', '再加睡眠测量值']
    : ['原版归档', '同流程复训', '新候选'];
  const [base, control, candidate] = panel.rows;
  const text = device
    ? `醒来后假设 30 分钟可取到记录。比较 ${fmt(panel.pairs)} / ${fmt(panel.total)} 个有记录的相邻日对，覆盖 ${((panel.pairs / panel.total) * 100).toFixed(1)}%。`
    : `${panel.people} 人 · ${fmt(panel.pairs)} 对相邻日。原版归档是旧实验成绩，同流程复训把原网络放在本轮训练条件下重跑。`;
  const output = panel.rows
    .map(
      (r, i) => `
    <div class="v6-result">
      <b>${models[i]}</b>
      <dl>
        <div><dt>个人内 AUC ↑</dt><dd>${r.auc.toFixed(4)}</dd></div>
        <div><dt>Brier ↓</dt><dd>${r.brier.toFixed(5)}</dd></div>
        <div><dt>转低命中</dt><dd>${fmt(r.hits)} <small>/ ${fmt(panel.trials)}</small></dd></div>
        <div><dt>误报天数</dt><dd>${fmt(r.fp)}</dd></div>
      </dl>
    </div>`,
    )
    .join('');
  const shift = candidate.auc - control.auc;
  const delta = (number, precision) => (number > 0 ? '+' : '') + number.toFixed(precision);
  const detail = device
    ? `加测量值比仅加可用性的个人内 AUC 变化 ${delta(shift, 4)}，与仅用日记相比，Brier 变化 ${delta(candidate.brier - base.brier, 5)}。`
    : `新候选与同流程复训相比，个人内 AUC 变化 ${delta(shift, 4)}。`;
  const movement = panel.crossings
    ? `在 40% 排序线上，转低命中新增 ${panel.crossings.gained} 天，漏掉 ${panel.crossings.lost} 天原本识别出的转低日。`
    : `相对${device ? '仅用日记' : '同流程复训'}，转低命中变化 ${delta(candidate.hits - (device ? base : control).hits, 0)} 天。`;
  return `<section class="card padded lab v6-panel" aria-label="日记与手环实验">
    <div class="row"><h2>日记和手环能多识别哪些日子？</h2>
      <span class="badge">V6 · 仅开发组</span></div>
    <div class="v6-controls">
      ${label('实验', select('v6Mode', { F6: '六题日记', Q1: '一题日记', '09': '早上 09:00 · 手环', 12: '中午 12:00 · 手环' }, v6Mode))}
      ${label('验证方式', select('v6Scheme', { time: '按日期前推', group: '按人分组五折' }, v6Scheme))}
      <p class="micro">${text}</p>
    </div>
    <div class="v6-results">${output}</div>
    <p class="note"><b>${panel.replace ? '通过采用条件' : device ? '手环仅供实验' : '保留原网络'}</b>　${detail}${movement}</p>
    <p class="micro">个人内 AUC 衡量同一学生的低精力日能否排在普通日之前，0.5 接近随机。Brier 是概率的平均平方误差。转低指昨天至少 3 分、今天至多 2 分。误报统计所有达到排序线、实际未低分的日子。</p>
    <details><summary>怎样比较才公平</summary>
      <p class="hint">按日期前推检验后续日子，按人分组检验新学生。两组验证有重合，需分别阅读。候选须同时通过两种验证、概率误差和转低识别等预设条件。${
        device
          ? '三项方法在同一批可用日上计算。可用性只利用历史记录覆盖和日记概率，再加测量值才用到睡眠时长、效率和醒来时刻等。两时点覆盖不同，不能把得分差全归于时间。'
          : '按日期前推时，原版在过去数据中按人选择训练轮数和调整概率，本轮在过去数据中也按时间选取。按人分组时两套参照相同。候选在每一折训练数据内选择。'
      }本页不会读取个人日记或连接设备。</p>
    </details>
  </section>`;
}

function evaluation(receipt, weight) {
  const { models, deltas } = receipt,
    days = weight === 'day';
  const labels = { constant: '固定概率', rule28: '28 天规则', light: '一题版', full: '六题版' };
  const format = (n) => n.toLocaleString('en-US');
  const rows = Object.entries(labels)
    .map(([key, title]) => {
      const v = models[key];
      const brier = days ? v.brier_day : v.brier;
      const accuracy = days ? v.accuracy_day : v.accuracy;
      return `<div class="held-row">
      <b>${title}</b>
      <span><small>概率误差 ↓</small>${brier.toFixed(5)}</span>
      <span><small>准确率</small>${pct(accuracy)}</span>
      <span><small>个人内 AUC ↑</small>${v.within_auc.toFixed(4)}</span>
      <span class="hit"><small>转低命中（日）</small>${v.hits} / ${v.new_days}</span>
      <span class="hit-track"><i aria-hidden="true" style="width:${v.new_recall * 100}%"></i>${pct(v.new_recall)}</span>
    </div>`;
    })
    .join('');
  const show = (v, n = 5) => (v < 0 ? '−' : '+') + Math.abs(v).toFixed(n);
  const intervals = Object.entries(deltas)
    .map(([k, d]) => {
      const [a, b] = k.split('_vs_');
      return `<div><b>${labels[a]} − ${labels[b]}</b>
        <span>Brier　${show(d.brier_cost)}　[${show(d.brier_lo)}, ${show(d.brier_hi)}]</span>
        <span>AUC　${show(d.auc_gain, 4)}　[${show(d.auc_lo, 4)}, ${show(d.auc_hi, 4)}]</span></div>`;
    })
    .join('');
  return `<section class="card padded lab holdout-panel" aria-label="留出组终评">
      <div class="row"><h2>换一批学生，预测还准吗？</h2><span class="badge">独立留出 · 一次终评</span></div>
      <div class="held-setup"><p class="hint">${receipt.valid_people} 人 · ${format(receipt.complete_pairs)} 对完整相邻日 · ${format(models.light.low)} 次低精力<br>预测次日全天身体精力自评是否为 1 或 2 分，四种方法使用相同记录。</p>
      ${label('误差与准确率', select('weight', { person: '每人等权 · 主分析', day: '每天等权 · 补充' }, weight))}</div>
      <div class="held-grid">${rows}</div>
      <p class="micro">${days ? '每条记录权重相同，记录多的人影响更大。' : '先算每个人的分数再平均，避免记录多的人主导结果。'}概率误差是 Brier 分数，即预测概率与真实结果之差的平方均值。个人内 AUC 只比较同一人不同日的排序，采用有两种状态的 ${models.light.auc_students} 人，0.5 接近随机。</p>
      <p class="note"><b>能提供线索，也会漏掉突变。</b> 两个网络的个人内 AUC 均高于 28 天规则，按人计算的概率误差与规则的差异仍不确定。转低的 516 天中，规则命中更多。概率达到 40% 只在条件相当时优先推荐短版，当前感受仍优先。</p>
      <details><summary>查看差异范围和评价方法</summary>
      <p class="hint">以下始终按人比较。每行依次是概率误差差值、个人内 AUC 差值，括号内为 95% 区间。</p>
      <div class="held-intervals">${intervals}</div>
      <p class="micro">按人配对抽样 2,000 次，区间跨 0 时，尚不能确定哪一方更好。主指标上，两个网络对 28 天规则的区间都跨 0。各项比较未做多重校正。</p>
      <p class="micro">固定概率取开发组基率。规则用最近 28 天低分占比，加入相当于 3 天基率的平滑。命中按天计，转低指前一天 ≥ 3 分、当天 ≤ 2 分。模型和排序线事先锁定。留出学生来自同一数据源，未验证实际活动效果。</p>
      </details>
    </section>`;
}

export function studyPage(c, study, choice, v6, holdout) {
  const ds = study[choice.scheme];
  const one = ds.scores[light],
    six = ds.scores[full];
  const replay = choice.snapshot || study.replay[choice.profile][choice.score - 1];
  const col = choice.situation;
  const list = Object.entries(ds.scores).filter(([k]) => choice.all || Object.hasOwn(modelNames, k));
  list.sort(
    (a, b) => (a[1][choice.metric] - b[1][choice.metric]) * (choice.metric === 'within_auc' ? -1 : 1),
  );
  const numbers = list
    .map(
      ([
        k,
        v,
      ]) => `<tr class="${[light, full].includes(k) ? 'highlight' : ''}"><td title="${esc(k)}">${esc(modelNames[k] || k)}</td>
  <td>${v.brier.toFixed(5)}</td><td>${v.within_auc.toFixed(3)}</td><td>${v.ece.toFixed(4)}</td><td>${v.log_loss.toFixed(4)}</td></tr>`,
    )
    .join('');
  const thresholds = ds.thresholds[choice.model];
  const current =
    thresholds.find((x) => x.threshold === choice.threshold) || thresholds.find((x) => x.threshold === 0.4);
  const rows = Object.entries(labModes)
    .map(([key, v]) => {
      const r = replay[key],
        title = titles[r[col]];
      return `<div class="sim"><div class="row"><b>${v}</b>${r.p !== null ? `<span>${pct(r.p)}</span>` : '<span>无评分</span>'}</div>
       <div class="line-track">${r.p !== null ? `<i style="width:${r.p * 100}%"></i>` : ''}</div>
       <strong>${title}</strong><small>预计 ${r.returns[col]} 返回</small></div>`;
    })
    .join('');
  return (
    subhead(c, '模型对照', '上方模拟使用虚构日记，终评和开发组展示匿名汇总。这里的修改不会影响你的安排。') +
    `<section class="card padded lab"><div class="row"><h2>同一个空档，谁会改变建议？</h2><span class="badge">17:00 – 18:00 · 虚构示例</span></div>
      <div class="lab-fields">${label('更早 14 天', select('profile', { low: '低精力较多', steady: '低精力较少' }, choice.profile))}
      ${label('昨天的身体精力', select('score', { 1: '1 分', 2: '2 分', 3: '3 分', 4: '4 分', 5: '5 分' }, choice.score))}
      ${label('活动目标', select('activity', { walk: '散步', study: '自习', read: '阅读' }, choice.activity))}
      ${label('现在的情况', select('situation', scenarios, choice.situation))}</div>
      <div class="control-header"><b>昨天的其余五项</b>${act('resetInputs', '恢复示例', 'link')}</div>
      <div class="control-fields">${['q2', 'q6_7', 'q3', 'q5', 'q6_6']
        .map((k) => {
          const possible = { ...(k.startsWith('q6') ? bins : scores) };
          delete possible[''];
          return label(qNames[k], select(k, possible, choice[k]));
        })
        .join('')}</div>
      <div class="sim-grid predictions">${rows}</div>
      <p class="micro">蓝条表示全天低精力的预测概率，刻线为 40%。一题版读取身体精力，三题对照加上睡眠和活动时长，六题版再加入专注、情绪和社交时长。${choice.activity !== 'walk' && col === 'wet' ? '阅读和自习均按室内活动处理，降雨不改变顺序。' : '试着只改变情绪，再比较三项预测。'}</p>
      <details><summary>查看输入与计算过程</summary><p class="hint">从早到晚的 15 天身体精力　${replay.q4.join(' · ')}。最后一项为昨天。一题版与六题版使用同一套本地推断程序。三题对照读取预先用该模型算好的 300 组虚构组合，五种方式使用同一规划器。这里只展示输入变化引发的模型响应，不能推断因果关系。</p></details>
    </section>
    ${evaluation(holdout, choice.weight)}
    ${v6Study(v6, choice)}
    <section class="card padded lab"><div class="row"><h2>原版开发集表现</h2>${select('scheme', { group: '按人分组五折', time: '按日期前推' }, choice.scheme, 'aria-label="验证方式"')}</div>
    <p class="hint">${ds.people} 人 · ${ds.pairs.toLocaleString('en-US')} 对相邻日 · ${ds.low.toLocaleString('en-US')} 次低精力 · 逐人等权 · 仅开发组</p>
    <p class="note">一题版 Brier 为 ${one.brier.toFixed(5)}，六题版为 ${six.brier.toFixed(5)}。两者接近。网络比常数基率更能区分总体风险，对同一个人哪天更累的辨别能力有限。个人空间初始关闭预测。开启后默认按前一天的记录自动选择，只填身体精力也能用。</p>
    <div class="row tablebar"><label>排序 ${select('metric', { brier: 'Brier 从低到高', within_auc: '个人内 AUC 从高到低', ece: '校准误差从低到高', log_loss: '对数损失从低到高' }, choice.metric)}</label>
    ${act('allModels', choice.all ? '只看代表模型' : '查看全部 106 种方法', 'link')}</div>
    <div class="overflow"><table><thead><tr><th>方法</th><th>Brier ↓</th><th>个人内 AUC ↑</th><th>ECE ↓</th><th>对数损失 ↓</th></tr></thead><tbody>${numbers}</tbody></table></div>
    <details><summary>如何看这些指标</summary><p class="hint">Brier 是预测概率与 0/1 标签的平均平方误差。个人内 AUC 比较同一个人的低精力日和普通日，只对两类标签都有的人计算，0.5 接近随机排序。ECE 衡量分箱概率与实际低精力率的差距。对数损失对自信的错误惩罚更大。这些指标只评价精力预测，不能证明建议有效。</p></details></section>
    <section class="card padded lab"><div class="row"><h2>开发组的排序线对比</h2>${select('model', { [light]: '一题版', [full]: '六题版' }, choice.model, 'aria-label="阈值模型"')}</div>
    <div class="thresholds">${thresholds.map((x) => act('threshold', Math.round(x.threshold * 100) + '%', x.threshold === current.threshold ? 'primary' : 'secondary', x.threshold)).join('')}</div>
    <div class="sim-grid">${[
      ['触发比例', pct(current.trigger)],
      ['精确率', pct(current.precision)],
      ['召回率', pct(current.recall)],
      ['模拟代价', current.cost.toFixed(4)],
    ]
      .map(([a, b]) => `<div class="sim"><span>${a}</span><strong>${b}</strong></div>`)
      .join('')}</div>
    <p class="micro">精确率指被提醒的日子中，实际低精力的比例。召回率指所有低精力日中被提醒的比例。假设误报代价为 1、漏报为 1.5，取 1 ÷ (1 + 1.5) = 40% 作为排序提醒线。这里只做比较，不会修改使用中的阈值。</p></section>` +
    reliability(ds, choice)
  );
}

export function archivePage(pack, source, record, ordinal) {
  const a = pack.summary;
  const q = pack.quality?.combined;
  const initial = source === 'online',
    fixed = source === 'retest';
  const r = pack.runs[record] || pack.runs[0];
  const step = r.turns[ordinal] || r.turns[0];
  const tabs = Object.fromEntries(
    pack.runs.map((item, i) => [
      i,
      item.case + ' · ' + item.name + (item.repeat ? '　复跑 ' + item.repeat : '　首轮'),
    ]),
  );
  const caption = initial
    ? '真实 DeepSeek 调用，使用虚构人物和情景天气。首轮第 01 题失败，修复前的输出原样保留。'
    : fixed
      ? '这是首次修复时的单题记录，只包含第 01 题的三次执行。'
      : source === 'online_v6'
        ? 'V6 前期 DeepSeek 实测，使用虚构日记和情景天气，仅跑首轮。第 01 和 17 题第一步缺时间，由本机追问。后续改动只做了离线复测。'
        : source === 'online_v2'
          ? '这是 V6 之前的 DeepSeek 实测，使用虚构日记和情景天气。工具链成绩包含程序校验和回退。'
          : '使用真实模型权重、内置情景天气与本地对话。故障题会主动模拟服务不可用。';
  const diagnostics = q
    ? `<p class="micro">首轮标注字段吻合 ${q.slots_ok}/${q.slots_total}。${
        q.remote_turns
          ? `进入在线流程的 ${q.remote_turns} 轮中，原始提议与预期工具顺序一致 ${q.raw_sequence_ok} 轮。单独处理追问、允许独立工具交换顺序后，意图与工具均正确 ${q.intent_and_tools_ok} 轮。${q.host_adjustments ? '程序在 ' + q.host_adjustments + ' 轮中增删了前置工具。' : '各轮均无需增删前置工具。'}另有 ${q.rejected_fields} 项参数提议未采用。${source === 'online_v6' ? `与本机判断一致的字段有 ${q.confirmed_fields} 项，额外采纳新字段 ${q.accepted_turns} 轮。` : ''}`
          : '未调用在线对话。'
      }耗时统计到控制器返回，未计入浏览器绘制。</p>`
    : '';
  return (
    subhead(
      null,
      '验证回放',
      '这些记录来自固定的虚构任务。查看时不会联网或向个人空间写入内容。',
      act('backToLive', icon('back', 16) + '本次会话', 'secondary'),
    ) +
    `<section class="card padded lab">
      <div class="row archive-select">
        ${label(
          '记录来源',
          select(
            'suite',
            {
              offline_v6: 'V6 · 28 题离线',
              online_v6: 'V6 · 28 题 DeepSeek',
              offline_v2: '旧版 · 28 题离线',
              online_v2: '旧版 · 28 题 DeepSeek',
              offline: '历史 · 16 题离线',
              online: '历史 · 16 题 DeepSeek',
              retest: '历史 · 泳池单题复测',
            },
            source,
          ),
        )}
        ${label('任务和轮次', select('sample', tabs, record))}
      </div>
      <div class="sim-grid">${[
        ['首轮通过', a.success + ' / ' + a.unique],
        ['首轮工具链正确', a.correct_tools + ' / ' + a.turns],
        a.repeated
          ? ['复跑通过', a.repeat_success + ' / ' + a.repeated]
          : ['对话请求', a.total_remote_calls + ' 次'],
        ['首轮中位耗时', a.median_ms + ' ms'],
      ]
        .map(([k, v]) => `<div class="sim"><span>${k}</span><strong>${v}</strong></div>`)
        .join('')}</div>
      <p class="micro">${caption}${initial ? ' 20 轮请求了大模型，其中 12 轮原始工具序列符合任务期望。上表展示的是程序核验和回退后的结果。' : ''}</p>
      ${diagnostics}
    </section>
    <div class="log-layout"><section class="card log-rows">
      ${r.turns
        .map((t, i) =>
          act(
            'reviewStep',
            `<div class="row"><b>第 ${i + 1} 步 · ${kinds[t.kind]}</b>
        <small class="${t.errors.length ? 'err' : 'ok'}">${t.errors.length ? '未通过' : '通过'}</small></div>
        <span>${esc(t.question)}</span><small>${t.trace.length} 个工具 · ${engines[t.engine]}</small>`,
            'log-select ' + (i === ordinal ? 'selected' : ''),
            i,
          ),
        )
        .join('')}
      ${initial && r.case === '01' ? act('fixedCase', '查看修复后复测 ' + icon('next', 16), 'link recheck') : ''}
    </section>
    <section class="card padded">
    ${
      step.errors.length
        ? `<p class="error">${
            initial && r.case === '01'
              ? '这轮没有按要求查询天气，首选也不符合预期。泳池在室内，不能由此推出用户只接受室内活动。'
              : '未通过的检查　' + esc(step.errors.join('、'))
          }</p>`
        : ''
    }
    ${traceDetail(step)}</section></div>`
  );
}
