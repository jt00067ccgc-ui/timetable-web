<?php

function password_reset_delivery_ready(): bool {
    $username = getenv('SCS_SMTP_USERNAME');
    $password = getenv('SCS_SMTP_PASSWORD');
    return is_string($username)
        && filter_var(trim($username), FILTER_VALIDATE_EMAIL) !== false
        && is_string($password)
        && trim($password) !== ''
        && is_file(ROOT_DIR . '/vendor/autoload.php');
}

function password_reset_rate_limited(string $email): bool {
    $now = time();
    $ip = (string)($_SERVER['REMOTE_ADDR'] ?? 'unknown');
    $limits = [
        ['email', hash('sha256', strtolower($email)), 4],
        ['ip', hash('sha256', $ip), 10],
    ];
    $pdo = db();
    $pdo->beginTransaction();
    try {
        $pdo->prepare('DELETE FROM password_reset_rate_limits WHERE window_started_at < ?')
            ->execute([$now - 86400]);
        $select = $pdo->prepare('SELECT window_started_at, request_count FROM password_reset_rate_limits WHERE scope = ? AND rate_key = ?');
        $currentRows = [];
        foreach ($limits as [$scope, $key, $maximum]) {
            $select->execute([$scope, $key]);
            $row = $select->fetch() ?: null;
            $withinWindow = $row && (int)$row['window_started_at'] > $now - 900;
            $currentRows[] = [$scope, $key, $maximum, $row, $withinWindow];
            if ($withinWindow && (int)$row['request_count'] >= $maximum) {
                $pdo->commit();
                return true;
            }
        }

        $upsert = $pdo->prepare('INSERT OR REPLACE INTO password_reset_rate_limits
            (scope, rate_key, window_started_at, request_count) VALUES (?, ?, ?, ?)');
        foreach ($currentRows as [$scope, $key, $maximum, $row, $withinWindow]) {
            $start = $withinWindow ? (int)$row['window_started_at'] : $now;
            $count = $withinWindow ? (int)$row['request_count'] + 1 : 1;
            $upsert->execute([$scope, $key, $start, $count]);
        }
        $pdo->commit();
        return false;
    } catch (Throwable $ex) {
        if ($pdo->inTransaction()) $pdo->rollBack();
        throw $ex;
    }
}

function send_password_reset_code(array $user, string $code): void {
    if (!password_reset_delivery_ready()) {
        throw new RuntimeException('Password reset email delivery is not configured.');
    }

    require_once ROOT_DIR . '/vendor/autoload.php';
    $username = trim((string)getenv('SCS_SMTP_USERNAME'));
    $password = preg_replace('/\s+/', '', (string)getenv('SCS_SMTP_PASSWORD'));
    $mail = new PHPMailer\PHPMailer\PHPMailer(true);
    $mail->isSMTP();
    $mail->Host = 'smtp.gmail.com';
    $mail->SMTPAuth = true;
    $mail->Username = $username;
    $mail->Password = $password;
    $mail->SMTPSecure = PHPMailer\PHPMailer\PHPMailer::ENCRYPTION_STARTTLS;
    $mail->Port = 587;
    $mail->Timeout = 12;
    $mail->CharSet = PHPMailer\PHPMailer\PHPMailer::CHARSET_UTF8;
    $mail->setFrom($username, 'Smart Class Scheduling');
    $mail->addAddress((string)$user['email']);
    $mail->Subject = 'Your password reset code';
    $mail->Body = "Hello " . user_display_name($user) . ",\n\n"
        . "Your Smart Class Scheduling password reset code is: {$code}\n\n"
        . "This code expires in 10 minutes. If you did not request a password reset, you can ignore this email.";
    $mail->send();
}
