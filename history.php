<?php
require_once __DIR__ . '/includes/bootstrap.php';
require_once __DIR__ . '/includes/layout.php';
$user = require_login();

$st = db()->prepare('SELECT * FROM jobs WHERE user_id = ? ORDER BY created_at DESC');
$st->execute([$user['id']]);
$jobs = $st->fetchAll();
$flash = $_SESSION['flash_info'] ?? '';
unset($_SESSION['flash_info']);

render_head('History', $user, 'history');
?>
<main class="page history-page">
  <div class="page-heading">
    <div>
      <p class="eyebrow">YOUR WORKSPACE</p>
      <h1 class="page-title">Schedule history</h1>
      <p class="page-subtitle">Review, reopen, download, or remove your previous schedules.</p>
    </div>
    <a class="btn btn-primary" href="index.php">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>
      Generate schedule
    </a>
  </div>

  <?php if ($flash): ?><div class="alert alert-ok" role="status"><?= e($flash) ?></div><?php endif; ?>

  <section class="card history-card">
    <?php if (!$jobs): ?>
      <div class="empty-state">
        <span class="empty-state-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 2.64-6.36L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/></svg>
        </span>
        <h2>No schedules yet</h2>
        <p class="muted">Schedules you generate will appear here.</p>
        <a class="btn btn-primary" href="index.php">Create your first schedule</a>
      </div>
    <?php else: ?>
      <div class="table-wrap">
        <table class="data history-table">
          <thead><tr><th>Date created</th><th>Uploaded files</th><th>Result</th><th>Actions</th></tr></thead>
          <tbody>
          <?php foreach ($jobs as $job):
              $summary = json_decode($job['summary'] ?? '', true);
              $scheduleNames = json_decode($job['sched_names'] ?? '[]', true) ?: [];
          ?>
            <tr>
              <td><?= e(date('M j, Y, g:i A', strtotime($job['created_at']))) ?></td>
              <td class="history-files">
                <strong><?= e($job['inst_name'] ?: 'Instructor file') ?></strong>
                <span class="muted"><?= e(implode(', ', $scheduleNames)) ?></span>
              </td>
              <td>
                <?php if ($job['status'] === 'done' && $summary): ?>
                  <span class="history-result"><?= (int)$summary['scheduled'] ?>/<?= (int)$summary['total'] ?> scheduled</span>
                  <?php if (!empty($summary['unscheduled'])): ?><span class="pill pill-bad"><?= (int)$summary['unscheduled'] ?> unscheduled</span><?php endif; ?>
                <?php elseif ($job['status'] === 'error'): ?>
                  <span class="pill pill-bad">Error</span>
                <?php else: ?>
                  <span class="pill">Running or incomplete</span>
                <?php endif; ?>
              </td>
              <td class="row-actions">
                <?php if ($job['status'] === 'done'): ?>
                  <a class="btn btn-ghost btn-sm icon-action" href="index.php?job=<?= e($job['id']) ?>" title="Open schedule" aria-label="Open schedule from <?= e(date('M j, Y', strtotime($job['created_at']))) ?>">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9"/><path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5"/></svg>
                  </a>
                  <a class="btn btn-secondary btn-sm icon-action" href="api.php?action=download&amp;job=<?= e($job['id']) ?>" title="Download ZIP" aria-label="Download ZIP for schedule from <?= e(date('M j, Y', strtotime($job['created_at']))) ?>">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12M7 10l5 5 5-5M4 20h16"/></svg>
                  </a>
                <?php endif; ?>
                <button class="btn btn-danger btn-sm icon-action" type="button" data-del="<?= e($job['id']) ?>" title="Delete schedule" aria-label="Delete schedule from <?= e(date('M j, Y', strtotime($job['created_at']))) ?>">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M5 7l1 14h12l1-14M9 7V4h6v3"/></svg>
                </button>
              </td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    <?php endif; ?>
  </section>
</main>
<div class="toasts" id="toasts" aria-live="polite"></div>
<?php render_footer(); ?>
