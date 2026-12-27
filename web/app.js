import * as ui from './components.js';

const $ = (s) => document.querySelector(s);
const main = $('#main'),
  dialog = $('#sheet');
const { esc, act, ib, footer } = ui;
let ctx = null,
  page = 'today',
  busy = false,
  study = null,
  v6 = null,
  holdout = null,
  traceId = '',
  diaryDay = '',
  draft = '',
  timer;
const library = {};
const token = () => crypto.getRandomValues(new Uint32Array(4)).join('-');
const pageId = token();
let generation = 0, inFlight = null, retry = null;
const tabs = typeof BroadcastChannel === 'function' ? new BroadcastChannel('campuspause-state') : null;
let refreshSpace = null;
async function syncSpace() {
  if (!ctx || busy || refreshSpace !== ctx.space) return;
  refreshSpace = null;
  const old = ctx;
  const updated = await load(old.space);
  if (ctx !== old || busy || updated.revision === old.revision) return;
  close();
  ctx = updated;
  suite = traceId = diaryDay = draft = '';
  await draw();
}
if (tabs) tabs.onmessage = ({ data }) => {
  refreshSpace = data.space;
  if (data.reset && ctx?.space === data.space) draft = '';
  syncSpace().catch(() => {});
};
let suite = '',
  record = 0,
  ordinal = 0;
async function archive(source, id = 0, step = 0) {
  if (!Object.hasOwn(library, source)) library[source] = await request('/examples/' + source + '.json');
  suite = source;
  record = id;
  ordinal = step;
  return draw();
}
const initialLab = {
  profile: 'low',
  activity: 'walk',
  score: 2,
  q2: 2,
  q3: 3,
  q5: 2,
  q6_7: 2,
  q6_6: 3,
  snapshot: null,
};
const lab = {
  ...initialLab,
  situation: 'first',
  scheme: 'group',
  v6Mode: 'F6',
  v6Scheme: 'time',
  weight: 'person',
  all: false,
  metric: 'brier',
  model: 'residual_Q1_28_day',
  threshold: 0.4,
};
const route = () => (Object.hasOwn(ui.pages, location.hash.slice(1)) ? location.hash.slice(1) : 'today');

function toast(value) {
  const el = $('#toast');
  el.textContent = value;
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (el.hidden = true), 4400);
}

function sheet(title, body) {
  dialog.innerHTML = `<div class="sheet-head row"><h2 id="sheet-title">${esc(title)}</h2>${ib('close', 'close', '关闭')}</div><div class="sheet-body">${body}</div>`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  dialog.querySelector('.sheet-body').scrollTop = 0;
  if ($('#arrange')) adjustFields();
}
const close = () => {
  if (dialog.open) dialog.close();
  dialog.innerHTML = '';
};
const confirmed = (title, text, tag, arg = '', button = '确认') =>
  sheet(
    title,
    `<p>${esc(text)}</p><div class="formfoot">${act('close', '取消', 'secondary')}${act(tag, button, 'primary', arg)}</div>`,
  );
const screens = () => window.matchMedia('(max-width: 850px)').matches;
function scrollChat() {
  const el = $('#messages');
  if (el) el.scrollTop = el.querySelector('.intro') ? 0 : el.scrollHeight;
}

async function request(url, payload) {
  const opts = { headers: { 'X-CampusPause': '1' }, credentials: 'same-origin', cache: 'no-store' };
  if (payload) {
    opts.method = 'POST';
    opts.body = JSON.stringify(payload);
    opts.headers['Content-Type'] = 'application/json';
  }
  const result = await fetch(url, opts);
  const data = await result.json();
  if (!result.ok) throw Object.assign(new Error(data.error || '操作未完成'), { status: result.status });
  return data;
}
const load = (space) => request('/api/state?space=' + space);
async function draw(top = false) {
  if (!ctx) return;
  page = route();
  if (page === 'study' && !study) {
    [study, v6, holdout] = await Promise.all([
      request('/study.json'),
      request('/v6.json'),
      request('/holdout.json'),
    ]);
    if (route() !== 'study') return;
  }
  ui.header(ctx, page);
  const render = {
    today: () => ui.today(ctx, draft),
    diary: () => ui.diaryPage(ctx, diaryDay),
    logs: () => (suite ? ui.archivePage(library[suite], suite, record, ordinal) : ui.logPage(ctx, traceId)),
    study: () => ui.studyPage(ctx, study, lab, v6, holdout),
  };
  const keepDetails = page === 'study' && $('.holdout-panel details')?.open;
  main.className = 'wrap page-' + page;
  main.innerHTML = render[page]();
  if (keepDetails) $('.holdout-panel details').open = true;
  scrollChat();
  if (top) window.scrollTo(0, 0);
}
async function go(target) {
  close();
  if (route() === target) await draw(true);
  else location.hash = target;
}
async function command(op, args = {}) {
  const key = JSON.stringify([op, ctx.revision, ctx.space, args]);
  const id = retry?.key === key ? retry.id : token();
  const operation = { revision: ctx.revision, space: ctx.space, page_id: pageId, request_id: id };
  inFlight = operation;
  try {
    const updated = await request('/api/change', { op, ...operation, ...args });
    if (operation !== inFlight || ctx.space !== operation.space || updated.space !== ctx.space)
      throw Object.assign(new Error(), { cancelled: true });
    ctx = updated;
    retry = null;
    tabs?.postMessage({space: ctx.space, reset: ['new','erase'].includes(op)});
    return ctx;
  } catch (e) {
    if (operation === inFlight && !e.status && !e.cancelled) retry = {key, id};
    throw e;
  } finally {
    if (inFlight === operation) inFlight = null;
  }
}
async function update(op, args, notice, after) {
  await command(op, args);
  close();
  if ((op === 'chat' && args.text === draft) || op === 'new' || op === 'example' || op === 'erase')
    draft = '';
  if (op === 'new' || op === 'erase' || op === 'example') traceId = diaryDay = '';
  await draw();
  if (notice) toast(notice);
  if (after) await after();
}

async function task(fn) {
  if (busy) return;
  const epoch = ++generation;
  busy = true;
  document.body.setAttribute('aria-busy', 'true');
  const delay = setTimeout(() => {
    if (epoch !== generation) return;
    if ($('#messages') && !dialog.open) {
      $('#messages').insertAdjacentHTML(
        'beforeend',
        '<div class="working" id="working">正在回复…</div>',
      );
      scrollChat();
    }
    document.body.classList.add('pending');
  }, 250);
  try {
    await fn();
  } catch (e) {
    if (epoch !== generation || e.cancelled) return;
    if (e.status === 409) {
      close();
      ctx = await load(ctx.space);
      draft = diaryDay = traceId = '';
      retry = null;
      await draw();
    }
    const msg = e.status ? e.message : '连接中断，请检查本机服务并刷新页面。';
    if (dialog.open) {
      dialog.querySelector('.error')?.remove();
      dialog
        .querySelector('.sheet-body')
        .insertAdjacentHTML('afterbegin', `<div class="error" role="alert">${esc(msg)}</div>`);
      dialog.querySelector('.sheet-body').scrollTop = 0;
    } else toast(msg);
  } finally {
    clearTimeout(delay);
    if (epoch !== generation) return;
    busy = false;
    document.body.classList.remove('pending');
    document.body.removeAttribute('aria-busy');
    $('#working')?.remove();
    syncSpace().catch(() => {});
  }
}

async function say(text) {
  if (!text.trim()) return;
  await update('chat', { text }, '', async () => {
    const last = ctx.turns.at(-1);
    if (last.draft?.day) diaryDay = last.draft.day;
    $('#updates').textContent = last.reply;
    if (last.kind === 'preview' && page === 'today') {
      const result = $('.dialogue:last-child .comparison-result');
      result?.focus({ preventScroll: true });
      result?.scrollIntoView({ block: 'center', behavior: 'instant' });
      scrollChat();
    } else if (last.kind === 'diary' && last.draft && last.draft.day !== ctx.day && ctx.focus?.task !== 'review') sheet('核对日记草稿', ui.diaryDraft(ctx, last.draft));
    else if (last.kind === 'confirm' && ctx.current)
      sheet('核对活动反馈', ui.feedbackForm(ui.activeTurn(ctx), last.reason, last.choice,last.followup_feeling));
    else if (page === 'today' && !screens()) $('#question')?.focus({ preventScroll: true });
  });
}
function adjustFields() {
  const form = $('#arrange'),
    k = form.elements.activity.value;
  form.elements.taskMinutes.required = !!form.elements.taskName.value;
  form.elements.taskMinutes.disabled = !form.elements.taskName.value;
  form.elements.taskTiming.disabled = !form.elements.taskName.value;
  const title = $('.custom-title');
  title.hidden = k !== 'custom';
  form.elements.custom_title.required = k === 'custom';
  const fields = form.elements;
  const named = k !== 'auto';
  fields.alternative.disabled = fields.policy.value === 'only';
  $('.alternative-field').hidden = fields.alternative.disabled;
  const swim = k === 'swim' || (!fields.alternative.disabled && fields.alternative.value === 'swim');
  $('.pool-status').hidden = !swim;
  fields.pool.disabled = !swim;
  $('.journey-editor').hidden = !named && !swim;
  for (const elem of form.querySelectorAll('.pool-hours')) elem.hidden = !swim;
  fields.walk_loop.disabled = k !== 'walk';
  $('.walk-choice').hidden = k !== 'walk';
  fields.latest.disabled = !named;
  fields.shorter.disabled = !named;
  fields.duration.required = !!fields.shorter.value && named;
  fields.shorter.max = fields.duration.value ? Math.max(0, Number(fields.duration.value) - 1) : 719;
  for (const pair of [
    ['outbound', 'inbound', 'travel'],
    ['before', 'after', 'prep'],
    ['gateOpen', 'gateClose', null],
  ]) {
    const [a, b, total] = pair;
    const off = total ? !named : !swim;
    const used = !off && !!(fields[a].value || fields[b].value);
    for (const id of [a, b]) {
      fields[id].disabled = off;
      fields[id].required = used;
    }
    if (total) {
      const prev = fields[total].readOnly;
      fields[total].readOnly = used;
      if (used)
        fields[total].value =
          fields[a].value && fields[b].value ? Number(fields[a].value) + Number(fields[b].value) : '';
      else if (prev) fields[total].value = '';
      fields[total].title = used ? '分段自动合计，请在下方修改' : '';
    }
  }
  fields.gateClose.setCustomValidity(
    swim && fields.gateClose.value && fields.gateOpen.value >= fields.gateClose.value
      ? '请核对同一天的开放时段'
      : '',
  );
  const d = {
    swim: [40, 20, 30],
    walk: [null, 10, 0],
    auto: [null, null, null],
    rest: [15, 0, 0],
    study: [25, 0, 0],
    review: [10, 0, 0],
    pause: [5, 0, 0],
    custom: [25, 0, 0],
    run: [20, 10, 10],
    gym: [30, 10, 15],
    badminton: [30, 10, 10],
    basketball: [30, 10, 10],
    meal: [25, 10, 0],
    coffee: [15, 10, 0],
    cycle: [25, 10, 5],
    chat: [15, 0, 0],
    read: [20, 0, 0],
    stretch: [10, 0, 0],
    music: [10, 0, 0],
  }[k];
  for (const [i, key] of ['duration', 'travel', 'prep'].entries()) {
    const el = form.elements[key];
    el.placeholder = d[i] == null ? (k === 'walk' ? '10 或 20' : '自动') : '默认 ' + d[i];
    el.disabled = k === 'auto';
  }
  $('#estimate').textContent =
    k === 'auto'
      ? '自动选择时按各项活动的默认时长和开销计算。'
      : k === 'walk'
        ? '时长留空会比较大圈与小圈。填入时长则按你的指定时长安排。'
        : k === 'study' || k === 'read'
          ? `时长留空会比较 10 分钟短版和 ${d[0]} 分钟常规版。填入时长则按指定时长安排。`
          : '留空按默认分钟数计算。可填 0 表示没有往返或准备开销。';
}
function download() {
  const blob = new Blob([JSON.stringify(ui.exportLog(ctx), null, 2)], { type: 'application/json' });
  const href = URL.createObjectURL(blob),
    a = document.createElement('a');
  a.href = href;
  a.download = `campuspause-${ctx.space}-events.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 5000);
}
async function changeSpace(arg) {
  if (ctx.space === arg) return;
  retry = null;
  close();
  ctx = await load(arg);
  suite = traceId = diaryDay = draft = '';
  await draw(true);
}
function compareSample({ profile, activity, score: q4, q2, q3, q5, q6_7, q6_6 }) {
  return request('/api/compare', { profile, activity, q4, q2, q3, q5, q6_7, q6_6 });
}
async function click(id, arg) {
  const current = ui.activeTurn(ctx),
    t = ctx.turns.find((r) => r.id === arg);
  switch (id) {
    case 'space':
      return changeSpace(arg);
    case 'close':
      return close();
    case 'settings':
      return sheet('设置与隐私', ui.settings(ctx));
    case 'examples':
      return sheet('选择体验示例', ui.exampleList());
    case 'example':
      return update('example', { name: arg }, '已载入虚构示例');
    case 'preference': {
      const [action, value] = arg.split('-');
      const args = { action };
      if (action === 'confirm') args.confirmed = true;
      if (action === 'choose') {
        args.field = ['solo','together'].includes(value) ? 'company' : 'length';
        args.value = value;
      }
      if (action === 'delete') args.field = value;
      await command('preference', args);
      if (dialog.open && $('#preferences')) {
        $('#preferences').outerHTML = ui.preferencePanel(ctx);
        const next = $('#preferences [data-arg="confirm"]') || $('#preferences button');
        next?.focus();
      }
      await draw();
      if (action === 'confirm') toast('已确认，将在本机保留 30 天。');
      if (action === 'delete' || action === 'disable') toast('已删除。');
      return;
    }
    case 'clearMemory':
      return update('clear_chat_memory', {}, '已清除闲聊引用，开关保持原状。');
    case 'new':
      return update('new', {}, '已开启新对话，保留日记与反馈', () => $('#question')?.focus());
    case 'beginReview':
      await go('today');
      return say('边聊边记今天吧。');
    case 'say':
      return say(arg);
    case 'demoAdjust': {
      if (ctx.space !== 'demo' || ctx.example !== 'agenda') return;
      if (arg === 'full') {
        await command('settings', { values: { mode: 'full' } });
        return say('使用六题预测，按刚才的条件重新安排。');
      }
      if (arg === 'rain') {
        await command('settings', { values: { source: 'rain' } });
        return say('切换为雨天示例，不指定长短，恢复自动排序，重新安排。');
      }
      break;
    }
    case 'addBlock': {
      const list = $('#fixed-list');
      if (list.children.length >= 8) return toast('同一天最多支持八项固定事项');
      list.insertAdjacentHTML('beforeend', ui.fixedRow());
      list.lastElementChild.querySelector('select').focus();
      break;
    }
    case 'jump':
      return $('#current-plan')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    case 'form':
      return sheet('填写活动条件', ui.formFields(ctx));
    case 'feedback':
      if (current) return sheet('反馈执行情况', ui.feedbackForm(current, ...(arg || '').split('/')));
      break;
    case 'timeline':
      if (current) return sheet('逐段时间', ui.timeline(current));
      break;
    case 'trialOptions':
      if (current) return sheet('先试算变化', ui.trialOptions(ctx, current));
      break;
    case 'trial': {
      const questions = {
        meeting: '试算组会延长15分钟',
        deadline: '试算提前10分钟返回',
        baseline: '试算关闭预测的情况',
        rain: '试算下雨',
        tired: '试算感觉很累',
        fresh: '试算精神很好',
      };
      if (current && Object.hasOwn(questions, arg)) return say(questions[arg]);
      break;
    }
    case 'reviewPreview':
      if (t?.preview?.can_apply && t === ctx.turns.at(-1) && t.preview.base_id === ctx.current) {
        const p = t.preview;
        const status = p.after.kind
          ? '试算将安排' + p.after.title + '，预计 ' + p.after.return_at + ' 返回。'
          : '新时段暂时排不下活动，确认后会撤下原安排。';
        return confirmed(
          '确认这次改约',
          p.label + '。' + status + '确认后按新时段重新核对，天气或时间的变化可能影响结果。',
          'applyPreview',
          arg,
          '确认改约',
        );
      }
      break;
    case 'applyPreview':
      return update('apply_preview', { trial_id: arg, confirmed: true }, '已重新核对安排');
    case 'why':
      if (current) return sheet('安排依据', ui.why(current));
      break;
    case 'backup':
      if (current?.plan.backup) return sheet('改选备选活动', ui.formFields(ctx, current.plan.backup));
      break;
    case 'queryDetail':
      if (!t || t.outdated) return;
      if (t.kind === 'weather') return sheet('单独查询 · 逐小时天气', ui.weatherDetails(ctx, t));
      if (t.kind === 'energy') return sheet('单独查询 · 全天低精力概率', ui.energyDetails(ctx, t));
      return;
    case 'energy':
      return sheet('全天低精力概率', ui.energyDetails(ctx, t));
    case 'weather':
      return sheet('逐小时天气', ui.weatherDetails(ctx, t));
    case 'trace':
      return sheet('这一轮的调用记录', ui.traceDetail(t));
    case 'chooseTrace':
      traceId = arg;
      await draw();
      if (screens()) $('.log-layout>.padded').scrollIntoView({ block: 'start' });
      break;
    case 'export':
      return download();
    case 'archive':
      return archive('offline_v6');
    case 'reviewStep':
      return archive(suite, record, Number(arg));
    case 'backToLive':
      suite = '';
      return draw();
    case 'fixedCase':
      return archive('retest', 0, 1);
    case 'resume':
      return update('resume',{confirmed:true},'已按今天剩余的时间重算');
    case 'editDraft':
      if (!ctx.drafts?.[arg]) return;
      if (ctx.paused?.[arg]) await update('draft',{day:arg,action:'resume'});
      if (page === 'diary') {
        diaryDay = arg;
        return draw();
      }
      return sheet('核对日记草稿',ui.diaryDraft(ctx,ctx.drafts[arg]));
    case 'pauseDraft':
      return update('draft',{day:arg,action:'pause'},'草稿已暂停，未保存的内容不参与预测');
    case 'discardDraft':
      return confirmed('放弃这份草稿？','只清除 '+arg+' 未保存的草稿。已保存的日记不受影响。','doDiscardDraft',arg,'放弃草稿');
    case 'doDiscardDraft':
      return update('draft',{day:arg,action:'discard'},'已放弃草稿');
    case 'draft':
      if (t?.draft) return sheet('核对日记草稿', ui.diaryDraft(ctx, t.draft));
      break;
    case 'giveState': {
      const input = $('#question');
      input.placeholder = '例如，今天专注程度 … 分，情绪精力 … 分';
      input.focus();
      return;
    }
    case 'recordToday':
      diaryDay = ctx.day;
      return go('diary');
    case 'day':
      diaryDay = arg;
      await draw();
      if (screens()) $('#editor').scrollIntoView({ block: 'start' });
      break;
    case 'predict':
      if (ctx.settings.mode === 'off') return sheet('开启预测', ui.settings(ctx));
      await say(ctx.diary.some((v) => v.day === ctx.day) ? '看看明天的精力预测' : '看看今天的精力预测');
      return sheet('日记预测', ui.energyDetails(ctx, ctx.turns.at(-1)));
    case 'delete':
      return confirmed(
        '删除这天的回顾',
        '将删除 ' + arg + ' 的日记，只需重新核对用到这条记录的安排。',
        'doDelete',
        arg,
        '确认删除',
      );
    case 'doDelete':
      return update('delete_entry', { day: arg }, '已删除这天的回顾');
    case 'erase':
      return confirmed(
        '清空个人数据',
        '删除此浏览器对应的本机日记、反馈、跨天偏好及当前会话。这项操作无法撤销。',
        'doErase',
        '',
        '确认清空',
      );
    case 'doErase':
      return update('erase', { confirmed: true }, '已清空个人空间');
    case 'diary':
    case 'study':
    case 'today':
      return go(id);
    case 'compareReading': {
      // Fixed example only. Never pass the current workspace's diary into this endpoint.
      const sample = { ...initialLab, activity: 'read', score: 3, q5: 3, situation: 'first' };
      sample.snapshot = await compareSample(sample);
      Object.assign(lab, sample);
      return go('study');
    }
    case 'resetInputs':
      Object.assign(lab, initialLab, { situation: 'first' });
      return draw();
    case 'allModels':
      lab.all = !lab.all;
      return draw();
    case 'threshold':
      lab.threshold = Number(arg);
      return draw();
  }
}

async function sendForm(form) {
  const el = form.elements,
    f = Object.fromEntries(new FormData(form));
  switch (form.id) {
    case 'composer':
      return say(f.text);
    case 'arrange':
      for (const key of ['duration', 'prep', 'travel', 'buffer']) {
        if (f[key]) f[key] = Number(f[key]);
        else delete f[key];
      }
      {
        f.legs = {};
        for (const name of ['outbound', 'inbound', 'before', 'after']) {
          if (f[name]) f.legs[name] = Number(f[name]);
          delete f[name];
        }
        if (f.gateOpen && f.gateClose) f.pool_hours = { start: f.gateOpen, end: f.gateClose };
        else if (ctx.facts.pool_hours) f.pool_hours = null;
        delete f.gateOpen;
        delete f.gateClose;
        f.no_backup = f.policy === 'only';
        f.exclusive = f.policy !== 'auto' && f.activity !== 'auto';
        delete f.policy;
        if (!f.walk_loop) delete f.walk_loop;
        if (f.shorter) f.shorter = Number(f.shorter);
        else {
          delete f.shorter;
          if (ctx.facts.shorter) f.clear_shorter = true;
        }
        const blocks = [...form.querySelectorAll('.fixed-row')].map((row) => ({
          name: row.querySelector('[name=fixedName]').value,
          start: row.querySelector('[name=fixedStart]').value,
          end: row.querySelector('[name=fixedEnd]').value,
        }));
        const task = f.taskName
          ? { name: f.taskName, duration: Number(f.taskMinutes), before: f.taskTiming === 'before' }
          : null;
        if (blocks.length || task || ctx.facts.agenda)
          f.agenda =
            blocks.length || task
              ? {
                  blocks,
                  task,
                  after: f.slotTiming === 'after',
                  before: f.slotTiming === 'before',
                  prefer_before: f.slotTiming === 'prefer_before',
                }
              : null;
        for (const name of [
          'fixedName',
          'fixedStart',
          'fixedEnd',
          'taskName',
          'taskMinutes',
          'taskTiming',
          'slotTiming',
        ])
          delete f[name];
      }
      if (f.activity !== 'custom') delete f.custom_title;
      if (!f.alternative || f.alternative === f.activity) delete f.alternative;
      if (f.activity !== 'swim' && f.alternative !== 'swim') delete f.pool;
      return update('arrange', { facts: f }, '', () => go('today'));
    case 'diary':
      for (const k of Object.keys(f)) {
        if (!f[k]) delete f[k];
        else if (k !== 'day') f[k] = Number(f[k]);
      }
      diaryDay = f.day;
      const saved = ctx.diary.find(row => row.day === f.day);
      const clear = Object.keys(saved || {}).filter(k => k.startsWith('q') && !(k in f) && form.elements[k]?.dataset.cleared);
      return update('entry', {row:f, clear, draft_version:ctx.draft_versions?.[f.day] ?? null}, '',async ()=>{
        const t=ctx.turns.at(-1);
        if(t?.refreshed && ctx.current===t.plan?.id) {
          if(page!=='today') await go('today');
          toast('回顾已保存，明天的安排已重新核算');
        } else toast(ctx.needs_review ? '回顾已保存，原安排的依据有变化，请重新核对。' : '回顾已保存。');
      });
    case 'feedback':
      if (f.reason !== 'done') delete f.followup_feeling;
      return update('feedback', { ...f, confirmed: true }, '已记录反馈');
    case 'settings': {
      const remember = el.remember?.checked;
      const values = { city: f.city, source: f.source, mode: el.forecast.checked ? f.mode : 'off', online: el.online.checked, chat_memory: el.online.checked && el.chat_memory.checked };
      await command('settings', { values });
      if (remember !== undefined && ctx.remember !== remember)
        await command('remember', { enabled: remember });
      close();
      await draw();
      if (page === 'today' && ctx.facts.start && ctx.facts.end && !ctx.current) {
        sheet(
          '设置已保存',
          `<p>原安排已失效。可以用新设置重新计算这段空档。</p><div class="formfoot">${act('close', '暂不计算', 'secondary')}${act('say', '重新计算', 'primary', '请按刚才的条件重新安排。')}</div>`,
        );
      } else toast('设置已保存');
      break;
    }
  }
}

document.addEventListener('toggle', (e) => {
  if (e.target.matches('.first-guide') && e.target.open) {
    const chat = $('#messages');
    if (chat) chat.scrollTop = chat.scrollHeight;
  }
}, true);
document.addEventListener('click', (e) => {
  const button = e.target.closest('[data-act]');
  if (button && !button.disabled) {
    if (busy && inFlight && button.dataset.act === 'space' && ctx.space !== button.dataset.arg) {
      const cancel = inFlight;
      inFlight = null;
      ++generation;
      busy = false;
      task(async () => {
        await request('/api/change', { op: 'cancel_request', ...cancel });
        await changeSpace(button.dataset.arg);
      });
    } else if (button.dataset.act === 'removeBlock') {
      if (!busy) button.closest('.fixed-row').remove();
    } else if (button.dataset.act === 'close') close();
    else task(() => click(button.dataset.act, button.dataset.arg));
  }
});
document.addEventListener(
  'invalid',
  (e) => {
    const details = e.target.closest('details');
    if (details) details.open = true;
  },
  true,
);
document.addEventListener('input', (e) => {
  if (e.target.id === 'question') draft = e.target.value;
  if (
    e.target.form?.id === 'arrange' &&
    ['duration', 'shorter', 'outbound', 'inbound', 'before', 'after', 'gateOpen', 'gateClose'].includes(
      e.target.name,
    )
  )
    adjustFields();
});
document.addEventListener('change', (e) => {
  const el = e.target;
  if (el.form?.id === 'feedback' && el.name==='reason' && el.form.elements.followup_feeling) {
    el.form.elements.followup_feeling.closest('label').hidden=el.value!=='done';
  }
  if (el.form?.id === 'arrange') {
    const fields = el.form.elements;
    if (el.name === 'activity') {
      for (const k of ['duration', 'prep', 'travel', 'outbound', 'inbound', 'before', 'after', 'shorter'])
        fields[k].value = '';
      fields.walk_loop.value = 'any';
      fields.latest.value = 'none';
      fields.walk_loop.querySelector('option[value=""]')?.remove();
      el.form.querySelector('.loop-costs')?.remove();
    }
    if (el.name === 'when') {
      fields.gateOpen.value = fields.gateClose.value = '';
      fields.pool.value = 'unknown';
      fields.feeling.value = 'unknown';
      if (fields.activity.value === 'walk' && (ctx.facts.walk_choices?.length || ctx.facts.walk_history)) {
        fields.walk_loop.value = 'any';
        fields.duration.value = fields.shorter.value = '';
        fields.preference.value = 'auto';
        fields.walk_loop.querySelector('option[value=""]')?.remove();
        el.form.querySelector('.loop-costs')?.remove();
      }
      fields.taskName.value = fields.taskMinutes.value = '';
      fields.slotTiming.value = 'any';
      $('#fixed-list').replaceChildren();
      el.form.querySelector('.pending-hint')?.remove();
      toast('已换日期，请重新确认当日固定事项、体感和场地时间。');
    }
    if (el.name === 'walk_loop') {
      const saved = fields.when.value === (ctx.facts.when || 'today');
      fields.duration.value = saved
        ? el.value === ''
          ? (ctx.facts.duration ?? '')
          : (ctx.facts.walk_minutes?.[el.value] ?? ctx.facts.walk_history?.[el.value] ?? '')
        : '';
      fields.shorter.value = '';
      fields.preference.value =
        el.value === ''
          ? ctx.facts.preference || 'auto'
          : el.value === 'short_walk'
            ? 'short'
            : el.value === 'long_walk'
              ? 'long'
              : 'auto';
    }
    if (el.name === 'duration' && fields.walk_loop.value === '' && Number(el.value) !== ctx.facts.duration)
      fields.walk_loop.value = 'any';
    if (el.name === 'policy' && el.value === 'only') fields.alternative.value = '';
    if (el.name === 'alternative' || el.name === 'activity' || el.name === 'policy') {
      if (fields.alternative.value === fields.activity.value) fields.alternative.value = '';
      if (fields.activity.value !== 'swim' && fields.alternative.value !== 'swim') {
        fields.gateOpen.value = fields.gateClose.value = '';
        fields.pool.value = 'unknown';
      }
    }
    adjustFields();
  } else if (el.form?.id === 'settings' && el.name === 'online') {
    el.form.querySelector('#chat-consent').hidden = !el.checked;
    el.form.chat_memory.disabled = !el.checked;
    if (!el.checked) el.form.chat_memory.checked = false;
  } else if (el.form?.id === 'settings' && ['forecast', 'mode'].includes(el.name)) {
    const advanced = el.form.querySelector('.mode-preference');
    advanced.hidden = !el.form.forecast.checked;
    if (!el.form.forecast.checked) el.form.mode.value = 'auto';
    advanced.querySelector('summary').textContent = '高级设置 · ' + ui.modes[el.form.mode.value];
  } else if (el.form?.id === 'diary' && el.name === 'day' && el.value && el.validity.valid) {
    diaryDay = el.value;
    task(draw);
  } else if (el.closest('.archive-select')) {
    if (el.name === 'suite') task(() => archive(el.value));
    if (el.name === 'sample') task(() => archive(suite, Number(el.value)));
  } else if (page === 'study' && el.closest('.lab') && Object.hasOwn(lab, el.name)) {
    task(async () => {
      const trial = {
        ...lab,
        [el.name]: ['score', 'q2', 'q3', 'q5', 'q6_6', 'q6_7'].includes(el.name)
          ? Number(el.value)
          : el.value,
      };
      if (Object.hasOwn(initialLab, el.name)) trial.snapshot = await compareSample(trial);
      Object.assign(lab, trial);
      await draw();
      document.querySelector(`.lab [name="${el.name}"]`)?.focus({ preventScroll: true });
    });
  }
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  task(() => sendForm(e.target));
});
document.addEventListener('change', e => {
  if (e.target.form?.id === 'diary' && e.target.matches('select')) {
    e.target.dataset.cleared = e.target.value === '' ? 'yes' : '';
  }
});
document.addEventListener('keydown', (e) => {
  if (e.target.id === 'question' && !e.isComposing && e.key === 'Enter' && !e.shiftKey && e.keyCode !== 229) {
    e.preventDefault();
    e.target.form.requestSubmit();
  }
});
dialog.addEventListener('click', (e) => {
  if (e.target === dialog) {
    const r = dialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close();
  }
});
dialog.addEventListener('cancel', (e) => {
  e.preventDefault();
  close();
});
window.addEventListener('hashchange', () => {
  close();
  $('#toast').hidden = true;
  suite = '';
  draw(true);
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted) location.reload();
});
async function start() {
  try {
    ctx = await load('demo');
    await draw();
  } catch (e) {
    main.innerHTML =
      '<section class="card padded"><h2>暂时无法打开本机助手</h2><p>请确认本机服务正在运行、浏览器允许本地 Cookie，并重新打开启动时显示的网址。</p><a href="/">重新连接</a></section>';
    console.error(e.message);
  }
}
start();
