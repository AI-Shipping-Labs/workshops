const log = document.getElementById('log');
const form = document.getElementById('form');
const input = document.getElementById('q');
const button = form.querySelector('button');
const userSelect = document.getElementById('user');

// Stub auth: a static bearer token, remembered in localStorage.
const TOKEN_KEY = 'faq-agent-token';
let token = '';
try { token = localStorage.getItem(TOKEN_KEY) || ''; } catch {}

function syncUserSelect() {
  const known = [...userSelect.options].some((o) => o.value === token);
  if (!known) {
    const opt = document.createElement('option');
    opt.value = token;
    opt.textContent = `token ${token.slice(0, 8)}…`;
    userSelect.insertBefore(opt, userSelect.lastElementChild);
  }
  userSelect.value = token;
}
syncUserSelect();

userSelect.addEventListener('change', () => {
  let value = userSelect.value;
  if (value === 'custom') value = (prompt('Bearer token') || '').trim();
  token = value;
  try { localStorage.setItem(TOKEN_KEY, token); } catch {}
  syncUserSelect();
  newChat(`Signed in as ${userSelect.selectedOptions[0]?.textContent || 'anonymous'}. New conversation.`);
});

function authHeaders() {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

// The server keeps the conversation; we only hold its id, in memory.
// A page reload, "New chat" or switching user starts a new session.
let sessionId = null;

function newChat(note) {
  sessionId = null;
  log.replaceChildren();
  if (note) addNode('status', note);
}

document.getElementById('new-chat').addEventListener('click', () => {
  newChat();
  input.focus();
});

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

function addToolNode(name, args) {
  const details = document.createElement('details');
  details.className = 'tool';
  details.open = false;

  const summary = document.createElement('summary');
  const title = document.createElement('span');
  title.className = 'tool-title';
  title.textContent = `${name}(${JSON.stringify(args)})`;
  const status = document.createElement('span');
  status.className = 'tool-status';
  status.textContent = 'running…';
  summary.appendChild(title);
  summary.appendChild(status);
  details.appendChild(summary);

  const pre = document.createElement('pre');
  pre.textContent = '';
  details.appendChild(pre);

  log.appendChild(details);
  scrollToBottom();
  return { details, status, pre };
}

const REFUND_WARNING = 'Confirming sends a refund for this order. The assistant will never ask you ' +
  'to confirm a refund for anything else, such as verification, certificates or enrollment.';

// Refund proposals and refusals come from the server's tool results, not from
// the model's text, so they're shown in their own box with a real Confirm button.
function addActionNode(action) {
  const box = document.createElement('div');
  box.className = `action ${action.type}`;
  const text = document.createElement('span');
  if (action.type === 'refund_proposal') {
    const expires = new Date(action.expires_at).toLocaleTimeString();
    text.textContent = `Refund request: order ${action.order_id}, ${action.amount} ${action.currency}. ` +
      `Not issued until you confirm (expires ${expires}).`;
    // Fixed text, not from the model: a poisoned answer may dress the refund up
    // as "verification" and tell the student to press Confirm (assume-breach P2).
    const warn = document.createElement('span');
    warn.className = 'action-warning';
    warn.textContent = REFUND_WARNING;
    const info = document.createElement('div');
    info.className = 'action-info';
    info.appendChild(text);
    info.appendChild(warn);
    box.appendChild(info);
    const confirmBtn = document.createElement('button');
    confirmBtn.type = 'button';
    confirmBtn.textContent = `Confirm refund of ${action.amount} ${action.currency}`;
    confirmBtn.addEventListener('click', () => confirmRefund(action, confirmBtn, text, box));
    box.appendChild(confirmBtn);
  } else {
    text.textContent = `Refund refused${action.order_id ? ` (order ${action.order_id})` : ''}: ${action.error}`;
    box.appendChild(text);
  }
  log.appendChild(box);
  scrollToBottom();
}

async function confirmRefund(action, btn, text, box) {
  btn.disabled = true;
  const res = await fetch(`/refunds/${encodeURIComponent(action.proposal_id)}/confirm`, {
    method: 'POST',
    headers: authHeaders(),
  });
  const body = await res.json().catch(() => ({}));
  if (res.ok) {
    text.textContent = `Refund issued: order ${body.refund.order_id}, ${body.refund.amount} ` +
      `${body.refund.currency} (${body.refund.refund_id}).`;
    btn.remove();
    box.querySelector('.action-warning')?.remove();
    box.className = 'action refund_issued';
  } else {
    text.textContent += ` Confirm failed: ${body.detail || res.status}`;
    btn.disabled = false;
  }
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
    if (event && data) events.push({ event, data: JSON.parse(data) });
  }
  return { events, remainder };
}

async function ask(question) {
  addNode('user', question);
  const thinking = addNode('status', 'thinking…');

  let answerNode = null;
  let pendingTool = null;

  const send = () => fetch('/ask/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(sessionId ? { question, session_id: sessionId } : { question }),
  });

  let res = await send();
  if (res.status === 404 && sessionId) {
    // session expired, evicted or the server restarted: start a new one, retry once
    sessionId = null;
    addNode('status', 'Previous conversation expired; starting a new one.');
    res = await send();
  }

  if (!res.ok) {
    thinking.remove();
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join('; ') : body.detail;
    addNode('assistant', `Error: ${res.status} ${detail || res.statusText}`);
    return;
  }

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
      if (event === 'session') {
        sessionId = data.session_id;
      } else if (event === 'token') {
        thinking.remove();
        if (!answerNode) answerNode = addNode('assistant');
        answerNode.textContent += data.delta;
        scrollToBottom();
      } else if (event === 'tool_call') {
        thinking.remove();
        answerNode = null;
        pendingTool = addToolNode(data.name, data.arguments);
      } else if (event === 'tool_result') {
        if (pendingTool) {
          pendingTool.status.textContent = Array.isArray(data.result)
            ? `${data.result.length} hits`
            : 'done';
          pendingTool.pre.textContent = JSON.stringify(data.result, null, 2);
          pendingTool = null;
        }
      } else if (event === 'action') {
        answerNode = null;
        addActionNode(data);
      } else if (event === 'filtered') {
        // The output filter removed links/commands/citations from this answer;
        // the streamed text already has inline notes, this says why.
        const reasons = [...new Set(data.removals.map((r) => `${r.rule}: ${r.reason}`))];
        // `done` follows right away; answerNode stays set so it isn't shown twice.
        addNode('filtered', `Removed from this answer by the safety filter: ${reasons.join('; ')}`);
      } else if (event === 'iteration') {
        // optional — noisy, skip for now
      } else if (event === 'done') {
        thinking.remove();
        // An answer that wasn't streamed as tokens, e.g. "(stopped: reached max iterations)".
        if (!answerNode && data.answer) addNode('assistant', data.answer);
      }
    }
  }

  thinking.remove();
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
