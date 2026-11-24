<?php
require_once __DIR__ . '/includes/bootstrap.php';
require_once __DIR__ . '/includes/layout.php';
$admin = require_admin();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!csrf_check(is_string($_POST['t'] ?? null) ? $_POST['t'] : '')) {
        $_SESSION['flash_error'] = 'Your session expired. Please try again.';
        redirect('admin.php');
    }

    $action = is_string($_POST['admin_action'] ?? null) ? $_POST['admin_action'] : '';
    $targetId = filter_var($_POST['user_id'] ?? null, FILTER_VALIDATE_INT);
    if ($targetId === false || $targetId < 1 || !in_array($action, ['activate', 'deactivate', 'delete'], true)) {
        $_SESSION['flash_error'] = 'Choose a valid user action.';
        redirect('admin.php');
    }

    $st = db()->prepare('SELECT * FROM users WHERE id = ?');
    $st->execute([$targetId]);
    $target = $st->fetch();
    if (!$target) {
        $_SESSION['flash_error'] = 'This account could not be found.';
        redirect('admin.php');
    }
    if ((int)$target['id'] === (int)$admin['id'] || $target['role'] !== 'user') {
        $_SESSION['flash_error'] = 'Administrator accounts cannot be changed here.';
        redirect('admin.php');
    }

    if ($action === 'delete') {
        soft_delete_user_account($target);
        $_SESSION['flash_info'] = 'The user account was anonymized and marked as deleted. Schedule records were retained.';
        redirect('admin.php');
    }

    $expectedStatus = $action === 'activate' ? 'deactivated' : 'active';
    $newStatus = $action === 'activate' ? 'active' : 'deactivated';
    if ($target['status'] !== $expectedStatus) {
        $_SESSION['flash_error'] = 'That status change is not available for this account.';
        redirect('admin.php');
    }

    $st = db()->prepare('UPDATE users SET status = ? WHERE id = ? AND role = ? AND status = ?');
    $st->execute([$newStatus, $targetId, 'user', $expectedStatus]);
    if ($st->rowCount() !== 1) {
        $_SESSION['flash_error'] = 'The account status could not be changed. Please try again.';
        redirect('admin.php');
    }
    $_SESSION['flash_info'] = $newStatus === 'active'
        ? 'The user account has been reactivated.'
        : 'The user account has been deactivated.';
    redirect('admin.php');
}

$flash = $_SESSION['flash_info'] ?? '';
$error = $_SESSION['flash_error'] ?? '';
unset($_SESSION['flash_info'], $_SESSION['flash_error']);
$users = db()->query("SELECT u.id, u.email, u.first_name, u.last_name, u.created_at, u.last_login,
        u.role, u.status, COUNT(j.id) AS schedule_count
    FROM users u
    LEFT JOIN jobs j ON j.user_id = u.id
    GROUP BY u.id
    ORDER BY CASE u.status WHEN 'active' THEN 0 WHEN 'deactivated' THEN 1 ELSE 2 END,
        u.created_at DESC, u.id DESC")->fetchAll();

render_head('User Management', $admin, 'admin');
?>
<main class="page admin-page">
  <div class="page-heading">
    <div>
      <p class="eyebrow">ADMINISTRATION</p>
      <h1 class="page-title">User Management</h1>
      <p class="page-subtitle">Review account status and manage access for regular user accounts.</p>
    </div>
    <span class="pill"><?= count($users) ?> accounts</span>
  </div>

  <?php if ($flash): ?><div class="alert alert-ok" role="status"><?= e($flash) ?></div><?php endif; ?>
  <?php if ($error): ?><div class="alert alert-danger" role="alert"><?= e($error) ?></div><?php endif; ?>

  <section class="card admin-users-card">
    <div class="admin-note">
      <strong>Account status</strong>
      <span class="muted">Deactivated users can be reactivated. Deleted profiles are anonymized and cannot be restored; their schedule records are retained.</span>
    </div>
    <div class="table-wrap">
      <table class="data admin-users-table">
        <thead>
          <tr><th>User</th><th>Email</th><th>Role</th><th>Status</th><th>Schedules</th><th>Joined</th><th>Last sign-in</th><th>Actions</th></tr>
        </thead>
        <tbody>
        <?php foreach ($users as $managedUser):
            $statusClass = match ($managedUser['status']) {
                'active' => 'pill-ok',
                'deactivated' => 'pill-warn',
                default => 'pill-bad',
            };
        ?>
          <tr>
            <td><strong><?= e(user_display_name($managedUser)) ?></strong></td>
            <td><?= $managedUser['status'] === 'deleted' ? '<span class="muted">—</span>' : e($managedUser['email']) ?></td>
            <td><span class="pill"><?= e(ucfirst($managedUser['role'])) ?></span></td>
            <td><span class="pill <?= e($statusClass) ?>"><?= e(ucfirst($managedUser['status'])) ?></span></td>
            <td><?= (int)$managedUser['schedule_count'] ?></td>
            <td><?= e(date('M j, Y', strtotime($managedUser['created_at'] ?? 'now'))) ?></td>
            <td><?= $managedUser['last_login'] ? e(date('M j, Y', strtotime($managedUser['last_login']))) : '<span class="muted">Never</span>' ?></td>
            <td class="admin-user-actions">
              <?php if ($managedUser['role'] !== 'user'): ?>
                <span class="muted small"><?= (int)$managedUser['id'] === (int)$admin['id'] ? 'Current admin' : 'Protected admin' ?></span>
              <?php elseif ($managedUser['status'] === 'active'): ?>
                <form method="post" class="inline-action">
                  <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
                  <input type="hidden" name="user_id" value="<?= (int)$managedUser['id'] ?>">
                  <input type="hidden" name="admin_action" value="deactivate">
                  <button class="btn btn-ghost btn-sm" type="submit">Deactivate</button>
                </form>
                <form method="post" class="inline-action" data-confirm="Delete this account? Personal details will be anonymized; schedule records will be retained.">
                  <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
                  <input type="hidden" name="user_id" value="<?= (int)$managedUser['id'] ?>">
                  <input type="hidden" name="admin_action" value="delete">
                  <button class="btn btn-danger btn-sm" type="submit">Delete</button>
                </form>
              <?php elseif ($managedUser['status'] === 'deactivated'): ?>
                <form method="post" class="inline-action">
                  <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
                  <input type="hidden" name="user_id" value="<?= (int)$managedUser['id'] ?>">
                  <input type="hidden" name="admin_action" value="activate">
                  <button class="btn btn-primary btn-sm" type="submit">Reactivate</button>
                </form>
                <form method="post" class="inline-action" data-confirm="Delete this account? Personal details will be anonymized; schedule records will be retained.">
                  <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
                  <input type="hidden" name="user_id" value="<?= (int)$managedUser['id'] ?>">
                  <input type="hidden" name="admin_action" value="delete">
                  <button class="btn btn-danger btn-sm" type="submit">Delete</button>
                </form>
              <?php else: ?>
                <span class="muted">No actions</span>
              <?php endif; ?>
            </td>
          </tr>
        <?php endforeach; ?>
        </tbody>
      </table>
    </div>
  </section>
</main>
<div class="toasts" id="toasts" aria-live="polite"></div>
<?php render_footer(); ?>
