<?php
require_once __DIR__ . '/includes/bootstrap.php';

$user = require_login();
$filename = (string)($user['profile_path'] ?? '');
if (!preg_match('/^[a-f0-9]{32}\.(jpg|png|gif|webp)$/', $filename)) {
    http_response_code(404);
    exit;
}

$path = PROFILE_DIR . '/' . $filename;
if (!is_file($path)) {
    http_response_code(404);
    exit;
}

$image = @getimagesize($path);
if (!$image || !in_array($image['mime'], ['image/jpeg', 'image/png', 'image/gif', 'image/webp'], true)) {
    http_response_code(404);
    exit;
}

header('Content-Type: ' . $image['mime']);
header('Content-Length: ' . filesize($path));
header('Cache-Control: private, max-age=3600');
header('X-Content-Type-Options: nosniff');
readfile($path);
