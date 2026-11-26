<?php
/** Shared application shell for authenticated pages. */
function render_head(string $title, array $user, string $active): void {
    $preferences = user_preferences((int)$user['id']);
    ?>
<!doctype html>
<html lang="en" data-theme="<?= e($preferences['theme']) ?>" data-font-size="<?= e($preferences['font_size']) ?>" data-accent="<?= e($preferences['accent']) ?>">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="csrf" content="<?= e(csrf_token()) ?>">
<title><?= e($title) ?> — Smart Class Scheduling</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@600;700;800&family=Source+Sans+3:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/app.css?v=<?= filemtime(__DIR__ . '/../assets/app.css') ?>">
</head>
<body>
<div class="app-shell" id="appShell">
  <script>
    try {
      if (!window.matchMedia('(max-width:760px)').matches && localStorage.getItem('tt_sidebar_collapsed') === '1') {
        document.getElementById('appShell').classList.add('sidebar-collapsed');
      }
    } catch {}
  </script>
  <aside class="sidebar" id="appSidebar" aria-label="Main navigation">
    <div class="sidebar-brand">
      <a class="brand-badge" href="index.php" aria-label="Smart Class Scheduling home">
        <img src="logo.png" alt="Smart Class Scheduling">
      </a>
    </div>
    <nav class="sidebar-nav">
      <p class="sidebar-label">WORKSPACE</p>
      <?php if (($user['role'] ?? 'user') !== 'admin'): ?>
        <a class="sidebar-link <?= $active === 'home' ? 'active' : '' ?>" href="index.php" title="Generate Schedule" aria-label="Generate Schedule" <?= $active === 'home' ? 'aria-current="page"' : '' ?>>
          <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="17" rx="2"/><path d="M16 2v4M8 2v4M3 10h18M8 14h3M8 17h7"/></svg>
          <span>Generate Schedule</span>
        </a>
      <?php endif; ?>
      <a class="sidebar-link <?= $active === 'account' ? 'active' : '' ?>" href="account.php" title="Account" aria-label="Account" <?= $active === 'account' ? 'aria-current="page"' : '' ?>>
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>
        <span>Account</span>
      </a>
      <?php if (($user['role'] ?? 'user') !== 'admin'): ?>
        <a class="sidebar-link <?= $active === 'history' ? 'active' : '' ?>" href="history.php" title="History" aria-label="History" <?= $active === 'history' ? 'aria-current="page"' : '' ?>>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12a9 9 0 1 0 2.64-6.36L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/></svg>
          <span>History</span>
        </a>
      <?php endif; ?>
      <?php if (($user['role'] ?? 'user') === 'admin'): ?>
        <a class="sidebar-link <?= $active === 'admin' ? 'active' : '' ?>" href="admin.php" title="User Management" aria-label="User Management" <?= $active === 'admin' ? 'aria-current="page"' : '' ?>>
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20v-1a6.5 6.5 0 0 1 13 0v1M17 5a3.5 3.5 0 0 1 0 6.8M18 14a5 5 0 0 1 3.5 4.8V20"/></svg>
          <span>User Management</span>
        </a>
      <?php endif; ?>
      <a class="sidebar-link <?= $active === 'settings' ? 'active' : '' ?>" href="settings.php" title="Settings" aria-label="Settings" <?= $active === 'settings' ? 'aria-current="page"' : '' ?>>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z"/><path d="m19.4 15 .1.1a1.8 1.8 0 1 1-2.5 2.5l-.1-.1a1.8 1.8 0 0 0-3 .9v.2a1.8 1.8 0 1 1-3.6 0v-.2a1.8 1.8 0 0 0-3-.9l-.1.1a1.8 1.8 0 1 1-2.5-2.5l.1-.1a1.8 1.8 0 0 0-.9-3h-.2a1.8 1.8 0 1 1 0-3.6h.2a1.8 1.8 0 0 0 .9-3l-.1-.1a1.8 1.8 0 1 1 2.5-2.5l.1.1a1.8 1.8 0 0 0 3-.9v-.2a1.8 1.8 0 1 1 3.6 0v.2a1.8 1.8 0 0 0 3 .9l.1-.1a1.8 1.8 0 1 1 2.5 2.5l-.1.1a1.8 1.8 0 0 0 .9 3h.2a1.8 1.8 0 1 1 0 3.6h-.2a1.8 1.8 0 0 0-.9 3Z"/></svg>
        <span>Settings</span>
      </a>
    </nav>
    <div class="sidebar-footer">
      <a class="sidebar-user" href="account.php" title="<?= e($user['email']) ?>">
        <?php if (!empty($user['profile_path'])): ?><img src="profile.php" alt=""><?php else: ?><span class="avatar-fallback"><?= e(strtoupper(substr(user_display_name($user), 0, 1))) ?></span><?php endif; ?>
        <span><?= e(user_display_name($user)) ?></span>
      </a>
      <a class="sidebar-link sidebar-signout" href="login.php?logout=1&amp;t=<?= e(csrf_token()) ?>" title="Sign out" aria-label="Sign out">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 17l5-5-5-5M15 12H3M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6"/></svg>
        <span>Sign out</span>
      </a>
    </div>
  </aside>
  <button class="sidebar-scrim" id="sidebarScrim" type="button" aria-label="Close navigation" hidden></button>
  <div class="app-main">
    <header class="app-topbar">
      <button class="sidebar-toggle" id="sidebarToggle" type="button" aria-label="Collapse sidebar" aria-controls="appSidebar" aria-expanded="true">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
      </button>
      <div class="app-topbar-title"><span class="eyebrow">WORKSPACE</span><strong><?= e($title) ?></strong></div>
      <div class="topright">
        <button type="button" class="bell" id="bellBtn" aria-label="Notifications" aria-expanded="false">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg>
          <span class="bell-count" id="bellCount" hidden>0</span>
        </button>
        <div class="bell-panel" id="bellPanel" hidden>
          <div class="bell-head"><b>Notifications</b><button type="button" class="btn btn-ghost btn-sm bell-clear" id="bellClear">Clear all</button></div>
          <ul id="bellList"><li class="muted pad">No notifications yet.</li></ul>
        </div>
      </div>
    </header>
<?php }

function render_footer(): void { ?>
  </div>
  <button class="floating-help" id="openHelpFloating" type="button" aria-label="Open help guide" aria-haspopup="dialog">?</button>
  <?php render_help_modal(); ?>
</div>
<script src="assets/app.js?v=<?= filemtime(__DIR__ . '/../assets/app.js') ?>"></script>
</body>
</html>
<?php }

function render_help_modal(): void { ?>
<div class="modal" id="helpModal" hidden role="dialog" aria-modal="true" aria-labelledby="helpTitle">
  <div class="modal-box">
    <div class="modal-head">
      <div>
        <p class="eyebrow">SMART CLASS SCHEDULING</p>
        <h2 id="helpTitle">Help &amp; quick guide</h2>
      </div>
      <button class="icon-btn" id="closeHelp" aria-label="Close">×</button>
    </div>
    <div class="modal-body">
      <ol class="help-steps">
        <li><b>Prepare two Excel files.</b> One for instructor preferences and one for section schedules. Templates are available in the Import card.</li>
        <li><b>Upload both files.</b> Drag and drop them into the boxes or click a box to browse. You can upload multiple schedule files (one file per program).</li>
        <li><b>Select "Generate schedule".</b> Track the progress, or select "Stop" to use the best result found so far.</li>
        <li><b>Review notifications.</b> Unscheduled subjects and conflicts appear in the results list and in the notification panel.</li>
        <li><b>View the timetable.</b> Choose a section, instructor, or room to view its weekly timetable.</li>
        <li><b>Export results.</b> Download a ZIP containing the schedules and conflict report.</li>
      </ol>

      <h3>Instructor preference file format</h3>
      <p class="muted">Use one sheet with one row per instructor.</p>
      <div class="table-wrap"><table class="mini">
        <thead><tr><th>Instructor</th><th>Can Teach</th><th>Preferred Days</th></tr></thead>
        <tbody><tr><td>Mr Cruz</td><td>BA101, BA102, GE101</td><td>Mon, Wed, Fri</td></tr></tbody>
      </table></div>
      <ul class="plain">
        <li><b>Can Teach</b>: comma-separated subject codes the instructor can teach.</li>
        <li><b>Preferred Days</b> (optional): <code>Mon Tue Wed Thu Fri Sat</code>.</li>
      </ul>

      <h3>Schedule file format</h3>
      <ul class="plain">
        <li>The <b>file name</b> is the program name (for example, <code>BA.xlsx</code> → BA).</li>
        <li>The <b>sheet name</b> is the year level (for example, <code>1st Year</code> or <code>2nd Year</code>).</li>
      </ul>
      <div class="table-wrap"><table class="mini">
        <thead><tr><th>Section</th><th>Subject Code</th><th>Description</th><th>Duration Hours</th><th>Room Type</th></tr></thead>
        <tbody><tr><td>BA1-1</td><td>BA101</td><td>Principles of Management</td><td>3</td><td>Lecture</td></tr>
        <tr><td>BA1-1</td><td>IT101</td><td>Intro to Computing</td><td>3</td><td>ComLab</td></tr></tbody>
      </table></div>
      <ul class="plain">
        <li><b>Duration Hours</b>: 1, 1.5, 2, 3, 4, 5, or 6.</li>
        <li><b>Room Type</b>: Lecture Room, Computer Laboratory (ComLab), Science Lab (SciLab), Gym, or a custom type listed in the Excel file. Online and Virtual are treated as Lecture.</li>
      </ul>
      <p class="muted">After uploading schedules, set the available room quantity for every detected room type.</p>

      <h3>Troubleshooting</h3>
      <ul class="plain">
        <li><b>Unscheduled subjects</b>: no eligible instructor may be listed for the subject in "Can Teach", or eligible instructors may be fully booked. Update the instructor file or subject code, then generate the schedule again.</li>
        <li><b>Conflicts</b>: a schedule was created with a constraint violation, such as a class outside an instructor's preferred days. Details appear in the results list.</li>
      </ul>
    </div>
  </div>
</div>
<?php }
