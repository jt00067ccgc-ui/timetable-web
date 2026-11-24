<?php
if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit;
}

require_once __DIR__ . '/includes/bootstrap.php';

function prompt(string $label, string $default = ''): string {
    fwrite(STDOUT, $label . ($default !== '' ? ' [' . $default . ']' : '') . ': ');
    $value = trim((string)fgets(STDIN));
    return $value !== '' ? $value : $default;
}

function prompt_password(string $label): string {
    fwrite(STDOUT, $label . ': ');
    $interactive = !function_exists('stream_isatty') || stream_isatty(STDIN);
    if ($interactive && PHP_OS_FAMILY === 'Windows' && function_exists('shell_exec')) {
        $command = 'powershell -NoProfile -Command "$secret=Read-Host -AsSecureString; $pointer=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret); try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }"';
        $password = shell_exec($command);
        fwrite(STDOUT, PHP_EOL);
        if (is_string($password)) return rtrim($password, "\r\n");
    }

    $password = fgets(STDIN);
    return rtrim(is_string($password) ? $password : '', "\r\n");
}

$email = strtolower(prompt('Admin email'));
if (strlen($email) > 254 || !filter_var($email, FILTER_VALIDATE_EMAIL)) {
    fwrite(STDERR, "Enter a valid email address.\n");
    exit(1);
}

$pdo = db();
$st = $pdo->prepare('SELECT id, role, status FROM users WHERE email = ?');
$st->execute([$email]);
$existing = $st->fetch() ?: null;
if ($existing && $existing['status'] === 'deleted') {
    fwrite(STDERR, "That email belongs to a deleted account. Use a different admin email.\n");
    exit(1);
}
if ($existing) {
    $confirmation = prompt('This will promote the existing account and replace its password. Type PROMOTE to continue');
    if ($confirmation !== 'PROMOTE') {
        fwrite(STDERR, "Admin setup cancelled.\n");
        exit(1);
    }
}

$firstName = prompt('First name');
$lastName = prompt('Last name');
if ($firstName === '' || strlen($firstName) > 160 || $lastName === '' || strlen($lastName) > 160) {
    fwrite(STDERR, "Enter a valid first and last name.\n");
    exit(1);
}

$password = prompt_password('Admin password (12-72 characters)');
$confirmation = prompt_password('Confirm admin password');
if (strlen($password) < 12 || strlen($password) > 72) {
    fwrite(STDERR, "The password must be between 12 and 72 characters.\n");
    exit(1);
}
if (!hash_equals($password, $confirmation)) {
    fwrite(STDERR, "Passwords do not match.\n");
    exit(1);
}

$passwordHash = password_hash($password, PASSWORD_DEFAULT);
$now = date('Y-m-d H:i:s');
$pdo->beginTransaction();
try {
    if ($existing) {
        $st = $pdo->prepare("UPDATE users SET password_hash = ?, first_name = ?, last_name = ?, role = 'admin', status = 'active' WHERE id = ?");
        $st->execute([$passwordHash, $firstName, $lastName, $existing['id']]);
    } else {
        $st = $pdo->prepare("INSERT INTO users (email, password_hash, first_name, last_name, created_at, last_login, role, status)
            VALUES (?, ?, ?, ?, ?, NULL, 'admin', 'active')");
        $st->execute([$email, $passwordHash, $firstName, $lastName, $now]);
    }
    $pdo->commit();
} catch (Throwable $ex) {
    if ($pdo->inTransaction()) $pdo->rollBack();
    throw $ex;
}

fwrite(STDOUT, "Admin account is ready for {$email}. Sign in at login.php.\n");
