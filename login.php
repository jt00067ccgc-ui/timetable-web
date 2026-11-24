<?php
require_once __DIR__ . '/includes/bootstrap.php';
require_once __DIR__ . '/includes/password_reset.php';

if (isset($_GET['logout'])) {
    if (csrf_check($_GET['t'] ?? '')) {
        $_SESSION = [];
        session_destroy();
    }
    redirect('login.php');
}

if (current_user()) redirect('index.php');

$modeParam = $_GET['mode'] ?? 'login';
$mode = is_string($modeParam) && in_array($modeParam, ['login', 'register', 'forgot', 'reset'], true)
    ? $modeParam
    : 'login';
if ($mode === 'reset' && empty($_SESSION['password_reset_email'])) {
    redirect('login.php?mode=forgot');
}
$error = $_SESSION['flash_error'] ?? '';
$info  = $_SESSION['flash_info'] ?? '';
unset($_SESSION['flash_error'], $_SESSION['flash_info']);

function fail(string $msg, ?string $redirectMode = null): void {
    global $mode;
    $_SESSION['flash_error'] = $msg;
    redirect('login.php?mode=' . ($redirectMode ?? $mode));
}

$authAction = $_POST['auth_action'] ?? '';
if ($_SERVER['REQUEST_METHOD'] === 'POST' && in_array($authAction, ['request_password_reset', 'reset_password'], true)) {
    $authMode = $authAction === 'request_password_reset' ? 'forgot' : 'reset';
    $csrfToken = $_POST['t'] ?? '';
    if (!csrf_check(is_string($csrfToken) ? $csrfToken : '')) fail('Your session expired. Please try again.', $authMode);

    if ($authAction === 'request_password_reset') {
        $emailInput = $_POST['email'] ?? '';
        $email = is_string($emailInput) ? strtolower(trim($emailInput)) : '';
        if (strlen($email) > 254 || !filter_var($email, FILTER_VALIDATE_EMAIL)) {
            fail('Enter a valid email address.', 'forgot');
        }
        if (!password_reset_delivery_ready()) {
            fail('Password reset is temporarily unavailable. Please contact the administrator.', 'forgot');
        }

        if (!password_reset_rate_limited($email)) {
            $st = db()->prepare("SELECT id, email, first_name, last_name FROM users WHERE email = ? AND status = 'active'");
            $st->execute([$email]);
            $account = $st->fetch();
            if ($account) {
                $code = str_pad((string)random_int(0, 999999), 6, '0', STR_PAD_LEFT);
                $codeHash = password_hash($code, PASSWORD_DEFAULT);
                $requestedAt = time();
                try {
                    db()->prepare('INSERT OR REPLACE INTO password_reset_codes
                        (email, code_hash, expires_at, attempts, requested_at) VALUES (?, ?, ?, 0, ?)')
                        ->execute([$email, $codeHash, $requestedAt + 600, $requestedAt]);
                    send_password_reset_code($account, $code);
                } catch (Throwable $ex) {
                    error_log('Password reset email delivery failed: ' . $ex->getMessage());
                    db()->prepare('DELETE FROM password_reset_codes WHERE email = ? AND code_hash = ?')
                        ->execute([$email, $codeHash]);
                }
            }
        }

        $_SESSION['password_reset_email'] = $email;
        $_SESSION['flash_info'] = 'If an active account uses that email, a reset code has been requested. If it does not arrive shortly, contact the administrator.';
        redirect('login.php?mode=reset');
    }

    $email = (string)($_SESSION['password_reset_email'] ?? '');
    $codeInput = $_POST['code'] ?? '';
    $code = is_string($codeInput) ? trim($codeInput) : '';
    $password = $_POST['password'] ?? '';
    $passwordConfirm = $_POST['password_confirm'] ?? '';
    if ($email === '' || !is_string($password) || !is_string($passwordConfirm)) {
        fail('Request a new reset code and try again.', 'forgot');
    }
    if (!preg_match('/^\d{6}$/', $code)) fail('Enter the six-digit reset code.', 'reset');
    if (strlen($password) < 8) fail('Password must be at least 8 characters.', 'reset');
    if (strlen($password) > 72) fail('Password must be no more than 72 characters.', 'reset');
    if (!hash_equals($password, $passwordConfirm)) fail('Passwords do not match.', 'reset');

    $pdo = db();
    $pdo->beginTransaction();
    try {
        $st = $pdo->prepare('SELECT code_hash, expires_at, attempts FROM password_reset_codes WHERE email = ?');
        $st->execute([$email]);
        $reset = $st->fetch() ?: null;
        if (!$reset || (int)$reset['expires_at'] < time() || (int)$reset['attempts'] >= 5) {
            $pdo->commit();
            fail('The reset code is invalid or expired. Request a new code.', 'forgot');
        }
        if (!password_verify($code, $reset['code_hash'])) {
            $pdo->prepare('UPDATE password_reset_codes SET attempts = attempts + 1 WHERE email = ?')
                ->execute([$email]);
            $pdo->commit();
            fail('The reset code is invalid or expired. Request a new code.', 'reset');
        }

        $st = $pdo->prepare("SELECT id FROM users WHERE email = ? AND status = 'active'");
        $st->execute([$email]);
        $accountId = $st->fetchColumn();
        if (!$accountId) {
            $pdo->prepare('DELETE FROM password_reset_codes WHERE email = ?')->execute([$email]);
            $pdo->commit();
            fail('The reset code is invalid or expired. Request a new code.', 'forgot');
        }
        $pdo->prepare('UPDATE users SET password_hash = ? WHERE id = ? AND status = ?')
            ->execute([password_hash($password, PASSWORD_DEFAULT), (int)$accountId, 'active']);
        $pdo->prepare('DELETE FROM password_reset_codes WHERE email = ?')->execute([$email]);
        $pdo->commit();
    } catch (Throwable $ex) {
        if ($pdo->inTransaction()) $pdo->rollBack();
        throw $ex;
    }

    unset($_SESSION['password_reset_email']);
    $_SESSION['flash_info'] = 'Your password has been reset. Sign in with your new password.';
    redirect('login.php?mode=login');
}
if ($_SERVER['REQUEST_METHOD'] === 'POST' && in_array($authAction, ['login', 'register'], true)) {
    $authMode = $authAction;
    $csrfToken = $_POST['t'] ?? '';
    if (!csrf_check(is_string($csrfToken) ? $csrfToken : '')) fail('Your session expired. Please try again.', $authMode);

    if ($authAction === 'register') {
        $emailInput = $_POST['email'] ?? '';
        $email = is_string($emailInput) ? strtolower(trim($emailInput)) : '';
        $firstNameInput = $_POST['first_name'] ?? '';
        $lastNameInput = $_POST['last_name'] ?? '';
        $firstName = is_string($firstNameInput) ? trim($firstNameInput) : '';
        $lastName = is_string($lastNameInput) ? trim($lastNameInput) : '';
        $password = $_POST['password'] ?? '';
        if (!is_string($password)) fail('Invalid password.', 'register');
        if (strlen($email) > 254 || !filter_var($email, FILTER_VALIDATE_EMAIL)) fail('Enter a valid email address.', 'register');
        if ($firstName === '' || strlen($firstName) > 160) fail('Enter a valid first name.', 'register');
        if ($lastName === '' || strlen($lastName) > 160) fail('Enter a valid last name.', 'register');
        if (strlen($password) < 8) fail('Password must be at least 8 characters.', $authMode);
        if (strlen($password) > 72) fail('Password must be no more than 72 characters.', 'register');
        $passwordConfirm = $_POST['password_confirm'] ?? '';
        if (!is_string($passwordConfirm) || !hash_equals($password, $passwordConfirm)) fail('Passwords do not match.', 'register');

        $st = db()->prepare('SELECT 1 FROM users WHERE email = ?');
        $st->execute([$email]);
        if ($st->fetchColumn()) fail('An account with this email already exists. Please sign in instead.', 'register');

        $profilePath = null;
        if (!empty($_FILES['profile_image']) && $_FILES['profile_image']['error'] !== UPLOAD_ERR_NO_FILE) {
            try {
                $profilePath = store_profile_image($_FILES['profile_image']);
            } catch (RuntimeException $ex) {
                fail($ex->getMessage(), 'register');
            }
        }

        $now = date('Y-m-d H:i:s');
        try {
            $st = db()->prepare('INSERT INTO users (email,password_hash,first_name,last_name,profile_path,created_at,last_login,role,status)
                VALUES (?,?,?,?,?,?,?,?,?)');
            $st->execute([$email, password_hash($password, PASSWORD_DEFAULT), $firstName, $lastName, $profilePath, $now, $now, 'user', 'active']);
        } catch (PDOException $ex) {
            if ($profilePath !== null) @unlink(PROFILE_DIR . '/' . $profilePath);
            if ($ex->getCode() === '23000' || (int)($ex->errorInfo[1] ?? 0) === 19) {
                fail('An account with this email already exists. Please sign in instead.', 'register');
            }
            throw $ex;
        }
        $uid = (int)db()->lastInsertId();
        session_regenerate_id(true);
        $_SESSION['uid'] = $uid;
        redirect('index.php');
    }

    if ($authAction === 'login') {
        $emailInput = $_POST['email'] ?? '';
        $email = is_string($emailInput) ? strtolower(trim($emailInput)) : '';
        $password = $_POST['password'] ?? '';
        if (!is_string($password)) fail('Invalid password.', 'login');
        if (strlen($email) > 254 || !filter_var($email, FILTER_VALIDATE_EMAIL)) fail('Enter a valid email address.', 'login');
        if (strlen($password) > 72) fail('Password must be no more than 72 characters.', 'login');
        $st = db()->prepare('SELECT id, password_hash, status FROM users WHERE email = ?');
        $st->execute([$email]);
        $account = $st->fetch();
        if (!$account || empty($account['password_hash']) || !password_verify($password, $account['password_hash'])) {
            fail('Incorrect email or password.', 'login');
        }
        if (($account['status'] ?? 'active') !== 'active') {
            fail('This account is deactivated. Contact an administrator to restore access.', 'login');
        }
        $uid = (int)$account['id'];
        db()->prepare('UPDATE users SET last_login = ? WHERE id = ?')->execute([date('Y-m-d H:i:s'), $uid]);
        session_regenerate_id(true);
        $_SESSION['uid'] = $uid;
        redirect('index.php');
    }
}

?>
<!doctype html>
<html lang="en" data-theme="light" data-font-size="medium">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= match ($mode) { 'register' => 'Create account', 'forgot' => 'Reset password', 'reset' => 'Enter reset code', default => 'Sign in' } ?> — Smart Class Scheduling</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@600;700;800&family=Source+Sans+3:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/app.css">
</head>
<body class="login-body">
<main class="login">
  <section class="login-art">
    <a class="login-brand" href="login.php" aria-label="Smart Class Scheduling home">
      <span class="login-logo-circle"><img src="logo.png" alt="Smart Class Scheduling"></span>
    </a>
    <div class="login-art-text">
      <h1>Smart Scheduling, Better Learning</h1>
    </div>
  </section>

  <section class="login-panel">
    <div class="login-card">
      <div class="tabs" role="tablist">
        <a role="tab" class="tab <?= $mode==='login'?'on':'' ?>" href="login.php?mode=login" aria-selected="<?= $mode==='login'?'true':'false' ?>">Sign in</a>
        <a role="tab" class="tab <?= $mode==='register'?'on':'' ?>" href="login.php?mode=register" aria-selected="<?= $mode==='register'?'true':'false' ?>">Create account</a>
      </div>

      <?php if ($error): ?><div class="alert alert-danger" role="alert"><?= e($error) ?></div><?php endif; ?>
      <?php if ($info):  ?><div class="alert alert-ok"><?= e($info) ?></div><?php endif; ?>

      <?php if ($mode === 'register'): ?>
        <h2>Create your account</h2>
        <form method="post" class="auth-form" enctype="multipart/form-data">
          <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
          <input type="hidden" name="auth_action" value="register">
          <label for="firstName">First name</label>
          <input id="firstName" name="first_name" type="text" autocomplete="given-name" maxlength="160" required>
          <label for="lastName">Last name</label>
          <input id="lastName" name="last_name" type="text" autocomplete="family-name" maxlength="160" required>
          <label for="profileImage">Profile photo <span class="muted">(optional)</span></label>
          <input id="profileImage" name="profile_image" type="file" accept="image/jpeg,image/png,image/gif,image/webp">
          <label for="email">Email</label>
          <input id="email" name="email" type="email" autocomplete="email" maxlength="254" required>
          <label for="password">Password</label>
          <input id="password" name="password" type="password" autocomplete="new-password" minlength="8" maxlength="72" required>
          <label for="passwordConfirm">Confirm password</label>
          <input id="passwordConfirm" name="password_confirm" type="password" autocomplete="new-password" minlength="8" maxlength="72" required>
          <button class="btn btn-primary auth-submit" type="submit">Create account</button>
        </form>
      <?php elseif ($mode === 'forgot'): ?>
        <h2>Reset your password</h2>
        <p class="muted">Enter the email address linked to your account.</p>
        <form method="post" class="auth-form">
          <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
          <input type="hidden" name="auth_action" value="request_password_reset">
          <label for="email">Email</label>
          <input id="email" name="email" type="email" autocomplete="email" maxlength="254" value="<?= e($_SESSION['password_reset_email'] ?? '') ?>" required>
          <button class="btn btn-primary auth-submit" type="submit">Send reset code</button>
        </form>
        <a class="auth-secondary-link" href="login.php?mode=login">Back to sign in</a>
      <?php elseif ($mode === 'reset'): ?>
        <h2>Enter your reset code</h2>
        <p class="muted">Check your inbox for the six-digit code. It expires in 10 minutes.</p>
        <form method="post" class="auth-form">
          <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
          <input type="hidden" name="auth_action" value="reset_password">
          <label for="resetEmail">Email</label>
          <input id="resetEmail" type="email" value="<?= e($_SESSION['password_reset_email'] ?? '') ?>" readonly>
          <label for="resetCode">Reset code</label>
          <input id="resetCode" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required>
          <label for="password">New password</label>
          <input id="password" name="password" type="password" autocomplete="new-password" minlength="8" maxlength="72" required>
          <label for="passwordConfirm">Confirm new password</label>
          <input id="passwordConfirm" name="password_confirm" type="password" autocomplete="new-password" minlength="8" maxlength="72" required>
          <button class="btn btn-primary auth-submit" type="submit">Reset password</button>
        </form>
        <a class="auth-secondary-link" href="login.php?mode=forgot">Request a new code</a>
      <?php else: ?>
        <h2>Welcome back</h2>
        <form method="post" class="auth-form">
          <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
          <input type="hidden" name="auth_action" value="login">
          <label for="email">Email</label>
          <input id="email" name="email" type="email" autocomplete="email" maxlength="254" required>
          <label for="password">Password</label>
          <input id="password" name="password" type="password" autocomplete="current-password" minlength="1" maxlength="72" required>
          <button class="btn btn-primary auth-submit" type="submit">Sign in</button>
        </form>
        <a class="auth-secondary-link" href="login.php?mode=forgot">Forgot password?</a>
      <?php endif; ?>

    </div>
  </section>
</main>
</body>
</html>
