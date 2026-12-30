'use strict';
const $ = (id) => document.getElementById(id);
const icons = {
  layout: 'M3 4h18v16H3zM3 10h18M10 10v10',
  history: 'M3 4v5h5M3 9a9 9 0 1 1 1 8M12 7v5l3 2',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3M12 17h.1',
  moon: 'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  folder: 'M3 5h7l2 2h9v13H3zM3 10h18',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  sliders: 'M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z',
  play: 'M6 4l13 8-13 8z',
  files: 'M8 3h8l4 4v11H8zM15 3v5h5M4 7v14h12',
  fold: 'M5 6h14M5 18h14M9 10l3 3 3-3',
  refresh: 'M20 4v6h-6M4 20v-6h6M4 10a8 8 0 0 1 16 0M20 14a8 8 0 0 1-16 0',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6',
  pulse: 'M2 12h5l3-8 4 16 3-8h5',
  expand: 'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6',
  copy: 'M8 8h12v13H8zM16 5V3H4v13h1',
  report: 'M5 3h10l4 4v14H5zM9 12h6M9 16h6M14 3v5h5',
  scan: 'M3 8V4h5m8 0h5v4M3 16v4h5m8 0h5v-4M7 12l3 3 7-7',
  x: 'M6 6l12 12M18 6 6 18',
  next: 'M9 6l6 6-6 6',
  down: 'M6 9l6 6 6-6',
  ok: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M7 12l3 3 7-7',
  shield: 'M12 2 4 5v6q0 7 8 11 8-4 8-11V5Z M8 12l3 3 5-6',
  bulb: 'M9 18h6m-5 3h4M9 15C9 12 5 12 5 8a7 6 0 1 1 14 0c0 4-4 4-4 7z',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  code: 'M8 6l-6 6 6 6m8-12 6 6-6 6M14 4l-4 16',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3',
  compare: 'M5 3v13a3 3 0 1 0 1 0M5 3l3 3M5 3 2 6M18 21V8a3 3 0 1 0-1 0M18 21l3-3m-3 3-3-3',
};
function icon(name, size = 17) {
  const ns = 'http://www.w3.org/2000/svg',
    svg = document.createElementNS(ns, 'svg'),
    p = document.createElementNS(ns, 'path');
  for (const [key, val] of Object.entries({
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': 1.8,
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': true,
  }))
    svg.setAttribute(key, val);
  p.setAttribute('d', icons[name]);
  svg.append(p);
  return svg;
}
function el(tag, cls, ...children) {
  const e = document.createElement(tag);
  e.className = cls;
  e.append(...children);
  return e;
}
const span = (cls, ...children) => el('span', cls, ...children),
  gap = () => span('spacer');
function button(cls, fn, ...label) {
  const b = el('button', cls, ...label);
  b.onclick = fn;
  return b;
}
function fileIcon(path) {
  if (!path.endsWith('.py')) return icon(path.endsWith('.md') ? 'report' : 'code', 16);
  const svg = icon('code', 16);
  svg.setAttribute('stroke', 'none');
  svg.replaceChildren();
  for (const [fill, angle] of [
    ['#3985bd', 0],
    ['#ecb311', 180],
  ]) {
    const p = document.createElementNS(svg.namespaceURI, 'path');
    p.setAttribute(
      'd',
      'M6 7V4Q6 1 12 1T18 4V9Q18 12 15 12H9Q5 12 5 16V18H4Q1 18 1 12T4 7H12V6H6ZM9 3a1 1 0 1 0 .1 0',
    );
    p.setAttribute('fill-rule', 'evenodd');
    p.setAttribute('fill', fill);
    p.setAttribute('transform', 'rotate(' + angle + ' 12 12)');
    svg.append(p);
  }
  return svg;
}
document.querySelectorAll('[data-i]').forEach((e) => e.replaceWith(icon(e.dataset.i)));
const tone = { 高: 'high', 中: 'mid', 低: 'low' },
  base = (p) => p.split('/').pop();
let state,
  result,
  active = '',
  source = '',
  current = null,
  filter = '',
  busy = false,
  seq = 0,
  stale = false,
  toastTimer;
const folded = new Set();
async function api(path, data) {
  const r = await fetch(
    path === 'review' ? '/api/review' : '/api/' + path,
    data
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
      : {},
  );
  const j = await r.json();
  if (!j.ok) throw Error(j.error);
  return j;
}
function toast(msg) {
  $('toast').textContent = msg;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('toast').hidden = true), 3500);
}
function modal(title, ...items) {
  $('title').textContent = title;
  $('body').replaceChildren(...items);
  $('body').scrollTop = 0;
  if (!$('modal').open) $('modal').showModal();
}
const closeModal = () => $('modal').close();
$('close').onclick = closeModal;
$('modal').onclick = (e) => {
  if (e.target !== $('modal')) return;
  const rect = $('modal').getBoundingClientRect();
  const outside =
    e.clientX < rect.left ||
    e.clientX > rect.right ||
    e.clientY < rect.top ||
    e.clientY > rect.bottom;
  if (outside) closeModal();
};
function theme(dark) {
  document.documentElement.classList.toggle('dark', dark);
  $('theme').replaceChildren(icon(dark ? 'sun' : 'moon'));
}
theme(localStorage.theme === 'dark');
$('theme').onclick = () => {
  localStorage.theme = document.documentElement.classList.contains('dark') ? 'light' : 'dark';
  theme(localStorage.theme === 'dark');
};
function switchTab(name) {
  $('board').dataset.view = name;
  for (const b of $('switcher').children) b.classList.toggle('on', b.dataset.tab === name);
}
for (const b of $('switcher').children) b.onclick = () => switchTab(b.dataset.tab);
$('zoom').onclick = () => $('board').classList.toggle('focus');
$('home').onclick = () => {
  $('board').classList.remove('focus');
  switchTab('center');
  filter = '';
  drawIssues();
};
document.addEventListener('keydown', (e) => {
  if ($('modal').open) return;
  if (e.key === 'Escape') $('board').classList.remove('focus');
  if (e.key === '/' && e.target.tagName !== 'INPUT') {
    e.preventDefault();
    switchTab('left');
    $('search').focus();
  }
});
function tree() {
  const q = $('search').value.trim().toLowerCase(),
    root = new Map(),
    dirs = new Set();
  for (const path of state.files) {
    if (!path.toLowerCase().includes(q)) continue;
    let node = root,
      prefix = '';
    for (const part of path.split('/')) {
      prefix += part;
      if (!node.has(part)) node.set(part, prefix === path ? path : new Map());
      node = node.get(part);
      if (node instanceof Map) dirs.add(prefix);
      prefix += '/';
    }
  }
  const list = $('tree');
  list.replaceChildren();
  function branch(nodes, prefix = '', depth = 0) {
    const pairs = [...nodes].sort(
      ([a, x], [b, y]) => Number(y instanceof Map) - Number(x instanceof Map) || a.localeCompare(b),
    );
    for (const [name, child] of pairs) {
      const path = prefix + name,
        dir = child instanceof Map,
        closed = !q && folded.has(path);
      const b = button(dir ? 'dir' : path === active ? 'on' : '', () => {
        if (!dir) {
          current = null;
          openFile(path);
          return;
        }
        if (q) $('search').value = '';
        if (closed) folded.delete(path);
        else folded.add(path);
        tree();
      });
      b.title = path;
      b.style.paddingLeft = 7 + depth * 15 + (dir ? 0 : 6) + 'px';
      if (dir) b.append(icon(closed ? 'next' : 'down', 14), icon('folder', 16));
      else b.append(fileIcon(path));
      b.append(span('ell', name));
      const found = result?.issues.filter((i) => i.path === path) || [];
      if (found.length) b.append(span('mark ' + tone[found[0].severity], String(found.length)));
      list.append(b);
      if (dir && !closed) branch(child, path + '/', depth + 1);
    }
  }
  branch(root);
  if (!root.size) list.append(el('div', 'empty', '未找到文件'));
  $('fold').onclick = () => {
    if (folded.size) folded.clear();
    else dirs.forEach((d) => folded.add(d));
    $('search').value = '';
    tree();
  };
}
$('search').oninput = tree;
function highlight(text) {
  const node = el('code', '');
  const tokens =
    /#.*|\/\/.*|""".*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:def|return|if|else|elif|not|and|or|as|for|in|from|class|import|raise|try|except|pass|with|async|await|const|function|let|new|export|public|void|int|while|static)\b|\b(?:eval|str|float|list|dict|Decimal|None|True|False)\b|\b\d+(?:\.\d+)?\b|[A-Za-z_]\w*(?=\s*\()/g;
  let start = 0;
  for (const m of text.matchAll(tokens)) {
    const word = m[0],
      cls = /^#|^\/\//.test(word)
        ? 'comment'
        : /^['"]/.test(word)
          ? 'str'
          : /^\d/.test(word)
            ? 'num'
            : /^(eval|str|float|list|dict|Decimal|None|True|False)$/.test(word)
              ? 'builtin'
              : /^\s*\(/.test(text.slice(m.index + word.length))
                ? 'func'
                : 'kw';
    node.append(text.slice(start, m.index), span(cls, word));
    start = m.index + word.length;
  }
  node.append(text.slice(start));
  return node;
}
function badge(i) {
  return span('badge ' + tone[i.severity], span('dot'), i.severity + '风险');
}
function note(i) {
  const hide = button(
    'icon',
    () => {
      current = null;
      drawCode();
      drawIssues();
    },
    icon('x', 15),
  );
  hide.title = '收起批注';
  const children = [
    el(
      'div',
      'row',
      badge(i),
      el('strong', '', i.title),
      gap(),
      span('proof', icon('shield', 14), '引文已核验'),
      hide,
    ),
    el('p', '', i.impact),
  ];
  if (Array.isArray(i.references) && i.references.length) {
    children.push(
      el(
        'div',
        'refs',
        el('b', '', '跨文件引用'),
        ...i.references.map((ref) => {
          const [refPath] = ref.split(':');
          return button('ref-chip', () => {
            current = null;
            openFile(refPath);
          }, ref);
        }),
      ),
    );
  }
  children.push(el('div', 'fix', icon('bulb', 16), el('b', '', '建议'), span('', i.suggestion)));
  return el('div', 'note ' + tone[i.severity], ...children);
}
function drawCode() {
  const area = $('code'),
    lines = source.split(/\r\n|\n|\r/);
  if (lines.at(-1) === '') lines.pop();
  const fragment = document.createDocumentFragment(),
    flags = new Map();
  if (!stale) {
    for (const i of result?.issues || []) {
      if (i.path !== active) continue;
      if (!flags.has(i.line)) flags.set(i.line, []);
      flags.get(i.line).push(i);
    }
  }
  const activeIssue = current && current.path === active && !stale ? current : null;
  if (activeIssue && !flags.has(activeIssue.line)) flags.set(activeIssue.line, [activeIssue]);
  let selected;
  lines.forEach((s, k) => {
    const n = k + 1,
      lineIssues = flags.get(n) || [],
      primary =
        (activeIssue && activeIssue.line === n ? activeIssue : lineIssues[0]) || null,
      num = span('', String(n));
    const line = el(
      'div',
      'line',
      num,
      lines.length < 3500 && s.length < 1500 ? highlight(s) : el('code', '', s),
    );
    fragment.append(line);
    if (!primary) return;
    const isCurrent = !!activeIssue && activeIssue.line === n;
    line.className += ' flag ' + tone[primary.severity] + (isCurrent ? ' selected' : '');
    num.prepend(span('dot'));
    line.title = lineIssues.map((item) => item.title).join(' / ');
    line.onclick = () => {
      if (isCurrent && lineIssues.length > 1) {
        const idx = lineIssues.indexOf(activeIssue);
        current = lineIssues[(idx + 1) % lineIssues.length];
      } else {
        current = isCurrent ? null : primary;
      }
      filter = '';
      drawCode();
      drawIssues();
    };
    if (isCurrent) {
      selected = line;
      for (const issueItem of lineIssues) fragment.append(note(issueItem));
    }
  });
  area.replaceChildren(fragment);
  if (!lines.length) area.append(el('div', 'empty', '空文件'));
  if (selected) {
    const top = selected.getBoundingClientRect().top - area.getBoundingClientRect().top;
    if (top < 0 || top + selected.nextElementSibling.offsetHeight + 60 > area.clientHeight)
      area.scrollTop += top - 65;
  }
  $('filemeta').replaceChildren(
    span('', icon('lock', 13), '只读'),
    gap(),
    span('', String(lines.length) + ' 行'),
    span('', active.endsWith('.py') ? 'Python' : base(active).split('.').pop().toUpperCase()),
    span('', stale ? '待复审' : result?.plan[active] || '未审查'),
  );
}
async function openFile(path) {
  active = path;
  const id = ++seq;
  source = '';
  tree();
  drawIssues();
  switchTab('center');
  $('code').replaceChildren();
  $('filemeta').replaceChildren();
  $('stale').hidden = true;
  $('crumb').replaceChildren();
  $('copy').disabled = true;
  if (!path) {
    $('code').append(el('div', 'empty', '请选择一个文件'));
    return;
  }
  const dir = path.split('/').slice(0, -1).join(' / ');
  if (dir) $('crumb').append(span('ell', dir), icon('next', 14));
  $('crumb').append(fileIcon(path), el('b', 'ell', base(path)));
  try {
    const data = await api('source?path=' + encodeURIComponent(path));
    if (id !== seq) return;
    source = data.text;
    stale = !!result?.hashes[path] && data.hash !== result.hashes[path];
    $('stale').hidden = !stale;
    $('stale').textContent = '文件已变化，旧批注已隐藏。请增量复审以更新结果。';
    $('copy').disabled = false;
    $('code').scrollTop = 0;
    $('code').scrollLeft = 0;
    drawCode();
  } catch (e) {
    if (id === seq) $('code').append(el('div', 'empty', e.message));
  }
}
$('copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(source);
    toast('已复制文件内容');
  } catch {
    toast('浏览器未允许访问剪贴板');
  }
};
function drawIssues() {
  const all = result?.issues || [],
    list = $('issues');
  $('total').textContent = all.length;
  $('filters').replaceChildren();
  list.replaceChildren();
  $('switcher').lastElementChild.textContent = '问题 ' + all.length;
  for (const s of ['', '高', '中', '低']) {
    const n = s ? all.filter((i) => i.severity === s).length : all.length;
    $('filters').append(
      button(
        s === filter ? 'on' : '',
        () => {
          filter = s;
          drawIssues();
        },
        (s ? s + '风险' : '全部') + ' ' + n,
      ),
    );
  }
  for (const i of all.filter((i) => !filter || i.severity === filter)) {
    const b = button(
      'issue ' + (i === current ? 'on' : ''),
      () => {
        current = i;
        openFile(i.path);
      },
      el(
        'div',
        'tags',
        badge(i),
        span('ell', i.rule === i.title ? '' : i.rule),
        gap(),
        i.state === '首次检出' ? '' : i.state,
        span('arrow', icon('next', 15)),
      ),
      el('strong', '', i.title),
      span('loc', icon('code', 14), span('ell', i.path + ':' + i.line)),
    );
    list.append(b);
  }
  if (!list.childElementCount)
    list.append(
      el(
        'div',
        'empty',
        !result
          ? '开始审查后在这里查看问题'
          : filter
            ? '该级别暂无问题'
            : '已检查的范围内没有可定位的问题',
      ),
    );
  const changes = result?.previous.length || 0;
  $('compare').replaceChildren(
    icon(changes ? 'compare' : 'report'),
    changes ? '查看复审变化 · ' + changes + ' 项' : '查看审查报告',
    icon('next', 14),
  );
  $('compare').disabled = $('report').disabled = $('export').disabled = !result;
}
function steps(events, done) {
  const stats = result?.stats;
  $('steps').replaceChildren();
  const phases = [
    ['索引工作区', state.files.length + ' 个文件'],
    ['制定审查计划', (stats?.planned || 0) + ' 项'],
    [
      state.offline ? '分析语法树' : '调用审查工具',
      state.offline ? (stats?.read || 0) + ' 个文件' : (stats?.tools || 0) + ' 次调用',
    ],
    ['核验代码证据', (result?.issues.length || 0) + ' 项'],
    ['生成审查报告', stats?.ms + ' ms'],
  ];
  const activePhase = events.some((e) => e.name === '核对源码引文')
    ? 4
    : events.some((e) => e.name === '生成审查计划')
      ? 2
      : events.length
        ? 1
        : 0;
  phases.forEach(([name, meta], idx) => {
    const ok = done || idx < activePhase;
    $('steps').append(
      el(
        'div',
        'step',
        icon(ok ? 'ok' : 'clock', 15),
        name,
        el('small', '', done ? meta : ok ? '完成' : busy && idx === activePhase ? '进行中' : '等待'),
      ),
    );
  });
}
function render() {
  $('project').textContent = state.name;
  $('project').title = state.name;
  $('engine').replaceChildren(span('dot'), state.offline ? '离线模式 · Python AST' : state.engine);
  const s = result?.stats,
    partial = s && s.covered < s.planned;
  $('status').className = !s || partial || busy ? 'wait' : '';
  $('status').replaceChildren(
    icon(!s || busy || partial ? 'clock' : 'ok', 14),
    busy
      ? '审查中'
      : !s
        ? '待审查'
        : partial
          ? '部分完成'
          : result.incremental
            ? '复审完成'
            : '审查完成',
  );
  $('when').textContent = result ? '更新于 ' + result.time.slice(-8) : '';
  $('run').replaceChildren(
    icon(result ? 'refresh' : 'play', 16),
    busy ? '正在审查' : result ? '增量复审' : '开始审查',
  );
  $('run').disabled = $('settings').disabled = $('refresh').disabled = busy;
  steps(result?.events || [], !!result && !busy);
  drawIssues();
  const m = $('metrics');
  m.replaceChildren(span('', icon('shield', 14), '只读工作区'));
  if (s)
    m.append(
      span('', icon('files', 14), '覆盖 ' + s.covered + '/' + s.planned + ' 文件'),
      span('', icon('pulse', 14), s.tools + ' 次工具调用'),
      span('optional', icon('clock', 14), s.ms + ' ms'),
      gap(),
      span(
        'optional',
        state.offline
          ? '本地规则检查 · 无模型调用'
          : s.calls + ' 次模型请求 · ' + (s.tokens ?? '未知') + ' tokens',
      ),
    );
}
async function load(reset = false) {
  state = await api('state');
  result = state.history[0] || null;
  if (reset || !current) current = result?.issues[0] || null;
  else current = result?.issues.find((i) => i.path === current.path && i.line === current.line) || null;
  if (reset) filter = '';
  render();
  await openFile(current?.path || (!reset && active) || result?.target || state.files[0] || '');
}
async function run(
  incremental = false,
  target = '',
  request = '检查代码中的缺陷、边界条件和异常处理',
  diffOnly = false,
) {
  if (busy) return;
  if (
    !state.offline &&
    !confirm('将选定范围的源码和审查上下文发送到已配置的模型服务，可能产生费用。确认开始？')
  )
    return;
  closeModal();
  busy = true;
  render();
  const timer = setInterval(async () => {
    try {
      const p = await api('progress');
      if (busy) steps(p.events, false);
    } catch {}
  }, 550);
  try {
    await api('review', { request, target, incremental, diff_only: diffOnly });
    busy = false;
    await load(true);
    if (incremental)
      toast('复审结束，读取 ' + result.stats.read + ' 个文件，沿用 ' + result.stats.reused + ' 个文件');
  } catch (e) {
    busy = false;
    render();
    modal('审查没有完成', el('p', '', e.message), button('btn', settings, '调整审查范围'));
  } finally {
    clearInterval(timer);
  }
}
$('run').onclick = () =>
  result ? run(true, result.target, result.request, !!result.diff_only) : settings();
$('refresh').onclick = () => load().catch((e) => toast(e.message));
window.addEventListener('focus', async () => {
  if (!active || busy || !result?.hashes[active] || stale) return;
  const path = active;
  try {
    const data = await api('source?path=' + encodeURIComponent(path));
    if (active === path && data.hash !== result?.hashes[path]) await openFile(path);
  } catch {
    if (active === path) await openFile(path);
  }
});
function settings() {
  const scope = el('select', '', new Option('整个工作区', ''));
  for (const path of state.files)
    if (!state.offline || path.endsWith('.py')) scope.add(new Option(path, path));
  scope.value = result?.target || '';

  const diffCheck = document.createElement('input');
  diffCheck.type = 'checkbox';
  const changedCount = (state.changed_files || []).length;
  diffCheck.checked = !!result?.diff_only && changedCount > 0;
  diffCheck.disabled = !state.git_repo || changedCount === 0;
  const diffHint = !state.git_repo
    ? '（当前目录非 Git 仓库）'
    : changedCount
      ? `（检测到 ${changedCount} 个相对 HEAD 的变更文件）`
      : '（当前工作区相对 HEAD 无未提交变更）';
  const diffOption = el(
    'label',
    'check-row',
    diffCheck,
    span('', '仅审查 Git 变更文件 ' + diffHint),
  );

  const prompt = el('textarea', '');
  prompt.rows = 4;
  prompt.maxLength = 4000;
  prompt.value = result?.request || '检查代码中的缺陷、边界条件和异常处理';
  const actions = el(
    'div',
    'row',
    gap(),
    button('btn', closeModal, '取消'),
    button(
      'btn primary',
      () => run(false, scope.value, prompt.value, diffCheck.checked),
      icon('play'),
      '开始审查',
    ),
  );
  modal(
    '审查设置',
    el('h3', '', state.engine),
    el(
      'p',
      '',
      state.offline
        ? '本地检查动态执行、命令注入、反序列化、SQL 拼接、凭据硬编码、可变默认参数、除零、资源句柄和裸异常捕获，并追踪跨文件引用。仅支持 Python，不调用模型。'
        : '工具会按需读取选定范围的代码。请避免选择含有密钥或私人数据的文件。',
    ),
    el('label', '', '审查范围', scope),
    diffOption,
    state.offline
      ? el('p', '', '要审查其他目录，请将项目文件夹拖到“离线体验.bat”上。')
      : el('label', '', '审查要求', prompt),
    actions,
  );
}
$('settings').onclick = $('engine').onclick = settings;
function renderMarkdown(text) {
  const out = el('div', '');
  for (const line of text.split('\n')) {
    if (!line) continue;
    const heading = /^#{1,3} /.test(line);
    const row = el(heading ? 'h3' : line.startsWith('    ') ? 'pre' : 'div', '');
    for (const [n, s] of line
      .replace(/^#{1,3} /, '')
      .split('\x60')
      .entries())
      row.append(n % 2 ? el('code', '', s) : s);
    out.append(row);
  }
  return out;
}
function download(item) {
  const a = document.createElement('a');
  a.download = 'Code-Review-Agent-' + item.time.replace(/\D/g, '') + '.md';
  a.href = URL.createObjectURL(new Blob([item.report], { type: 'text/markdown;charset=utf-8' }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function report(item) {
  if (!item) return;
  modal(
    '审查报告 · ' + item.time,
    button('btn', () => download(item), icon('export'), '导出 Markdown'),
    renderMarkdown(item.report),
  );
}
$('report').onclick = () => report(result);
$('export').onclick = () => download(result);
$('compare').onclick = () => {
  if (!result?.previous.length) return report(result);
  modal(
    '复审变化',
    el('p', '', '按路径、规则和代码原文对比。未再检出仍需人工确认，不能证明修复已通过。'),
    ...[...result.previous, ...result.issues].map((i) =>
      el(
        'div',
        'row',
        span('badge ' + tone[i.severity], i.state),
        span('', i.title),
        gap(),
        span('', i.path + ':' + i.line),
      ),
    ),
    button('btn', () => report(result), '查看完整报告'),
  );
};
$('trace').onclick = async () => {
  const events = busy ? (await api('progress')).events : result?.events || [];
  modal(
    'Agent 轨迹',
    el('p', '', events.length ? '记录实际执行的步骤与累计时间。' : '暂无执行记录。'),
    ...events.map((e) =>
      el('div', 'row', span('proof', e.ms + ' ms'), span('', e.name), gap(), span('', e.detail)),
    ),
  );
};
$('history').onclick = () => {
  const clear = button(
    'btn',
    async () => {
      if (!confirm('清空本次会话的报告、复审基线和记忆？')) return;
      await api('reset', {});
      closeModal();
      await load(true);
    },
    '清空会话',
  );
  clear.disabled = busy || !state.history.length;
  modal(
    '历史记录',
    el('p', '', '仅保留当前服务最近 10 次报告，关闭服务后清空。'),
    ...state.history.map((i) =>
      button(
        'issue',
        () => report(i),
        icon('report'),
        span('ell', i.time + ' · ' + (i.target || state.name)),
        gap(),
        i.issues.length + ' 个问题',
        icon('next', 15),
      ),
    ),
    clear,
  );
};
$('help').onclick = () =>
  modal(
    '使用 Code Review Agent',
    el('h3', '', '审查你的项目'),
    el(
      'p',
      '',
      '将文件夹拖到“离线体验.bat”做 Python 规则检查，或拖到“启动Web界面.bat”使用配置的模型。可在审查设置选择单个文件。',
    ),
    el('h3', '', '定位与复审'),
    el(
      'p',
      '',
      '点击右侧问题查看原文和建议。在编辑器中修改并保存文件，点击增量复审。跨文件影响不确定时会重新检查。点击左下角的 Agent 轨迹查看工具调用。',
    ),
    el('h3', '', '结果如何理解'),
    el(
      'p',
      '',
      '核验只确认引用的源码位置和内容。离线检查不会执行代码，也无法证明程序正确。完整报告包含跳过、未读或解析失败的文件。',
    ),
  );
load(true)
  .then(() => {
    if (state.offline && !result && state.files.some((p) => p.endsWith('.py'))) run();
  })
  .catch((e) => modal('工作区加载失败', el('p', '', e.message)));
