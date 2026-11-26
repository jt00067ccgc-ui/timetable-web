/* Smart Class Scheduling — frontend (vanilla JS) */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const CSRF = $('meta[name="csrf"]')?.content || '';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  async function api(action, { method = 'GET', body = null, params = {} } = {}) {
    const qs = new URLSearchParams({ action, ...params }).toString();
    const opts = { method, credentials: 'same-origin', headers: { 'X-CSRF-Token': CSRF } };
    if (body) opts.body = body;
    const r = await fetch('api.php?' + qs, opts);
    let j; try { j = await r.json(); } catch { j = { ok: false, error: 'The server returned an invalid response.' }; }
    if (!j.ok) {
      const error = new Error(j.error || 'Something went wrong.');
      error.status = r.status;
      error.data = j;
      throw error;
    }
    return j;
  }

  /* ---------------- toasts ---------------- */
  function toast(msg, kind = 'info', ms = 5000) {
    const t = document.createElement('div');
    t.className = 'toast ' + kind;
    t.textContent = msg;
    $('#toasts').appendChild(t);
    setTimeout(() => t.remove(), ms);
  }

  /* ---------------- notifications (bell) ---------------- */
  const NKEY = 'tt_notifs';
  const loadN = () => { try { return JSON.parse(sessionStorage.getItem(NKEY) || '[]'); } catch { return []; } };
  const saveN = (a) => { try { sessionStorage.setItem(NKEY, JSON.stringify(a.slice(0, 30))); } catch {} };
  function pushNotif(kind, title, detail) {
    const a = loadN(); a.unshift({ kind, title, detail, at: Date.now(), read: false }); saveN(a); renderBell();
  }
  function renderBell() {
    const a = loadN(), unread = a.filter(n => !n.read).length;
    const c = $('#bellCount'); if (!c) return;
    c.hidden = unread === 0; c.textContent = unread;
    const ul = $('#bellList');
    ul.innerHTML = a.length ? '' : '<li class="muted pad">No notifications yet.</li>';
    a.forEach(n => {
      const li = document.createElement('li');
      li.className = 'n-' + n.kind;
      li.innerHTML = `<b>${esc(n.title)}</b><span>${esc(n.detail)}</span>`;
      ul.appendChild(li);
    });
  }
  $('#bellBtn')?.addEventListener('click', () => {
    const p = $('#bellPanel'), open = p.hidden;
    p.hidden = !open; $('#bellBtn').setAttribute('aria-expanded', open);
    if (open) { const a = loadN(); a.forEach(n => n.read = true); saveN(a); renderBell(); }
  });
  $('#bellClear')?.addEventListener('click', () => { saveN([]); renderBell(); });
  document.addEventListener('click', e => {
    const p = $('#bellPanel'); if (!p || p.hidden) return;
    if (!e.target.closest('#bellPanel') && !e.target.closest('#bellBtn')) { p.hidden = true; $('#bellBtn').setAttribute('aria-expanded', false); }
  });
  renderBell();

  $$('form[data-confirm]').forEach(form => form.addEventListener('submit', event => {
    if (!confirm(form.dataset.confirm)) event.preventDefault();
  }));

  /* ---------------- modals ---------------- */
  const openModal = (m) => {
    if (!m) return;
    m.hidden = false;
    document.body.classList.add('noscroll');
    m.querySelector('input:not([type="hidden"]), button:not([data-close])')?.focus();
  };
  const closeModal = (m) => { m.hidden = true; if (!$$('.modal').some(x => !x.hidden)) document.body.classList.remove('noscroll'); };
  $('#openHelp')?.addEventListener('click', () => openModal($('#helpModal')));
  $('#openHelpFloating')?.addEventListener('click', () => openModal($('#helpModal')));
  $('#closeHelp')?.addEventListener('click', () => closeModal($('#helpModal')));
  const profileModal = $('#profileModal');
  $('#openProfileEditor')?.addEventListener('click', () => openModal(profileModal));
  if (profileModal?.dataset.open === '1') openModal(profileModal);

  const appShell = $('#appShell');
  const sidebarToggle = $('#sidebarToggle');
  const sidebarScrim = $('#sidebarScrim');
  const mobileSidebar = window.matchMedia('(max-width:760px)');
  const sidebarPreferenceKey = 'tt_sidebar_collapsed';
  const savedSidebarState = () => {
    try { return localStorage.getItem(sidebarPreferenceKey) === '1'; }
    catch { return false; }
  };
  const saveSidebarState = collapsed => {
    try { localStorage.setItem(sidebarPreferenceKey, collapsed ? '1' : '0'); }
    catch { /* Keep the current page usable when storage is unavailable. */ }
  };
  let sidebarCollapsed = savedSidebarState();
  const updateSidebarToggle = () => {
    if (!sidebarToggle || !appShell) return;
    const mobile = mobileSidebar.matches;
    appShell.classList.toggle('sidebar-collapsed', !mobile && sidebarCollapsed);
    const expanded = mobile
      ? appShell.classList.contains('sidebar-open')
      : !appShell.classList.contains('sidebar-collapsed');
    sidebarToggle.setAttribute('aria-expanded', String(expanded));
    sidebarToggle.setAttribute('aria-label', mobile
      ? (expanded ? 'Close navigation' : 'Open navigation')
      : (expanded ? 'Collapse sidebar' : 'Expand sidebar'));
  };
  const closeSidebar = () => {
    appShell?.classList.remove('sidebar-open');
    sidebarScrim?.setAttribute('hidden', '');
    updateSidebarToggle();
  };
  sidebarToggle?.addEventListener('click', () => {
    if (mobileSidebar.matches) {
      const open = !appShell.classList.contains('sidebar-open');
      appShell.classList.toggle('sidebar-open', open);
      sidebarScrim.hidden = !open;
    } else {
      sidebarCollapsed = !sidebarCollapsed;
      saveSidebarState(sidebarCollapsed);
      appShell.classList.toggle('sidebar-collapsed', sidebarCollapsed);
    }
    updateSidebarToggle();
  });
  updateSidebarToggle();
  window.addEventListener('resize', updateSidebarToggle);
  sidebarScrim?.addEventListener('click', closeSidebar);

  $$('.modal').forEach(m => {
    m.addEventListener('click', e => { if (e.target === m || e.target.hasAttribute('data-close')) closeModal(m); });
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      $$('.modal').forEach(m => !m.hidden && closeModal(m));
      closeSidebar();
    }
  });

  /* ---------------- settings live overview ---------------- */
  const settingsForm = $('#settingsForm');
  settingsForm?.addEventListener('change', () => {
    const theme = $('input[name="theme"]:checked', settingsForm)?.value || 'light';
    const fontSize = $('input[name="font_size"]:checked', settingsForm)?.value || 'medium';
    const accent = $('input[name="accent"]:checked', settingsForm)?.value || 'teal';
    const demo = $('#settingsDemo');
    if (!demo) return;
    demo.dataset.theme = theme;
    demo.dataset.fontSize = fontSize;
    demo.dataset.accent = accent;
    const capitalize = value => value[0].toUpperCase() + value.slice(1);
    $('#previewPreference').textContent = `${capitalize(theme)} · ${capitalize(fontSize)} · ${capitalize(accent)}`;
  });

  /* ---------------- schedule history ---------------- */
  $$('[data-del]').forEach(b => b.addEventListener('click', async () => {
    if (!confirm('Delete this schedule and all of its files?')) return;
    const fd = new FormData(); fd.set('job', b.dataset.del);
    try { await api('delete_job', { method: 'POST', body: fd }); b.closest('tr').remove(); toast('Deleted.', 'ok'); }
    catch (err) { toast(err.message, 'bad'); }
  }));

  /* ====================================================== */
  /*  HOME PAGE                                             */
  /* ====================================================== */
  const app = $('#app');
  if (!app) return;

  let instFile = null, schedFiles = [], roomTypes = [], roomCounts = {}, roomTypesPending = false;
  let roomTypesRequest = 0, jobId = null, pollTimer = null, result = null;

  // ---------- file pickers ----------
  function setupDrop(dropEl, input, multiple, onChange) {
    dropEl.addEventListener('click', e => { if (!e.target.closest('.chip-x')) input.click(); });
    dropEl.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
    ['dragenter', 'dragover'].forEach(ev => dropEl.addEventListener(ev, e => { e.preventDefault(); dropEl.classList.add('over'); }));
    ['dragleave', 'drop'].forEach(ev => dropEl.addEventListener(ev, e => { e.preventDefault(); dropEl.classList.remove('over'); }));
    dropEl.addEventListener('drop', e => onChange([...e.dataTransfer.files]));
    input.addEventListener('change', () => { onChange([...input.files]); input.value = ''; });
  }
  function chipHTML(name, idx) {
    return `<span class="chip"><span class="chip-name">${esc(name)}</span><button type="button" class="chip-x" data-i="${idx}" aria-label="Remove ${esc(name)}">×</button></span>`;
  }
  function validName(f) {
    if (!/\.xlsx$/i.test(f.name)) { showImportError(`'${f.name}' is not an .xlsx file. Save it as an Excel Workbook (.xlsx).`); return false; }
    return true;
  }
  const roomTypeLabels = {
    Lecture: 'Lecture Room',
    ComLab: 'Computer Laboratory (ComLab)',
    ScienceLab: 'Science Lab (SciLab)',
    Gym: 'Gym',
  };
  function renderRoomTypes() {
    const config = $('#roomConfig');
    config.hidden = schedFiles.length === 0;
    if (roomTypesPending) {
      $('#roomTypeFields').innerHTML = '<span class="muted">Reading room types from the selected schedules...</span>';
      return;
    }
    $('#roomTypeFields').innerHTML = roomTypes.map(type => `
      <label class="room-type-field">
        <span>${esc(roomTypeLabels[type] || type)}</span>
        <input type="number" min="0" max="500" step="1" inputmode="numeric" required
          data-room-type="${esc(type)}" aria-label="Quantity for ${esc(roomTypeLabels[type] || type)}"
          value="${Number.isInteger(roomCounts[type]) ? roomCounts[type] : ''}">
      </label>`).join('');
  }
  function roomCountsValid() {
    return roomTypes.length > 0 && roomTypes.every(type =>
      Number.isInteger(roomCounts[type]) && roomCounts[type] >= 0 && roomCounts[type] <= 500);
  }
  function updateRunState() {
    const ready = instFile && schedFiles.length > 0 && !roomTypesPending && roomCountsValid();
    $('#runBtn').disabled = !ready;
    $('#runHint').textContent = ready ? `${schedFiles.length} schedule file${schedFiles.length > 1 ? 's' : ''} + 1 instructor file. Ready to generate.` :
      (!instFile && !schedFiles.length ? 'Add both file types to generate a schedule.' :
        (!instFile ? 'Add an instructor preference file.' :
          (!schedFiles.length ? 'Add a schedule file.' :
            (roomTypesPending ? 'Reading room types from the schedule files...' :
              (!roomTypes.length ? 'Room types could not be loaded.' : 'Enter a whole-number quantity for each room type.')))));
  }
  function requestPaymentConfirmation(amount, currency) {
    const modal = $('#paymentOverlay');
    $('#paymentAmount').textContent = new Intl.NumberFormat('en-PH', {
      style: 'currency', currency, maximumFractionDigits: 0,
    }).format(amount);
    modal.hidden = false;
    document.body.classList.add('noscroll');

    return new Promise(resolve => {
      const finish = accepted => {
        modal.hidden = true;
        if (!$$('.modal').some(item => !item.hidden)) document.body.classList.remove('noscroll');
        document.removeEventListener('keydown', onKeydown);
        $('#paymentCancel').removeEventListener('click', cancel);
        $('#paymentClose').removeEventListener('click', cancel);
        $('#paymentContinue').removeEventListener('click', continueWithoutPayment);
        modal.removeEventListener('click', onBackdrop);
        $('#runBtn').focus();
        resolve(accepted);
      };
      const cancel = () => finish(false);
      const continueWithoutPayment = () => finish(true);
      const onKeydown = event => { if (event.key === 'Escape') cancel(); };
      const onBackdrop = event => { if (event.target === modal) cancel(); };
      $('#paymentCancel').addEventListener('click', cancel);
      $('#paymentClose').addEventListener('click', cancel);
      $('#paymentContinue').addEventListener('click', continueWithoutPayment);
      modal.addEventListener('click', onBackdrop);
      document.addEventListener('keydown', onKeydown);
      $('#paymentContinue').focus();
    });
  }
  function renderFiles() {
    $('#chipsInst').innerHTML = instFile ? chipHTML(instFile.name, 0) : '';
    $('#chipsSched').innerHTML = schedFiles.map((f, i) => chipHTML(f.name, i)).join('');
    $('#dropInst').classList.toggle('filled', !!instFile);
    $('#dropSched').classList.toggle('filled', schedFiles.length > 0);
    renderRoomTypes();
    updateRunState();
  }
  function showImportError(m) { const b = $('#importError'); b.textContent = m; b.hidden = !m; }
  async function inspectRoomTypes() {
    const requestId = ++roomTypesRequest;
    if (!schedFiles.length) {
      roomTypes = []; roomCounts = {}; roomTypesPending = false; renderFiles();
      return;
    }
    roomTypesPending = true;
    roomTypes = [];
    renderFiles();
    const fd = new FormData();
    schedFiles.forEach(file => fd.append('schedules[]', file));
    try {
      const response = await api('inspect_room_types', { method: 'POST', body: fd });
      if (requestId !== roomTypesRequest) return;
      roomTypes = response.room_types;
      roomCounts = Object.fromEntries(roomTypes.map(type => [
        type,
        Number.isInteger(roomCounts[type]) ? roomCounts[type] : null,
      ]));
    } catch (err) {
      if (requestId === roomTypesRequest) {
        roomTypes = [];
        showImportError(err.message);
      }
    } finally {
      if (requestId === roomTypesRequest) {
        roomTypesPending = false;
        renderFiles();
      }
    }
  }
  setupDrop($('#dropInst'), $('#fileInst'), false, files => {
    showImportError(''); const f = files[0]; if (f && validName(f)) instFile = f; renderFiles();
  });
  setupDrop($('#dropSched'), $('#fileSched'), true, files => {
    showImportError('');
    files.filter(validName).forEach(f => { if (!schedFiles.some(x => x.name === f.name && x.size === f.size)) schedFiles.push(f); });
    inspectRoomTypes();
  });
  $('#chipsInst').addEventListener('click', e => { if (e.target.closest('.chip-x')) { instFile = null; renderFiles(); } });
  $('#chipsSched').addEventListener('click', e => { const x = e.target.closest('.chip-x'); if (x) { schedFiles.splice(+x.dataset.i, 1); inspectRoomTypes(); } });
  $('#roomTypeFields').addEventListener('input', e => {
    const input = e.target.closest('[data-room-type]');
    if (input) {
      roomCounts[input.dataset.roomType] = input.value === '' ? null : Number(input.value);
      updateRunState();
    }
  });
  $('#resetBtn').addEventListener('click', () => {
    instFile = null; schedFiles = []; roomTypesRequest++; roomTypes = []; roomCounts = {};
    roomTypesPending = false; showImportError(''); renderFiles();
  });
  renderFiles();

  // ---------- run ----------
  $('#runBtn').addEventListener('click', async () => {
    showImportError('');
    const fd = new FormData();
    fd.set('instructors', instFile);
    schedFiles.forEach(f => fd.append('schedules[]', f));
    fd.set('room_counts', JSON.stringify(roomCounts));
    $('#runBtn').disabled = true;
    try {
      let response;
      try {
        response = await api('run', { method: 'POST', body: fd });
      } catch (err) {
        if (err.status !== 402 || !err.data?.payment_required) throw err;
        const proceed = await requestPaymentConfirmation(err.data.amount, err.data.currency);
        if (!proceed) {
          throw new Error('Generation canceled. No payment was recorded.');
        }
        await api('mock_payment', { method: 'POST' });
        response = await api('run', { method: 'POST', body: fd });
      }
      startJob(response.job);
    } catch (err) { showImportError(err.message); $('#runBtn').disabled = false; }
  });

  function startJob(id) {
    jobId = id; result = null;
    $('#resultArea').hidden = true;
    $('#progressCard').hidden = false;
    $('#importCard').classList.add('collapsed');
    $('#stopBtn').disabled = false;
    setProgress({ status: 'running', phase: 'loading', message: 'Starting...', generation: 0, generations: 0 });
    $('#progressCard').scrollIntoView({ behavior: 'smooth', block: 'start' });
    clearInterval(pollTimer);
    pollTimer = setInterval(poll, 1200); poll();
  }

  function setProgress(p) {
    let pct = 0;
    if (p.phase === 'optimizing' && p.generations) pct = Math.min(99, (p.generation / p.generations) * 100);
    if (p.phase === 'exporting' || p.status === 'done') pct = 100;
    $('#barFill').style.width = pct + '%';
    $('#barFill').classList.toggle('indeterminate', p.phase === 'loading');
    $('#barWrap').setAttribute('aria-valuenow', Math.round(pct));
    const msgs = { loading: 'Reading Excel files...', optimizing: 'Optimizing the schedule...', exporting: 'Exporting Excel schedules...' };
    $('#progMsg').textContent = p.status === 'error' ? p.message : (msgs[p.phase] || p.message || '');
  }

  async function poll() {
    try {
      const p = await api('status', { params: { job: jobId } });
      setProgress(p);
      if (p.status === 'done') { clearInterval(pollTimer); await loadResult(); }
      else if (p.status === 'error') {
        clearInterval(pollTimer);
        $('#progressCard').classList.add('failed');
        $('#importCard').classList.remove('collapsed');
        showImportError(p.message || 'Schedule generation failed.');
        $('#runBtn').disabled = !(instFile && schedFiles.length);
        pushNotif('bad', 'Schedule generation failed', p.message || '');
      }
    } catch (err) { /* pansamantalang network error: subukan ulit sa susunod na poll */ }
  }
  $('#stopBtn').addEventListener('click', async () => {
    $('#stopBtn').disabled = true; $('#progMsg').textContent = 'Stopping... finishing the current generation.';
    try { await api('stop', { method: 'POST', body: Object.assign(new FormData(), {}), params: { job: jobId } }); } catch (e) { toast(e.message, 'bad'); }
  });

  // ---------- results ----------
  async function loadResult() {
    result = await api('result', { params: { job: jobId } });
    $('#progressCard').hidden = true;
    $('#importCard').classList.remove('collapsed');
    $('#runBtn').disabled = !(instFile && schedFiles.length);
    renderStats(); renderProblems(); initViewer();
    $('#resultArea').hidden = false;
    $('#dlZip').href = 'api.php?action=download&job=' + jobId;
    $('#dlConflict').href = 'api.php?action=download&file=conflict&job=' + jobId;
    $('#resultArea').scrollIntoView({ behavior: 'smooth', block: 'start' });
    notifyProblems();
  }

  function renderStats() {
    const s = result.summary;
    const cells = [
      ['Total subjects', s.total, ''],
      ['Scheduled', s.scheduled, 'ok'],
      ['Unscheduled', s.unscheduled, s.unscheduled ? 'bad' : ''],
      ['Conflicts', s.hard_conflicts + s.soft_conflicts, (s.hard_conflicts ? 'bad' : (s.soft_conflicts ? 'warn' : ''))],
      ['Coverage', s.coverage + '%', s.coverage >= 100 ? 'ok' : 'warn'],
    ];
    $('#stats').innerHTML = cells.map(([l, v, k]) => `<div class="stat ${k}"><div class="stat-v">${esc(v)}</div><div class="stat-l">${esc(l)}</div></div>`).join('');
    if (s.stopped_by_user) $('#stats').insertAdjacentHTML('afterend', '<p class="muted pad-x">Generation was stopped. This is the best result found so far.</p>');
  }

  const isUnsched = (p) => p.type === 'UNSCHEDULED';
  function renderProblems(filter = 'all') {
    const probs = result.problems || [];
    $('#problemsCard').hidden = probs.length === 0;
    $('#allGood').hidden = probs.length !== 0;
    if (!probs.length) return;
    const un = probs.filter(isUnsched).length, cf = probs.length - un;
    $('#probIntro').innerHTML = (un ? `<b>${un}</b> subject${un === 1 ? '' : 's'} <b class="t-bad">could not be scheduled</b>. ` : '') +
      (cf ? `<b>${cf}</b> conflict${cf === 1 ? '' : 's'} found. ` : '') + 'Update the Excel files (for example, add an instructor to "Can Teach") and generate the schedule again.';
    const rows = probs.filter(p => filter === 'all' || (filter === 'unsched' ? isUnsched(p) : !isUnsched(p)));
    $('#probTable tbody').innerHTML = rows.map(p => `<tr class="${isUnsched(p) ? 'row-bad' : (p.severity === 'soft' ? 'row-warn' : 'row-bad')}">
      <td><span class="pill ${isUnsched(p) ? 'pill-bad' : (p.severity === 'soft' ? 'pill-warn' : 'pill-bad')}">${isUnsched(p) ? 'Unscheduled' : (p.severity === 'soft' ? 'Notice' : 'Conflict')}</span></td>
      <td>${esc([p.program, p.year].filter(x => x && x !== 'N/A').join(' · ') || '—')}</td>
      <td>${esc(p.section || '—')}</td><td><b>${esc(p.subject || '—')}</b></td>
      <td>${esc(p.instructor && p.instructor !== 'N/A' ? p.instructor : '—')}</td>
      <td>${esc(friendlyReason(p))}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">No items match this filter.</td></tr>';
  }
  function friendlyReason(p) {
    const r = p.reason || p.type || '';
    const map = {
      'Instructor double booked': 'The instructor has another class at this time.',
      'Room double booked': 'The room is already occupied at this time.',
      'Day not in preferred days': 'This day is not among the instructor’s preferred days.',
      'Subject overlaps with lunch break': 'The class overlaps with the lunch break.',
    };
    return map[r] || r;
  }
  $$('.problems .seg-btn').forEach(b => b.addEventListener('click', () => {
    $$('.problems .seg-btn').forEach(x => x.classList.toggle('on', x === b)); renderProblems(b.dataset.f);
  }));

  function notifyProblems() {
    const probs = result.problems || [];
    const un = probs.filter(isUnsched);
    const cf = probs.filter(p => !isUnsched(p));
    if (un.length) {
      const list = un.slice(0, 6).map(p => `${p.subject} (${p.section})`).join(', ') + (un.length > 6 ? ` and ${un.length - 6} more` : '');
      pushNotif('bad', `${un.length} subject${un.length === 1 ? '' : 's'} could not be scheduled`, list);
      toast(`${un.length} subject${un.length === 1 ? '' : 's'} could not be scheduled: ${list}`, 'bad', 9000);
    }
    if (cf.length) {
      pushNotif('warn', `${cf.length} conflict${cf.length === 1 ? '' : 's'} found`, 'Review the "Needs attention" list.');
      if (!un.length) toast(`${cf.length} conflict${cf.length === 1 ? '' : 's'} found. Review the list.`, 'warn', 7000);
    }
    if (!un.length && !cf.length) { pushNotif('ok', 'Schedule complete', 'All subjects were scheduled with no conflicts.'); toast('Done! All subjects were scheduled.', 'ok'); }
  }

  // ---------- timetable viewer ----------
  const timetableCard = $('#timetableCard');
  const timetableSizeToggle = $('#timetableSizeToggle');
  const setTimetableFullscreen = fullscreen => {
    timetableCard?.classList.toggle('timetable-fullscreen', fullscreen);
    if (!timetableSizeToggle) return;
    timetableSizeToggle.setAttribute('aria-pressed', String(fullscreen));
    $('#timetableSizeLabel').textContent = fullscreen ? 'Minimize' : 'Full Screen';
    timetableSizeToggle.title = fullscreen ? 'Minimize timetable' : 'Enlarge timetable';
    if (fullscreen) {
      document.body.classList.add('noscroll');
    } else if (!$$('.modal').some(modal => !modal.hidden)) {
      document.body.classList.remove('noscroll');
    }
  };
  timetableSizeToggle?.addEventListener('click', () => {
    setTimetableFullscreen(!timetableCard.classList.contains('timetable-fullscreen'));
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && timetableCard?.classList.contains('timetable-fullscreen')) {
      setTimetableFullscreen(false);
      timetableSizeToggle.focus();
    }
  });

  const COLORS = ['#e4572e', '#17a398', '#3a86c8', '#f2a541', '#8e6bbf', '#6aa84f', '#d6477f', '#4d6d7a', '#c97b3d', '#2f9e7a', '#b5651d', '#5a67d8'];
  const colorOf = (s) => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return COLORS[h % COLORS.length]; };
  let viewMode = 'section';

  function keyOf(e) { return viewMode === 'section' ? `${e.program}|${e.year}|${e.section}` : (viewMode === 'instructor' ? e.instructor : e.room); }
  function labelOf(k) { return viewMode === 'section' ? k.split('|').pop() : k; }

  function initViewer() {
    const keys = [...new Set(result.entries.map(keyOf))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    const sel = $('#viewSelect');
    if (viewMode === 'section') {
      const groups = {};
      keys.forEach(k => { const [p, y] = k.split('|'); (groups[`${p} — ${y}`] ||= []).push(k); });
      sel.innerHTML = Object.entries(groups).map(([g, ks]) => `<optgroup label="${esc(g)}">${ks.map(k => `<option value="${esc(k)}">${esc(labelOf(k))}</option>`).join('')}</optgroup>`).join('');
    } else {
      sel.innerHTML = keys.map(k => `<option value="${esc(k)}">${esc(k)}</option>`).join('');
    }
    drawTimetable();
  }
  $$('.viewpick .seg-btn').forEach(b => b.addEventListener('click', () => {
    viewMode = b.dataset.v; $$('.viewpick .seg-btn').forEach(x => x.classList.toggle('on', x === b)); initViewer();
  }));
  $('#viewSelect').addEventListener('change', drawTimetable);

  function slotLabel(i) { const m = 7 * 60 + i * 30; const h = Math.floor(m / 60); const h12 = ((h + 11) % 12) + 1; return `${h12}:${String(m % 60).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`; }
  const fmt12 = (hhmm) => { const [h, m] = hhmm.split(':').map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, '0')}${h < 12 ? 'a' : 'p'}`; };

  function drawTimetable() {
    const key = $('#viewSelect').value;
    const list = result.entries.filter(e => keyOf(e) === key);
    const days = result.days.map(d => d.slice(0, 3));
    const tt = $('#tt');
    let html = '<div class="tt-corner"></div>' + days.map((d, i) => `<div class="tt-day" style="grid-column:${i + 2}">${d}</div>`).join('');
    for (let r = 0; r < 26; r++) {
      if (r % 2 === 0) html += `<div class="tt-time" style="grid-row:${r + 2} / span 2${r === 0 ? ';transform:none;padding-top:4px' : ''}">${slotLabel(r)}</div>`;
      for (let d = 0; d < 6; d++) html += `<div class="tt-cell ${r % 2 ? 'half' : ''}" style="grid-column:${d + 2};grid-row:${r + 2}"></div>`;
    }
    list.forEach(e => {
      const sub = viewMode === 'section' ? `${e.instructor} · ${e.room}` : (viewMode === 'instructor' ? `${e.section} · ${e.room}` : `${e.section} · ${e.instructor}`);
      html += `<div class="tt-ev" style="grid-column:${e.day + 2};grid-row:${e.start + 2} / span ${e.slots};--c:${colorOf(e.subject)}">
        <b>${esc(e.subject)}</b><span>${esc(sub)}</span><small>${fmt12(e.start_time)}–${fmt12(e.end_time)}</small></div>`;
    });
    tt.innerHTML = html;
    const subs = [...new Set(list.map(e => e.subject))];
    $('#legend').innerHTML = subs.map(s => `<span class="lg"><i style="background:${colorOf(s)}"></i>${esc(s)}</span>`).join('');
    // Show unscheduled subjects for the selected section.
    $('#ttNote')?.remove();
    if (viewMode === 'section') {
      const sec = key.split('|').pop();
      const miss = (result.problems || []).filter(p => isUnsched(p) && p.section === sec);
      if (miss.length) $('#legend').insertAdjacentHTML('afterend', `<div class="alert alert-danger" id="ttNote">Unscheduled subjects in this section: <b>${miss.map(m => esc(m.subject)).join(', ')}</b></div>`);
    }
  }

  // ---------- resume from the Account page ----------
  if (app.dataset.resume) {
    jobId = app.dataset.resume;
    api('status', { params: { job: jobId } }).then(p => {
      if (p.status === 'done') loadResult(); else if (p.status === 'running') startJob(jobId);
    }).catch(e => toast(e.message, 'bad'));
  }
})();
