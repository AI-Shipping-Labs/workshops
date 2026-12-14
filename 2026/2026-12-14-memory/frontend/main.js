const log = document.getElementById('log');
const form = document.getElementById('form');
const input = document.getElementById('q');
const button = form.querySelector('button');

// Conversation so far, sent with every request so follow-ups have context.
const history = [];

function scrollToBottom() {
  log.scrollTop = log.scrollHeight;
}

function addNode(cls, text = '') {
  const node = document.createElement('div');
  node.className = cls;
  node.textContent = text;
  log.appendChild(node);
  scrollToBottom();
  return node;
}

function toolTitle(name, args = {}) {
  args = args || {};
  if (name === 'bash' && args.command) return `$ ${args.command}`;
  if (name === 'brave_search' && args.query) return `🔍 ${args.query}`;
  if (name === 'save_memory' && args.name) return `🧠 save ${args.name} (${args.type})`;
  if (name === 'recall_memory' && Array.isArray(args.names)) return `🧠 recall ${args.names.join(', ')}`;
  if (name === 'delete_memory' && args.name) return `🧠 delete ${args.name}`;
  return `${name}(${JSON.stringify(args)})`;
}

function isObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function toolStatus(name, result) {
  if (isObject(result) && result.error) return 'error';
  if (name === 'bash' && isObject(result)) {
    return result.exit_code === null ? 'timeout' : `exit ${result.exit_code}`;
  }
  if (isObject(result) && result.status) return result.status;
  if (Array.isArray(result)) return `${result.length} results`;
  return 'done';
}

function toolBody(name, result) {
  if (name === 'bash' && isObject(result) && !result.error) {
    let out = result.stdout || '';
    if (result.stderr) out += (out ? '\n' : '') + result.stderr;
    return out || '(no output)';
  }
  if (name === 'brave_search' && Array.isArray(result)) {
    return result.map((r) => `${r.title}\n${r.url}\n${r.description || ''}`).join('\n\n');
  }
  return JSON.stringify(result, null, 2);
}

function addToolNode(name, args) {
  const details = document.createElement('details');
  details.className = `tool tool-${name}`;

  const summary = document.createElement('summary');
  const title = document.createElement('span');
  title.className = 'tool-title';
  title.textContent = toolTitle(name, args);
  const status = document.createElement('span');
  status.className = 'tool-status';
  status.textContent = 'running…';
  summary.appendChild(title);
  summary.appendChild(status);
  details.appendChild(summary);

  const pre = document.createElement('pre');
  details.appendChild(pre);

  log.appendChild(details);
  scrollToBottom();
  return { name, details, status, pre };
}

function parseSSE(buffer) {
  const events = [];
  const chunks = buffer.split('\n\n');
  const remainder = chunks.pop();
  for (const raw of chunks) {
    if (!raw.trim()) continue;
    const lines = raw.split('\n');
    const event = lines.find((l) => l.startsWith('event: '))?.slice(7);
    const data = lines.find((l) => l.startsWith('data: '))?.slice(6);
    if (!event || !data) continue;
    try {
      events.push({ event, data: JSON.parse(data) });
    } catch {
      console.warn('Skipping malformed SSE event', raw);
    }
  }
  return { events, remainder };
}

async function ask(question) {
  addNode('user', question);
  const thinking = addNode('status', 'thinking…');
  try {
    await streamAnswer(question, thinking);
  } catch (err) {
    addNode('assistant error', `Error: ${err.message}`);
  } finally {
    thinking.remove();
  }
}

async function streamAnswer(question, thinking) {
  let answerNode = null;
  const pendingTools = [];
  let finalAnswer = '';

  const res = await fetch('/ask/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, history }),
  });

  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const { events, remainder } = parseSSE(buffer);
    buffer = remainder;

    for (const { event, data } of events) {
      if (event === 'token') {
        thinking.remove();
        if (!answerNode) answerNode = addNode('assistant');
        answerNode.textContent += data.delta ?? '';
        scrollToBottom();
      } else if (event === 'tool_call') {
        thinking.remove();
        answerNode = null;
        pendingTools.push(addToolNode(String(data.name), data.arguments));
      } else if (event === 'tool_result') {
        const tool = pendingTools.shift();
        if (tool) {
          tool.status.textContent = toolStatus(data.name, data.result);
          tool.pre.textContent = toolBody(data.name, data.result);
        }
      } else if (event === 'done') {
        thinking.remove();
        finalAnswer = typeof data.answer === 'string' ? data.answer : '';
      } else if (event === 'error') {
        thinking.remove();
        addNode('assistant error', `Error: ${data.message ?? 'unknown error'}`);
      }
    }
  }

  for (const tool of pendingTools) tool.status.textContent = 'no result';
  if (finalAnswer) {
    history.push({ role: 'user', content: question });
    history.push({ role: 'assistant', content: finalAnswer });
  }
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const q = input.value.trim();
  if (!q) return;
  input.value = '';
  button.disabled = true;
  try {
    await ask(q);
  } finally {
    button.disabled = false;
    input.focus();
  }
});

// ----- inspector: instructions + memory explorer -----

const dialog = document.getElementById('inspector');
const tabButtons = dialog.querySelectorAll('[data-tab]');

async function loadInstructions() {
  const agentPre = document.getElementById('agent-prompt');
  const sizeEl = document.getElementById('agent-size');
  agentPre.textContent = 'loading…';
  sizeEl.textContent = '';
  try {
    // fetched on every open, so newly saved memories show up right away
    const res = await fetch('/instructions');
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    const data = await res.json();
    if (typeof data?.agent !== 'string') {
      throw new Error('the server response has no "agent" prompt. Reload the page; the app may have been updated.');
    }
    agentPre.textContent = data.agent;
    sizeEl.textContent = `${data.agent.length} chars`;
  } catch (err) {
    agentPre.textContent = `Error: ${err.message}`;
  }
}

// --- memory explorer ---

const memoryList = document.getElementById('memory-list');
const memoryDetail = document.getElementById('memory-detail');
const memoryFilter = document.getElementById('memory-filter');
let memories = [];
let selectedName = null;

async function loadMemories() {
  memoryList.innerHTML = '';
  memoryDetail.textContent = 'loading…';
  try {
    const res = await fetch('/memories');
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    const data = await res.json();
    if (!Array.isArray(data?.memories)) {
      throw new Error('the server response has no "memories" list. Reload the page; the app may have been updated.');
    }
    // keep only entries we can show; everything else is optional
    memories = data.memories.filter((m) => isObject(m) && typeof m.name === 'string');
    document.getElementById('memory-location').textContent = data.location ?? '';
    document.getElementById('memory-count').textContent = memories.length;
    if (!memories.some((m) => m.name === selectedName)) {
      selectedName = memories[0]?.name ?? null;
    }
    renderMemoryList();
    renderMemoryDetail();
  } catch (err) {
    memories = [];
    memoryList.innerHTML = '';
    document.getElementById('memory-count').textContent = '';
    memoryDetail.textContent = `Error: ${err.message}`;
  }
}

function matchesFilter(m) {
  const q = memoryFilter.value.trim().toLowerCase();
  if (!q) return true;
  return [m.name, m.type, m.description, m.content].some((v) => (v || '').toLowerCase().includes(q));
}

function typeBadge(type) {
  const span = document.createElement('span');
  type = String(type || 'unknown');
  span.className = `badge badge-${type}`;
  span.textContent = type;
  return span;
}

function renderMemoryList() {
  memoryList.innerHTML = '';
  const visible = memories.filter(matchesFilter);
  if (!visible.length) {
    const li = document.createElement('li');
    li.className = 'empty';
    li.textContent = memories.length ? 'No matches.' : 'No memories yet.';
    memoryList.appendChild(li);
    return;
  }
  for (const m of visible) {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'memory-item' + (m.name === selectedName ? ' selected' : '');
    const top = document.createElement('div');
    top.className = 'memory-item-top';
    const name = document.createElement('span');
    name.className = 'memory-name';
    name.textContent = m.name;
    top.append(name, typeBadge(m.type));
    const desc = document.createElement('div');
    desc.className = 'memory-desc';
    desc.textContent = m.description ?? '';
    btn.append(top, desc);
    btn.addEventListener('click', () => selectMemory(m.name));
    li.appendChild(btn);
    memoryList.appendChild(li);
  }
}

function selectMemory(name) {
  selectedName = name;
  renderMemoryList();
  renderMemoryDetail();
}

// Render content as text, turning [[name]] into links to other memories.
function renderContent(content) {
  const pre = document.createElement('div');
  pre.className = 'memory-content';
  const parts = content.split(/\[\[([^\]]+)\]\]/);
  parts.forEach((part, i) => {
    if (i % 2 === 0) {
      pre.appendChild(document.createTextNode(part));
      return;
    }
    const exists = memories.some((m) => m.name === part);
    const link = document.createElement('button');
    link.type = 'button';
    link.className = 'memory-link' + (exists ? '' : ' missing');
    link.textContent = `[[${part}]]`;
    link.title = exists ? `Open ${part}` : 'Not saved yet';
    if (exists) link.addEventListener('click', () => selectMemory(part));
    else link.disabled = true;
    pre.appendChild(link);
  });
  return pre;
}

function renderMemoryDetail() {
  memoryDetail.innerHTML = '';
  const m = memories.find((x) => x.name === selectedName);
  if (!m) {
    memoryDetail.textContent = memories.length ? 'Select a memory.' : 'The agent has not saved anything yet.';
    return;
  }
  const head = document.createElement('div');
  head.className = 'memory-detail-head';
  const title = document.createElement('h3');
  title.textContent = m.name;
  const del = document.createElement('button');
  del.type = 'button';
  del.className = 'danger';
  del.textContent = 'Delete';
  del.addEventListener('click', () => deleteMemory(m.name));
  head.append(title, typeBadge(m.type), del);

  const desc = document.createElement('p');
  desc.className = 'memory-detail-desc';
  desc.textContent = m.description ?? '';

  const backlinks = memories.filter((x) => x.name !== m.name && String(x.content ?? '').includes(`[[${m.name}]]`));

  memoryDetail.append(head, desc, renderContent(String(m.content ?? '')));
  if (backlinks.length) {
    const p = document.createElement('p');
    p.className = 'backlinks';
    p.append('Linked from: ');
    backlinks.forEach((b, i) => {
      const link = document.createElement('button');
      link.type = 'button';
      link.className = 'memory-link';
      link.textContent = b.name;
      link.addEventListener('click', () => selectMemory(b.name));
      if (i) p.append(', ');
      p.append(link);
    });
    memoryDetail.appendChild(p);
  }
}

async function deleteMemory(name) {
  if (!confirm(`Delete memory "${name}"? The agent will forget it.`)) return;
  try {
    const res = await fetch(`/memories/${encodeURIComponent(name)}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  } catch (err) {
    alert(`Could not delete: ${err.message}`);
    return;
  }
  selectedName = null;
  await loadMemories();
}

memoryFilter.addEventListener('input', renderMemoryList);

// --- tabs ---

function showTab(tab) {
  tabButtons.forEach((b) => b.setAttribute('aria-selected', String(b.dataset.tab === tab)));
  for (const panel of dialog.querySelectorAll('.tab-panel')) {
    panel.hidden = panel.id !== `tab-${tab}`;
  }
  if (tab === 'instructions') loadInstructions();
  else loadMemories();
}

tabButtons.forEach((b) => b.addEventListener('click', () => showTab(b.dataset.tab)));

document.querySelectorAll('[data-open-tab]').forEach((b) =>
  b.addEventListener('click', () => {
    dialog.showModal();
    showTab(b.dataset.openTab);
  }),
);

document.getElementById('close-inspector').addEventListener('click', () => dialog.close());
// close when clicking the backdrop (clicks on the dialog's own padding also
// target the dialog, so check the click is outside its box)
dialog.addEventListener('click', (e) => {
  if (e.target !== dialog) return;
  const r = dialog.getBoundingClientRect();
  const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  if (!inside) dialog.close();
});
