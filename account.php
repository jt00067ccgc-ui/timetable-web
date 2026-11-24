<?php
require_once __DIR__ . '/includes/bootstrap.php';
require_once __DIR__ . '/includes/layout.php';
$user = require_login();

if ($_SERVER['REQUEST_METHOD'] === 'POST' && in_array($_POST['account_action'] ?? '', ['deactivate_account', 'delete_account'], true)) {
    if (!csrf_check(is_string($_POST['t'] ?? null) ? $_POST['t'] : '')) {
        $_SESSION['flash_error'] = 'Your session expired. Please try again.';
        redirect('account.php');
    }
    if (($user['role'] ?? 'user') !== 'user') {
        $_SESSION['flash_error'] = 'Administrator accounts cannot be deactivated or deleted here.';
        redirect('account.php');
    }

    if ($_POST['account_action'] === 'deactivate_account') {
        $st = db()->prepare("UPDATE users SET status = 'deactivated' WHERE id = ? AND role = 'user' AND status = 'active'");
        $st->execute([(int)$user['id']]);
        if ($st->rowCount() !== 1) {
            $_SESSION['flash_error'] = 'This account could not be deactivated. Please try again.';
            redirect('account.php');
        }
        $_SESSION['flash_info'] = 'Your account has been deactivated. Contact an administrator if you need access restored.';
    } else {
        soft_delete_user_account($user);
        $_SESSION['flash_info'] = 'Your account has been deleted and your personal details anonymized.';
    }

    unset($_SESSION['uid']);
    session_regenerate_id(true);
    redirect('login.php');
}

if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['account_action'] ?? '') === 'update_profile') {
    if (!csrf_check(is_string($_POST['t'] ?? null) ? $_POST['t'] : '')) {
        $_SESSION['flash_error'] = 'Your session expired. Please try again.';
        redirect('account.php');
    }

    $firstName = is_string($_POST['first_name'] ?? null) ? trim($_POST['first_name']) : '';
    $lastName = is_string($_POST['last_name'] ?? null) ? trim($_POST['last_name']) : '';
    if ($firstName === '' || strlen($firstName) > 160 || $lastName === '' || strlen($lastName) > 160) {
        $_SESSION['flash_error'] = 'Enter a valid first and last name.';
        redirect('account.php');
    }

    $profilePath = $user['profile_path'] ?? null;
    $newProfilePath = null;
    if (!empty($_FILES['profile_image']) && $_FILES['profile_image']['error'] !== UPLOAD_ERR_NO_FILE) {
        try {
            $newProfilePath = store_profile_image($_FILES['profile_image']);
            $profilePath = $newProfilePath;
        } catch (RuntimeException $ex) {
            $_SESSION['flash_error'] = $ex->getMessage();
            redirect('account.php');
        }
    }

    try {
        db()->prepare('UPDATE users SET first_name=?, last_name=?, profile_path=? WHERE id=?')
            ->execute([$firstName, $lastName, $profilePath, $user['id']]);
    } catch (Throwable $ex) {
        if ($newProfilePath !== null) @unlink(PROFILE_DIR . '/' . $newProfilePath);
        throw $ex;
    }

    $oldProfilePath = (string)($user['profile_path'] ?? '');
    if ($newProfilePath !== null && preg_match('/^[a-f0-9]{32}\.(jpg|png|gif|webp)$/', $oldProfilePath)) {
        @unlink(PROFILE_DIR . '/' . $oldProfilePath);
    }
    $_SESSION['flash_info'] = 'Your account details have been updated.';
    redirect('account.php');
}

$flash = $_SESSION['flash_info'] ?? '';
$error = $_SESSION['flash_error'] ?? '';
unset($_SESSION['flash_info'], $_SESSION['flash_error']);
$user = current_user();

render_head('Account', $user, 'account');
?>
<main class="page account-page" id="acct">
  <div class="page-heading">
    <div>
      <p class="eyebrow">PERSONAL WORKSPACE</p>
      <h1 class="page-title">Account</h1>
      <p class="page-subtitle">View and update your account information.</p>
    </div>
  </div>

  <?php if ($flash): ?><div class="alert alert-ok" role="status"><?= e($flash) ?></div><?php endif; ?>
  <?php if ($error): ?><div class="alert alert-danger" role="alert"><?= e($error) ?></div><?php endif; ?>

  <section class="card account-profile-card">
    <div class="section-heading">
      <div>
        <p class="eyebrow">YOUR DETAILS</p>
        <h2>Profile information</h2>
      </div>
      <button class="btn btn-primary" id="openProfileEditor" type="button" aria-haspopup="dialog">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>
        Edit profile
      </button>
    </div>

    <div class="profile">
      <?php if (!empty($user['profile_path'])): ?>
        <img class="avatar-lg" src="profile.php" alt="">
      <?php else: ?>
        <span class="avatar-lg avatar-fallback"><?= e(strtoupper(substr(user_display_name($user), 0, 1))) ?></span>
      <?php endif; ?>
      <div>
        <div class="profile-name"><?= e(user_display_name($user)) ?></div>
        <div class="muted"><?= e($user['email']) ?></div>
        <span class="account-status"><i aria-hidden="true"></i> Account active</span>
      </div>
    </div>

    <div class="profile-meta">
      <div><span class="meta-label">First name</span><strong><?= e($user['first_name']) ?></strong></div>
      <div><span class="meta-label">Last name</span><strong><?= e($user['last_name']) ?></strong></div>
      <div><span class="meta-label">Email address</span><strong><?= e($user['email']) ?></strong></div>
      <div><span class="meta-label">Member since</span><strong><?= e(date('M j, Y', strtotime($user['created_at'] ?? 'now'))) ?></strong></div>
    </div>
  </section>

  <?php if (($user['role'] ?? 'user') === 'user'): ?>
    <section class="card account-lifecycle-card" aria-labelledby="accountStatusTitle">
      <div class="section-heading">
        <div>
          <p class="eyebrow">ACCOUNT ACCESS</p>
          <h2 id="accountStatusTitle">Account status</h2>
        </div>
        <span class="pill pill-ok">Active</span>
      </div>
      <p class="muted">Deactivate your account to temporarily stop access, or delete it to anonymize your profile and permanently disable sign-in.</p>
      <div class="account-lifecycle-actions">
        <form method="post" data-confirm="Deactivate your account? You will be signed out. An administrator can restore access.">
          <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
          <input type="hidden" name="account_action" value="deactivate_account">
          <button class="btn btn-ghost" type="submit">Deactivate account</button>
        </form>
        <form method="post" data-confirm="Delete your account? Your personal details and profile photo will be anonymized, and your schedule records will be retained. This cannot be undone.">
          <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
          <input type="hidden" name="account_action" value="delete_account">
          <button class="btn btn-danger" type="submit">Delete account</button>
        </form>
      </div>
      <p class="small muted">Deleted accounts cannot be restored. Schedule history is retained without your personal profile details.</p>
    </section>
  <?php endif; ?>

</main>
<div class="modal" id="profileModal" hidden role="dialog" aria-modal="true" aria-labelledby="profileModalTitle" data-open="<?= $error ? '1' : '0' ?>">
  <div class="modal-box small">
    <div class="modal-head">
      <div>
        <p class="eyebrow">ACCOUNT SETTINGS</p>
        <h2 id="profileModalTitle">Edit profile</h2>
      </div>
      <button class="icon-btn" type="button" data-close aria-label="Close profile editor">×</button>
    </div>
    <div class="modal-body">
      <p class="muted">Update your name or choose a new profile photo.</p>
      <form method="post" class="auth-form account-form" enctype="multipart/form-data">
        <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
        <input type="hidden" name="account_action" value="update_profile">
        <label for="firstName">First name</label>
        <input id="firstName" name="first_name" type="text" autocomplete="given-name" maxlength="160" value="<?= e($user['first_name']) ?>" required>
        <label for="lastName">Last name</label>
        <input id="lastName" name="last_name" type="text" autocomplete="family-name" maxlength="160" value="<?= e($user['last_name']) ?>" required>
        <label for="profileImage">Profile photo <span class="muted">(optional)</span></label>
        <input id="profileImage" name="profile_image" type="file" accept="image/jpeg,image/png,image/gif,image/webp">
        <div class="modal-actions">
          <button class="btn btn-ghost" type="button" data-close>Cancel</button>
          <button class="btn btn-primary" type="submit">Save changes</button>
        </div>
      </form>
    </div>
  </div>
</div>
<div class="toasts" id="toasts" aria-live="polite"></div>
<?php render_footer(); ?>
