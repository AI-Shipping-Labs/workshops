/* UI for the local Storefront scenario. All workspace mutations go through the simulator. */
(() => {
  'use strict';
  const api = window.InfraGymWorkspace.createApi();
  const task = api.getTask();
  const $ = id => document.getElementById(id);
  const narrow = matchMedia('(max-width: 820px)');
  const report = 'k8s/reporting.yaml';
  const esc = value => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
  const inline = value => esc(value).replace(/(reporting:2\.4\.1|reporting-config|checkout-api|web-gateway|\/readyz|250m|256Mi|8080|ClusterIP|LoadBalancer|HTTP 200|k8s\/reporting\.yaml)/g, '<code>$1</code>');
  const button = (action, label, style = '', extra = '') =>
    `<button type="button" class="${style}" data-action="${action}" ${extra}>${esc(label)}</button>`;
  const field = (name, label, value = '') =>
    `<label>${label}<textarea name="${name}" rows="2" required>${esc(value)}</textarea></label>`;
  let state = api.getWorkspace();
  let panel = 'cluster', view = 'chat', filePath = '', edit = null;
  let revision = null, handoff = null, renderedPanel = '', timer;
  const pending = () => state.proposal?.status === 'pending';
  const passed = () => state.checks.every(check => check.status === 'passed');
  const complete = () => state.status === 'completed';
  const getFile = path => state.files.find(file => file.path === path);

  function brief() {
    return `<div class="brief">
      <div class="brief-intro">
        <p class="eyebrow">${esc(task.team)} <span aria-hidden="true">/</span> ${esc(task.tool)}</p>
        <h1>${esc(task.title)}</h1>
        <p class="brief-goal">${inline(task.objective)}</p>
        <p class="muted">${inline(task.description)}</p>
      </div>
      <section class="brief-start">
        <h2>Starting state</h2>
        <p>${inline(task.startingState)}</p>
      </section>
      <section class="brief-requirements">
        <h2>What to deliver</h2>
        <ul class="requirements">${task.requirements.map(item => `<li>${inline(item.detail)}</li>`).join('')}</ul>
      </section>
      <section class="brief-constraints">
        <h2>Constraints</h2>
        <ul>${task.constraints.map(item => `<li>${inline(item)}</li>`).join('')}</ul>
      </section>
    </div>`;
  }

  function showNotice(message = '') {
    clearTimeout(timer);
    $('notice').textContent = message;
    $('notice').hidden = !message;
    timer = setTimeout(() => { $('notice').hidden = true; }, 4400);
  }

  function status(label) {
    const tone = /^(Healthy|Ready|Internal|passed)$/.test(label) ? 'passed' : label === 'pending' ? 'muted' : 'failed';
    return `<span class="status ${tone}">${esc(label === 'pending' ? 'Not run' : label[0].toUpperCase() + label.slice(1))}</span>`;
  }

  function cluster() {
    const paths = {
      'checkout-api': 'k8s/checkout.yaml', 'web-gateway': 'k8s/checkout.yaml',
      'reporting-config': 'k8s/reporting-config.yaml', reporting: report
    };
    return `<header class="panel-heading"><h2>Cluster state</h2><code>storefront</code></header>
      <div class="resources">${state.system.map(item => {
        const path = paths[item.name];
        const label = getFile(path) ? button('file', item.name, 'link', `data-path="${esc(path)}"`) : esc(item.name);
        return `<div class="resource">
          <div class="row between"><strong>${label}</strong>${status(item.status)}</div>
          <p class="muted">${esc(item.kind)} · ${esc(item.detail)}</p>
        </div>`;
      }).join('')}</div>
      ${complete() ? '' : `<div class="panel-actions">${button('command', 'kubectl get pods -n storefront', 'command')}</div>`}`;
  }

  function checkRows() {
    return state.checks.map(item => `<div class="criterion">
      <div class="row between"><h3>${esc(item.label)}</h3>${status(item.status)}</div>
      <p class="muted">${item.status === 'pending' ? inline(item.detail) : inline(item.evidence)}</p>
    </div>`).join('');
  }

  function checks() {
    const count = state.checks.filter(item => item.status === 'passed').length;
    const ran = state.checks.some(item => item.status !== 'pending');
    return `<header class="panel-heading">
        <h2>Acceptance checks</h2>${complete() ? '' : button('checks', 'Run checks', 'primary')}
      </header>
      <p class="muted panel-caption">${ran ? `${count} of ${state.checks.length} passed in the simulator.` : 'Run checks to verify the current files and cluster state.'}</p>
      <div class="criteria">${checkRows()}</div>
      ${narrow.matches && passed() && !pending() && !complete() ? `<div class="panel-actions">${button('handoff', 'Record decision and evidence')}</div>` : ''}`;
  }

  function files() {
    if (edit) {
      return `<form id="edit" class="file-view">
        ${edit.isNew ? `<label>New file path<input name="path" value="${esc(edit.path)}" placeholder="k8s/reporting.yaml" required></label>`
          : `<header class="panel-heading"><h2>${esc(edit.path)}</h2><span class="state-label">Editing</span></header>`}
        <textarea name="content" class="editor" spellcheck="false" aria-label="File contents" wrap="off">${esc(edit.content)}</textarea>
        <small>Saving updates the simulated cluster and clears previous checks.</small>
        <div class="row"><button class="primary">Save file</button>${button('cancel-edit', 'Cancel')}</div>
      </form>`;
    }
    const selected = getFile(filePath);
    const fileList = `<div class="files">${state.files.map(file => button('file', file.path, 'file-button',
      `data-path="${esc(file.path)}"${file.path === selected?.path ? ' aria-current="true"' : ''}`
    )).join('')}</div>`;
    const heading = `<header class="panel-heading"><h2>Project files</h2>${complete() ? '' : button('new', 'New file')}</header>`;
    if (!selected) {
      return `${heading}${fileList}
        ${pending() ? `<div class="panel-actions">${button('proposal', 'Review the proposed file', 'link')}</div>` : ''}`;
    }
    const fileText = selected.content.replace(/\n$/, '').split('\n').map((line, index) =>
      `<span class="file-line"><span aria-hidden="true">${index + 1}</span>${esc(line || ' ')}</span>`
    ).join('');
    return `<div class="file-view">${heading}${fileList}
      <section class="file-preview">
        <header class="row between"><h3>${esc(selected.path)}</h3>${complete() ? '' : button('edit', 'Edit file')}</header>
        <pre tabindex="0" aria-label="${esc(selected.path)}">${fileText}</pre>
      </section>
    </div>`;
  }

  function renderPanel() {
    $('workspace').dataset.view = view;
    for (const tab of $('tabs').children) {
      if (tab.dataset.tab === (narrow.matches ? view : panel)) tab.setAttribute('aria-current', 'page');
      else tab.removeAttribute('aria-current');
    }
    if (panel === 'files' && edit && $('edit')) return;
    const context = $('context');
    const position = panel === renderedPanel ? context.scrollTop : 0;
    context.innerHTML = {task: brief, cluster, checks, files}[panel]();
    context.scrollTop = position;
    renderedPanel = panel;
  }

  function show(tab) {
    view = tab;
    if (tab !== 'chat') panel = tab;
    renderPanel();
    if (tab === 'chat' && narrow.matches) scrollThread();
  }

  function history() {
    const transcript = $('history');
    const messages = state.messages.slice(transcript.childElementCount);
    transcript.insertAdjacentHTML('beforeend', messages.map(message => {
      const id = 'msg-' + esc(message.id);
      if (message.role === 'tool') {
        const showOutput = /^(kubectl|curl|cat|ls|Inspected namespace)\b/i.test(message.text);
        return message.details
          ? `<details id="${id}" class="tool" ${showOutput ? 'open' : ''}>
              <summary><span class="tool-icon" aria-hidden="true">›_</span>${esc(message.text)}</summary>
              <pre tabindex="0">${esc(message.details)}</pre></details>`
          : `<p class="tool" id="${id}">${esc(message.text)}</p>`;
      }
      const user = message.role === 'user';
      return `<div id="${id}" class="message ${user ? 'user' : 'assistant'}" aria-label="${user ? 'You' : 'Assistant'}">
        ${user ? '' : '<strong>Assistant</strong>'}<p>${user ? esc(message.text) : inline(message.text)}</p></div>`;
    }).join(''));
  }

  // The simulator replaces a single manifest. Show every changed line, including removals.
  function diff(change) {
    const lines = text => text ? text.replace(/\n$/, '').split('\n') : [];
    const before = lines(change.before), after = lines(change.after);
    let prefix = 0, suffix = 0;
    while (prefix < before.length && before[prefix] === after[prefix]) prefix++;
    while (suffix < Math.min(before.length, after.length) - prefix &&
      before.at(-suffix - 1) === after.at(-suffix - 1)) suffix++;
    const rows = (items, kind, sign) => items.map(line => `<span class="${kind}">${sign} ${esc(line)}</span>`).join('');
    const removed = before.slice(prefix, before.length - suffix);
    const added = after.slice(prefix, after.length - suffix);
    const body = rows(before.slice(0, prefix), '', ' ') + rows(removed, 'remove', '−') +
      rows(added, 'add', '+') + rows(after.slice(after.length - suffix), '', ' ');
    const exposure = after.find(line => line.trim().startsWith('type:'));
    return `<details class="changes">
      <summary>${esc(change.path)} · +${added.length} −${removed.length} · View diff</summary>
      <div class="diff" tabindex="0"><pre>${body}</pre></div>
    </details>
    ${exposure ? `<p>Proposed Service <code>${esc(exposure.trim())}</code></p>` : ''}`;
  }

  function checkpoint() {
    const item = state.checkpoint;
    if (!item) return '';
    return `<div class="checkpoint" id="checkpoint">
      ${item.passed ? `<p class="feedback passed" role="status">${inline(item.feedback)}</p>`
        : `<fieldset>
          <legend>${esc(item.question)}</legend>
          <div class="options">
            ${item.options.map(option => button('answer', option.label, 'option',
              `data-option="${esc(option.id)}" aria-pressed="${item.answer === option.id}"`
            )).join('')}
          </div>
          ${item.feedback ? `<p class="feedback failed" role="status">${inline(item.feedback)}</p>` : ''}
        </fieldset>`}
    </div>`;
  }

  function proposal() {
    const item = state.proposal;
    const selected = state.checkpoint?.passed;
    const scope = item.scope.filter(value => !item.changes.some(change => value === change.path));
    return `<section class="review stack" id="proposal" data-proposal="${esc(item.id)}" aria-label="Proposed changes">
      <header class="review-heading"><div><p class="eyebrow">Proposed change</p><h2>${esc(item.title)}</h2></div>
        <span class="state-label">Awaiting review</span></header>
      <p>${inline(item.summary)}</p>
      <ul class="scope" aria-label="Change scope">${scope.map(value => `<li>${esc(value)}</li>`).join('')}</ul>
      ${item.changes.map(diff).join('')}
      ${revision !== null ? `<form class="stack" id="revision">
        ${field('feedback', 'What should the assistant change?', revision)}
        <div class="row"><button class="primary">Send revision request</button>${button('cancel-revision', 'Cancel')}</div>
      </form>` : `${checkpoint()}
        <div class="row review-actions">
          <button type="button" class="primary" data-action="approve" ${selected ? '' : 'disabled aria-describedby="apply-help"'}>Apply changes</button>
          ${button('revise', 'Request revision')}${button('decline', 'Decline', 'quiet')}
        </div>
        ${selected ? '' : '<small id="apply-help">Answer the review question to enable Apply changes.</small>'}`}
    </section>`;
  }

  const ask = (label, intent) => button('ask', label, '', `data-intent="${intent}"`);
  function verificationCard() {
    const allPassed = passed();
    const count = state.checks.filter(check => check.status === 'passed').length;
    return `<section class="review evidence stack">
      <header class="review-heading"><h2>Verification results</h2>
        <span class="status ${allPassed ? 'passed' : 'failed'}">${count} of ${state.checks.length} passed</span></header>
      <div class="criteria">${checkRows()}</div>
      <div class="row review-actions">${allPassed ? button('handoff', 'Record decision and evidence', 'primary')
        : button('checks', 'Run checks again') + ask('Draft a fix', 'draft')}
      </div>
    </section>`;
  }

  function nextActions() {
    if (complete()) {
      return `<section class="review stack">
        <h2>Project complete</h2>
        <p>All ${state.checks.length} checks passed in the simulated cluster.</p>
        <dl class="handoff-summary">
          <dt>Your decision</dt><dd>${esc(state.reflection.decision)}</dd>
          <dt>Your evidence</dt><dd>${esc(state.reflection.evidence)}</dd>
        </dl>
        ${button('results', 'View check results', 'link')}
      </section>`;
    }
    if (pending()) return proposal();
    if (handoff && passed()) {
      return `<form id="handoff" class="review stack">
        <h2>Record your decision and evidence</h2>
        ${field('decision', 'Why is this Service appropriate for Storefront?', handoff.decision)}
        ${field('evidence', 'What did you observe that confirms checkout still works?', handoff.evidence)}
        <div class="row"><button class="primary">Finish project</button>${button('results', 'View results')}</div>
      </form>`;
    }
    if (state.checks.some(item => item.status !== 'pending')) return verificationCard();
    if (getFile(report)) {
      return `<section class="review stack">
        <h2>Verify the workspace</h2>
        <p>Check that reporting is reachable inside the cluster and the original checkout endpoint still responds.</p>
        <div class="row">${button('checks', 'Run checks', 'primary')}
          ${button('file', 'Open reporting.yaml', '', `data-path="${report}"`)}
        </div>
      </section>`;
    }
    return `<div class="row prompts">
      ${ask('Inspect storefront', 'inspect')}
      ${ask('Suggest a plan', 'plan')}
      ${ask('Draft the change', 'draft')}
    </div>`;
  }

  function renderNext() {
    const previous = $('proposal')?.dataset.proposal;
    const expanded = [...$('next').querySelectorAll('details')].map(item => ({open: item.open, top: item.querySelector('.diff')?.scrollTop ?? 0}));
    $('next').innerHTML = nextActions();
    const current = $('proposal')?.dataset.proposal;
    if (previous === current) {
      $('next').querySelectorAll('details').forEach((item, index) => {
        item.open = Boolean(expanded[index]?.open);
        if (item.open) item.querySelector('.diff').scrollTop = expanded[index].top;
      });
    }
    const chip = $('chat-status');
    const failed = state.checks.some(item => item.status === 'failed');
    chip.textContent = complete() ? 'Complete' : pending() ? 'Review pending' : passed() ? 'Ready for handoff'
      : failed ? 'Checks need attention' : getFile(report) ? 'Ready to verify' : 'In progress';
    chip.dataset.tone = complete() || passed() ? 'success' : pending() || failed ? 'warn' : 'neutral';
    $('composer').hidden = complete();
    $('compose-hint').textContent = complete() ? 'Project saved in this browser.' :
      narrow.matches ? 'The assistant and cluster are simulated.' : 'Enter to send · Shift+Enter for a new line';
  }

  function scrollThread(firstNew) {
    const thread = $('thread');
    const marker = firstNew || $('next');
    const position = marker.getBoundingClientRect().top - thread.getBoundingClientRect().top + thread.scrollTop;
    thread.scrollTop = Math.max(0, Math.min(position - 16, thread.scrollHeight - thread.clientHeight));
  }

  function focusWithinThread(target) {
    target.tabIndex = -1;
    target.focus({preventScroll: true});
    const bounds = $('thread').getBoundingClientRect();
    const position = target.getBoundingClientRect();
    if (position.top < bounds.top || position.bottom > bounds.bottom) scrollThread(target);
  }

  function update(next, tab = '') {
    const count = state.messages.length;
    if (next.proposal?.id !== state.proposal?.id || next.proposal?.status !== 'pending') revision = null;
    state = next;
    if (!passed() || complete()) handoff = null;
    if (tab) panel = tab;
    view = 'chat';
    renderPanel();
    history();
    renderNext();
    const firstNew = state.messages.slice(count).find(message => message.role !== 'user');
    scrollThread(firstNew && $('msg-' + firstNew.id));
    const evidence = $('next').querySelector('.evidence');
    if (evidence && next.messages.slice(count).some(message => message.text === 'Ran acceptance checks')) scrollThread(evidence);
    const visibleOutcome = /^(?:\d+ of \d+ checks passed|Change applied to the sandbox|Assignment complete)\.?$/.test(state.notice);
    showNotice(visibleOutcome ? '' : state.notice);
  }

  function send(text, intent) {
    update(api.send(text, intent));
  }

  function review(decision, note) {
    if (decision === 'approve' && edit && state.proposal.changes.some(change => change.path === edit.path)) {
      show('files');
      return showNotice('Save or cancel your edits to this file before applying a change.');
    }
    update(api.reviewProposal(decision, note), decision === 'approve' ? 'cluster' : '');
  }

  function handleAction(control) {
    const {action, intent, path, option} = control.dataset;
    switch (action) {
      case 'ask': return send(control.textContent, intent);
      case 'command': return send(control.textContent);
      case 'file':
        if (edit && path !== edit.path) {
          show('files');
          return showNotice('Save or cancel your current edits before opening another file.');
        }
        filePath = path;
        return show('files');
      case 'file-list':
        filePath = '';
        return show('files');
      case 'new':
      case 'edit':
        edit = action === 'new' ? {isNew: true, path: getFile(report) ? '' : report, content: ''}
          : {...getFile(filePath), isNew: false};
        show('files');
        $('edit').querySelector('input, textarea').focus();
        break;
      case 'cancel-edit':
        edit = null;
        return show('files');
      case 'checks': return update(api.runChecks());
      case 'results': return show('checks');
      case 'proposal':
        show('chat');
        return scrollThread();
      case 'answer':
        state = api.answerCheckpoint(option);
        renderNext();
        const feedback = $('checkpoint').querySelector('.feedback');
        if (feedback) focusWithinThread(feedback);
        return;
      case 'approve':
      case 'decline': return review(action);
      case 'revise':
      case 'cancel-revision':
        revision = action === 'revise' ? '' : null;
        renderNext();
        if (revision !== null) $('revision').elements.feedback.focus();
        return scrollThread($('revision'));
      case 'handoff':
        handoff ??= {decision: '', evidence: ''};
        show('chat');
        renderNext();
        $('handoff').elements.decision.focus();
        return scrollThread();
    }
  }

  $('workspace').addEventListener('click', event => {
    const control = event.target.closest('button');
    if (control?.dataset.tab) show(control.dataset.tab);
    else if (control?.dataset.action) handleAction(control);
  });
  $('workspace').addEventListener('input', event => {
    const {name, value, form} = event.target;
    if (form?.id === 'edit') edit[name] = value;
    if (form?.id === 'revision') revision = value;
    if (form?.id === 'handoff') handoff[name] = value;
  });
  $('workspace').addEventListener('submit', event => {
    event.preventDefault();
    switch (event.target.id) {
      case 'composer': {
        const text = $('prompt').value.trim();
        if (!text) return;
        $('prompt').value = '';
        resizePrompt();
        send(text);
        if (!narrow.matches) $('prompt').focus();
        break;
      }
      case 'revision':
        if (!revision.trim()) return showNotice('Describe the change you want to request.');
        review('revise', revision);
        break;
      case 'edit': {
        const path = edit.path.trim();
        if (edit.isNew && getFile(path)) return showNotice('That file already exists. Open it to edit its contents.');
        const next = api.saveFile(path, edit.content);
        if (!next.files.some(file => file.path === path && file.content === edit.content)) return showNotice(next.notice);
        edit = null;
        filePath = path;
        update(next, 'files');
        if (narrow.matches) show('files');
        break;
      }
      case 'handoff':
        if (edit) {
          show('files');
          return showNotice('Save or cancel your open file edits before finishing.');
        }
        update(api.finish(handoff));
        break;
    }
  });

  function resizePrompt() {
    const prompt = $('prompt');
    prompt.style.height = 'auto';
    prompt.style.height = prompt.scrollHeight + 'px';
    $('composer').querySelector('button').disabled = !prompt.value.trim();
  }
  $('prompt').addEventListener('input', resizePrompt);
  $('prompt').addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if ($('prompt').value.trim()) $('composer').requestSubmit();
    }
  });

  function route() {
    const inProject = location.hash === '#project';
    $('assignment').hidden = inProject;
    $('workspace').hidden = !inProject;
    $('restart').hidden = !inProject;
    $('project-name').textContent = inProject ? task.title : 'Assignment';
    if (inProject) {
      state = api.start();
      renderPanel();
      history();
      renderNext();
      scrollThread();
      if (!narrow.matches && !complete()) $('prompt').focus();
    } else {
      $('enter').innerHTML = (complete() ? 'View project' : state.status === 'not_started' ? 'Enter project' : 'Resume project') +
        ' <span aria-hidden="true">→</span>';
    }
  }
  $('home').onclick = () => { if (location.hash) location.hash = ''; };
  $('enter').onclick = () => { location.hash = 'project'; };
  $('restart').onclick = () => $('reset-dialog').showModal();
  $('reset-dialog').onclose = () => {
    if ($('reset-dialog').returnValue !== 'restart') return;
    state = api.reset();
    $('history').replaceChildren();
    $('next').replaceChildren();
    panel = 'cluster';
    view = 'chat';
    filePath = '';
    edit = revision = handoff = null;
    $('prompt').value = '';
    resizePrompt();
    showNotice();
    location.hash = '';
  };
  window.addEventListener('hashchange', route);
  narrow.addEventListener('change', () => { renderPanel(); renderNext(); });
  $('brief').innerHTML = brief();
  route();
})();
