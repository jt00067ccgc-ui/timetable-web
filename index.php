<?php
require_once __DIR__ . '/includes/bootstrap.php';
require_once __DIR__ . '/includes/layout.php';
$user = require_login();
$flash = $_SESSION['flash_info'] ?? ''; unset($_SESSION['flash_info']);
render_head('Generate Schedule', $user, 'home');
?>
<main class="page" id="app"
      data-resume="<?= e($_GET['job'] ?? '') ?>">

  <?php if ($flash): ?><div class="alert alert-ok"><?= e($flash) ?></div><?php endif; ?>

  <!-- ===================== STEP 1: IMPORT ===================== -->
  <section class="card" id="importCard" aria-labelledby="importTitle">
    <div class="card-head">
      <h2 id="importTitle"><span class="step">1</span> Import Excel files</h2>
      <div class="head-links">
        <a class="btn btn-template btn-sm" href="api.php?action=template&type=instructors">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20V5a2 2 0 0 1 2-2h10l4 4v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1Z"/><path d="M14 3v5h5M8 13h8M8 17h5"/></svg>
          <span>Instructor template</span>
        </a>
        <a class="btn btn-template btn-sm" href="api.php?action=template&type=schedule">
          <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="17" rx="2"/><path d="M16 2v4M8 2v4M3 10h18M8 14h3M14 14h2M8 17h3"/></svg>
          <span>Schedule template</span>
        </a>
      </div>
    </div>

    <div class="drops">
      <div class="drop" id="dropInst" tabindex="0" role="button" aria-label="Instructor preference file">
        <input type="file" id="fileInst" accept=".xlsx" hidden>
        <div class="drop-ico" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
        </div>
        <div class="drop-title">Instructor preference</div>
        <div class="drop-sub" id="subInst">Drop an .xlsx file here or click to browse</div>
        <div class="chips" id="chipsInst"></div>
      </div>

      <div class="drop" id="dropSched" tabindex="0" role="button" aria-label="Schedule files">
        <input type="file" id="fileSched" accept=".xlsx" multiple hidden>
        <div class="drop-ico" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>
        </div>
        <div class="drop-title">Schedule (section subjects)</div>
        <div class="drop-sub" id="subSched">Drop .xlsx files here. You can select multiple files.</div>
        <div class="chips" id="chipsSched"></div>
      </div>
    </div>

    <section class="room-config" id="roomConfig" hidden aria-labelledby="roomConfigTitle">
      <div>
        <h3 id="roomConfigTitle">Room quantities</h3>
        <p class="muted">Room types are detected from your schedule files. Enter the number of available rooms for each type.</p>
      </div>
      <div class="room-type-grid" id="roomTypeFields"></div>
    </section>

    <div class="actions">
      <button class="btn btn-primary" id="runBtn" disabled>Generate schedule</button>
      <button class="btn btn-ghost" id="resetBtn" type="button">Clear files</button>
      <span class="muted" id="runHint">Add both file types to generate a schedule.</span>
    </div>
    <p class="muted small">Your first schedule generation is free. Each generation after that costs ₱150.</p>
    <div class="alert alert-danger" id="importError" hidden role="alert"></div>
  </section>

  <div class="payment-overlay" id="paymentOverlay" hidden>
    <section class="modal-box small payment-dialog" role="dialog" aria-modal="true" aria-labelledby="paymentTitle" aria-describedby="paymentNotice">
      <div class="modal-head">
        <h2 id="paymentTitle">Payment required</h2>
        <button class="icon-btn" id="paymentClose" type="button" aria-label="Close payment panel">×</button>
      </div>
      <div class="modal-body">
        <p>Generate one more schedule for <strong id="paymentAmount">₱150</strong>.</p>
        <div class="payment-methods" aria-label="Payment option graphics">
          <span class="payment-provider gcash">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M16 15h2"/></svg>
            <strong>GCash</strong>
          </span>
          <span class="payment-provider maya">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M16 15h2"/></svg>
            <strong>Maya</strong>
          </span>
        </div>
        <div class="payment-qr" aria-label="Payment QR graphic preview">
          <svg viewBox="0 0 168 168" aria-hidden="true">
            <rect width="168" height="168" fill="#fff"/>
            <g fill="#172b43">
              <path d="M12 12h42v42H12zm9 9v24h24V21zM114 12h42v42h-42zm9 9v24h24V21zM12 114h42v42H12zm9 9v24h24v-24z"/>
              <path d="M66 12h12v12H66zm18 0h12v24H84zm-18 18h12v12H66zm18 12h12v12H84zm18-18h6v12h-6zM60 60h12v12H60zm18 0h12v12H78zm18 0h12v12H96zm18 0h12v12h-12zm18 0h12v12h-12zM12 66h12v12H12zm18 0h12v12H30zm24 0h6v12h-6zm-42 18h12v12H12zm18 0h18v12H30zm24 0h12v12H54zm18 0h12v12H72zm18 0h12v12H90zm18 0h12v12h-12zm18 0h12v12h-12zm18 0h12v12h-12zM60 102h12v12H60zm18 0h12v12H78zm18 0h12v12H96zm18 0h12v12h-12zm18 0h12v12h-12zM66 120h12v12H66zm18 0h12v24H84zm18 0h12v12h-12zm18 18h12v12h-12zm18-18h12v24h-12z"/>
            </g>
          </svg>
        </div>
        <p class="muted small payment-notice" id="paymentNotice">No real payment is processed.</p>
        <div class="modal-actions">
          <button class="btn btn-ghost" id="paymentCancel" type="button">Cancel</button>
          <button class="btn btn-primary" id="paymentContinue" type="button">Done.</button>
        </div>
      </div>
    </section>
  </div>

  <!-- ===================== STEP 2: PROGRESS ===================== -->
  <section class="card" id="progressCard" hidden aria-labelledby="progTitle" aria-live="polite">
    <div class="card-head">
      <h2 id="progTitle"><span class="step">2</span> Generating schedule</h2>
      <button class="btn btn-ghost btn-sm" id="stopBtn" type="button">Stop and use the best result so far</button>
    </div>
    <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="barWrap"><div class="bar-fill" id="barFill"></div></div>
    <p class="prog-msg" id="progMsg">Starting...</p>
  </section>

  <!-- ===================== STEP 3: RESULTS ===================== -->
  <section id="resultArea" hidden>

    <div class="card" aria-labelledby="resTitle">
      <div class="card-head">
        <h2 id="resTitle"><span class="step">3</span> Results</h2>
        <div class="export-bar">
          <a class="btn btn-ghost btn-sm" id="dlConflict" href="#">Conflict report (.xlsx)</a>
          <a class="btn btn-primary btn-sm" id="dlZip" href="#">Download all (.zip)</a>
        </div>
      </div>
      <div class="stats" id="stats"></div>
    </div>

    <div class="card problems" id="problemsCard" hidden aria-labelledby="probTitle">
      <div class="card-head">
        <h2 id="probTitle">Needs attention</h2>
        <div class="seg" role="group" aria-label="Filter">
          <button class="seg-btn on" data-f="all">All</button>
          <button class="seg-btn" data-f="unsched">Unscheduled</button>
          <button class="seg-btn" data-f="conflict">Conflict</button>
        </div>
      </div>
      <p class="muted" id="probIntro"></p>
      <div class="table-wrap"><table class="data" id="probTable">
        <thead><tr><th>Type</th><th>Program / Year</th><th>Section</th><th>Subject</th><th>Instructor</th><th>Reason</th></tr></thead>
        <tbody></tbody>
      </table></div>
    </div>

    <div class="alert alert-ok" id="allGood" hidden>No conflicts. All subjects were scheduled.</div>

    <div class="card timetable-card" id="timetableCard" aria-labelledby="viewTitle">
      <div class="card-head timetable-head">
        <h2 id="viewTitle">View timetable</h2>
        <div class="timetable-controls">
          <div class="viewpick">
            <div class="seg" role="group" aria-label="View type">
              <button class="seg-btn on" data-v="section">Section</button>
              <button class="seg-btn" data-v="instructor">Instructor</button>
              <button class="seg-btn" data-v="room">Room</button>
            </div>
            <label class="sr-only" for="viewSelect">Select a timetable</label>
            <select id="viewSelect"></select>
          </div>
          <button class="btn btn-ghost btn-sm timetable-size-toggle" id="timetableSizeToggle" type="button" aria-controls="tt" aria-pressed="false" title="Enlarge timetable">
            <svg class="fullscreen-expand-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3M21 16v3a2 2 0 0 1-2 2h-3"/></svg>
            <svg class="fullscreen-minimize-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3v5H3M21 8h-5V3M3 16h5v5M16 21v-5h5"/></svg>
            <span id="timetableSizeLabel">Full Screen</span>
          </button>
        </div>
      </div>
      <div class="legend" id="legend"></div>
      <div class="tt-scroll"><div class="tt" id="tt"></div></div>
    </div>
  </section>
</main>

<div class="toasts" id="toasts" aria-live="polite"></div>
<?php render_footer(); ?>
