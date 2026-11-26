<?php
require_once __DIR__ . '/../config.php';

define('ROOT_DIR', dirname(__DIR__));
define('JOBS_DIR', ROOT_DIR . '/storage/jobs');
define('PROFILE_DIR', ROOT_DIR . '/storage/profile_images');
define('DB_FILE',  ROOT_DIR . '/storage/db/app.sqlite');

date_default_timezone_set('Asia/Manila');

if (session_status() === PHP_SESSION_NONE) {
    session_set_cookie_params(['httponly' => true, 'samesite' => 'Lax']);
    session_start();
}

// ---------------- DATABASE (SQLite) ----------------
function db(): PDO {
    static $pdo = null;
    if ($pdo) return $pdo;
    if (!is_dir(dirname(DB_FILE))) mkdir(dirname(DB_FILE), 0775, true);
    if (!is_dir(JOBS_DIR)) mkdir(JOBS_DIR, 0775, true);
    $pdo = new PDO('sqlite:' . DB_FILE);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
    $pdo->exec("CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT,
        first_name TEXT NOT NULL DEFAULT '',
        last_name TEXT NOT NULL DEFAULT '',
        profile_path TEXT,
        created_at TEXT,
        last_login TEXT,
        role TEXT NOT NULL DEFAULT 'user',
        status TEXT NOT NULL DEFAULT 'active'
    )");
    $pdo->exec("CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        status TEXT DEFAULT 'running',
        inst_name TEXT,
        sched_names TEXT,
        summary TEXT,
        created_at TEXT
    )");
    $pdo->exec("CREATE TABLE IF NOT EXISTS schedule_free_uses (
        user_id INTEGER PRIMARY KEY,
        used_at TEXT NOT NULL
    )");
    $pdo->exec("CREATE TABLE IF NOT EXISTS simulated_schedule_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        amount INTEGER NOT NULL,
        currency TEXT NOT NULL DEFAULT 'PHP',
        created_at TEXT NOT NULL,
        used_at TEXT,
        job_id TEXT
    )");
    $paymentColumns = array_column($pdo->query('PRAGMA table_info(simulated_schedule_payments)')->fetchAll(), 'name');
    if (!in_array('currency', $paymentColumns, true)) {
        $pdo->exec("ALTER TABLE simulated_schedule_payments ADD COLUMN currency TEXT NOT NULL DEFAULT 'PHP'");
    } else {
        $pdo->exec("UPDATE simulated_schedule_payments SET amount = 150, currency = 'PHP' WHERE currency = 'USD'");
    }
    $pdo->exec('CREATE INDEX IF NOT EXISTS idx_simulated_schedule_payments_available
        ON simulated_schedule_payments (user_id, used_at, id)');
    $pdo->exec("CREATE TABLE IF NOT EXISTS user_preferences (
        user_id INTEGER PRIMARY KEY,
        theme TEXT NOT NULL DEFAULT 'light',
        font_size TEXT NOT NULL DEFAULT 'medium',
        accent TEXT NOT NULL DEFAULT 'teal',
        updated_at TEXT NOT NULL
    )");
    $pdo->exec("CREATE TABLE IF NOT EXISTS password_reset_codes (
        email TEXT PRIMARY KEY,
        code_hash TEXT NOT NULL,
        expires_at INTEGER NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        requested_at INTEGER NOT NULL
    )");
    $pdo->exec("CREATE TABLE IF NOT EXISTS password_reset_rate_limits (
        scope TEXT NOT NULL,
        rate_key TEXT NOT NULL,
        window_started_at INTEGER NOT NULL,
        request_count INTEGER NOT NULL,
        PRIMARY KEY (scope, rate_key)
    )");
    $preferenceColumns = array_column($pdo->query('PRAGMA table_info(user_preferences)')->fetchAll(), 'name');
    if (!in_array('accent', $preferenceColumns, true)) {
        $pdo->exec("ALTER TABLE user_preferences ADD COLUMN accent TEXT NOT NULL DEFAULT 'teal'");
    }

    $userColumns = array_column($pdo->query('PRAGMA table_info(users)')->fetchAll(), 'name');
    $expectedUserColumns = ['id', 'email', 'password_hash', 'first_name', 'last_name', 'profile_path', 'created_at', 'last_login', 'role', 'status'];
    if ($userColumns !== $expectedUserColumns) {
        $users = $pdo->query('SELECT * FROM users')->fetchAll();
        $pdo->beginTransaction();
        try {
            $pdo->exec('DROP TABLE IF EXISTS users_migration');
            $pdo->exec("CREATE TABLE users_migration (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT,
                first_name TEXT NOT NULL DEFAULT '',
                last_name TEXT NOT NULL DEFAULT '',
                profile_path TEXT,
                created_at TEXT,
                last_login TEXT,
                role TEXT NOT NULL DEFAULT 'user',
                status TEXT NOT NULL DEFAULT 'active'
            )");
            $insert = $pdo->prepare('INSERT INTO users_migration
                (id,email,password_hash,first_name,last_name,profile_path,created_at,last_login,role,status)
                VALUES (?,?,?,?,?,?,?,?,?,?)');
            foreach ($users as $oldUser) {
                $email = (string)($oldUser['email'] ?? '');
                $firstName = trim((string)($oldUser['first_name'] ?? ''));
                $lastName = trim((string)($oldUser['last_name'] ?? ''));
                $legacyName = trim((string)($oldUser['name'] ?? ''));
                if ($firstName === '' && $legacyName !== '') {
                    $parts = preg_split('/\s+/', $legacyName, 2);
                    $firstName = $parts[0];
                    $lastName = $lastName !== '' ? $lastName : ($parts[1] ?? '');
                }
                if ($firstName === '') $firstName = strstr($email, '@', true) ?: $email;
                $role = in_array($oldUser['role'] ?? '', ['user', 'admin'], true) ? $oldUser['role'] : 'user';
                $status = in_array($oldUser['status'] ?? '', ['active', 'deactivated', 'deleted'], true) ? $oldUser['status'] : 'active';
                $insert->execute([
                    $oldUser['id'] ?? null,
                    $email,
                    $oldUser['password_hash'] ?? null,
                    $firstName,
                    $lastName,
                    $oldUser['profile_path'] ?? null,
                    $oldUser['created_at'] ?? null,
                    $oldUser['last_login'] ?? null,
                    $role,
                    $status,
                ]);
            }
            $pdo->exec('DROP TABLE users');
            $pdo->exec('ALTER TABLE users_migration RENAME TO users');
            $pdo->commit();
        } catch (Throwable $ex) {
            if ($pdo->inTransaction()) $pdo->rollBack();
            throw $ex;
        }
    }

    $jobColumns = array_column($pdo->query('PRAGMA table_info(jobs)')->fetchAll(), 'name');
    $expectedJobColumns = ['id', 'user_id', 'status', 'inst_name', 'sched_names', 'summary', 'created_at'];
    if ($jobColumns !== $expectedJobColumns) {
        $jobs = $pdo->query('SELECT * FROM jobs')->fetchAll();
        $pdo->beginTransaction();
        try {
            $pdo->exec('DROP TABLE IF EXISTS jobs_migration');
            $pdo->exec("CREATE TABLE jobs_migration (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                status TEXT DEFAULT 'running',
                inst_name TEXT,
                sched_names TEXT,
                summary TEXT,
                created_at TEXT
            )");
            $insert = $pdo->prepare('INSERT INTO jobs_migration
                (id,user_id,status,inst_name,sched_names,summary,created_at)
                VALUES (?,?,?,?,?,?,?)');
            foreach ($jobs as $oldJob) {
                $insert->execute([
                    $oldJob['id'] ?? '',
                    $oldJob['user_id'] ?? 0,
                    $oldJob['status'] ?? 'running',
                    $oldJob['inst_name'] ?? null,
                    $oldJob['sched_names'] ?? null,
                    $oldJob['summary'] ?? null,
                    $oldJob['created_at'] ?? null,
                ]);
            }
            $pdo->exec('DROP TABLE jobs');
            $pdo->exec('ALTER TABLE jobs_migration RENAME TO jobs');
            $pdo->commit();
        } catch (Throwable $ex) {
            if ($pdo->inTransaction()) $pdo->rollBack();
            throw $ex;
        }
    }
    $pdo->exec("INSERT OR IGNORE INTO schedule_free_uses (user_id, used_at)
        SELECT user_id, COALESCE(MIN(created_at), datetime('now'))
        FROM jobs GROUP BY user_id");
    $pdo->exec('DROP TABLE IF EXISTS pending_registrations');
    return $pdo;
}

// ---------------- HELPERS ----------------
function e($s): string { return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8'); }

function base_url(): string {
    $https = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') || (($_SERVER['SERVER_PORT'] ?? '') == 443);
    $dir = rtrim(str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'])), '/');
    return ($https ? 'https' : 'http') . '://' . $_SERVER['HTTP_HOST'] . $dir;
}

function redirect(string $to): void { header('Location: ' . $to); exit; }

function csrf_token(): string {
    if (empty($_SESSION['csrf'])) $_SESSION['csrf'] = bin2hex(random_bytes(24));
    return $_SESSION['csrf'];
}
function csrf_check(?string $t): bool {
    return !empty($_SESSION['csrf']) && is_string($t) && hash_equals($_SESSION['csrf'], $t);
}

function current_user(): ?array {
    if (empty($_SESSION['uid'])) return null;
    static $u = false;
    if ($u === false) {
        $st = db()->prepare('SELECT * FROM users WHERE id = ?');
        $st->execute([$_SESSION['uid']]);
        $u = $st->fetch() ?: null;
        if (!$u || ($u['status'] ?? 'active') !== 'active') {
            if (($u['status'] ?? '') === 'deactivated') {
                $_SESSION['flash_error'] = 'This account has been deactivated. Contact an administrator to restore access.';
            }
            $u = null;
            unset($_SESSION['uid']);
        }
    }
    return $u ?: null;
}
function require_login(): array {
    $u = current_user();
    if (!$u) redirect('login.php');
    return $u;
}

function require_admin(): array {
    $user = require_login();
    if (($user['role'] ?? 'user') !== 'admin') {
        http_response_code(403);
        exit('Administrator access required.');
    }
    return $user;
}

function soft_delete_user_account(array $user): void {
    if (($user['role'] ?? 'user') !== 'user') {
        throw new RuntimeException('Administrator accounts cannot be deleted here.');
    }

    $id = (int)$user['id'];
    $pdo = db();
    $pdo->beginTransaction();
    try {
        $st = $pdo->prepare("UPDATE users
            SET email = ?, password_hash = NULL, first_name = 'Deleted', last_name = 'User',
                profile_path = NULL, status = 'deleted'
            WHERE id = ? AND role = 'user' AND status IN ('active', 'deactivated')");
        $st->execute(['deleted+' . $id . '@deleted.invalid', $id]);
        if ($st->rowCount() !== 1) {
            throw new RuntimeException('This account has already been deleted or is not available.');
        }
        $pdo->prepare('DELETE FROM user_preferences WHERE user_id = ?')->execute([$id]);
        $pdo->commit();
    } catch (Throwable $ex) {
        if ($pdo->inTransaction()) $pdo->rollBack();
        throw $ex;
    }

    $profilePath = (string)($user['profile_path'] ?? '');
    if (preg_match('/^[a-f0-9]{32}\.(jpg|png|gif|webp)$/', $profilePath)) {
        $path = PROFILE_DIR . '/' . $profilePath;
        if (is_file($path) && !@unlink($path)) {
            error_log('Could not remove deleted user profile image: ' . $path);
        }
    }
}

function user_preferences(int $userId): array {
    $st = db()->prepare('SELECT theme, font_size, accent FROM user_preferences WHERE user_id = ?');
    $st->execute([$userId]);
    $preferences = $st->fetch() ?: [];
    return [
        'theme' => in_array($preferences['theme'] ?? '', ['light', 'dark'], true) ? $preferences['theme'] : 'light',
        'font_size' => in_array($preferences['font_size'] ?? '', ['small', 'medium', 'large'], true) ? $preferences['font_size'] : 'medium',
        'accent' => in_array($preferences['accent'] ?? '', ['teal', 'blue', 'violet', 'rose', 'amber', 'green', 'indigo', 'orange', 'slate', 'cyan'], true) ? $preferences['accent'] : 'teal',
    ];
}

function user_display_name(array $user): string {
    $name = trim((string)($user['first_name'] ?? '') . ' ' . (string)($user['last_name'] ?? ''));
    return $name !== '' ? $name : (string)($user['email'] ?? '');
}

function store_profile_image(array $upload): string {
    if (($upload['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
        throw new RuntimeException('The profile image could not be uploaded.');
    }
    $tmp = $upload['tmp_name'] ?? '';
    $size = (int)($upload['size'] ?? 0);
    if (!is_uploaded_file($tmp) || $size < 1 || $size > 2 * 1024 * 1024) {
        throw new RuntimeException('Profile images must be no larger than 2 MB.');
    }

    $image = @getimagesize($tmp);
    if (!$image || $image[0] < 1 || $image[1] < 1 || $image[0] > 5000 || $image[1] > 5000) {
        throw new RuntimeException('Upload a valid image no larger than 5000 by 5000 pixels.');
    }
    $extensions = [
        IMAGETYPE_JPEG => 'jpg',
        IMAGETYPE_PNG => 'png',
        IMAGETYPE_GIF => 'gif',
    ];
    if (defined('IMAGETYPE_WEBP')) $extensions[constant('IMAGETYPE_WEBP')] = 'webp';
    if (!isset($extensions[$image[2]])) {
        throw new RuntimeException('Profile images must be JPEG, PNG, GIF, or WebP.');
    }
    if (!is_dir(PROFILE_DIR) && !mkdir(PROFILE_DIR, 0775, true) && !is_dir(PROFILE_DIR)) {
        throw new RuntimeException('The profile image folder could not be created.');
    }

    $filename = bin2hex(random_bytes(16)) . '.' . $extensions[$image[2]];
    if (!move_uploaded_file($tmp, PROFILE_DIR . '/' . $filename)) {
        throw new RuntimeException('The profile image could not be saved.');
    }
    return $filename;
}

function job_dir(string $id): string { return JOBS_DIR . '/' . $id; }
function valid_job_id(string $id): bool { return (bool)preg_match('/^[a-f0-9]{20}$/', $id); }

function get_job(string $id, int $uid): ?array {
    if (!valid_job_id($id)) return null;
    $st = db()->prepare('SELECT * FROM jobs WHERE id = ? AND user_id = ?');
    $st->execute([$id, $uid]);
    return $st->fetch() ?: null;
}

function json_out($data, int $code = 200): void {
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($data, JSON_UNESCAPED_UNICODE);
    exit;
}

function rrmdir(string $dir): void {
    if (!is_dir($dir)) return;
    foreach (scandir($dir) as $f) {
        if ($f === '.' || $f === '..') continue;
        $p = "$dir/$f";
        is_dir($p) ? rrmdir($p) : @unlink($p);
    }
    @rmdir($dir);
}
