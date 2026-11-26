<?php
/**
 * AJAX actions for schedule inspection, generation, results, and downloads.
 */
require_once __DIR__ . '/includes/bootstrap.php';

const SCHEDULE_GENERATION_PRICE = 150;

$user = current_user();
if (!$user) json_out(['ok' => false, 'error' => 'Authentication required.'], 401);

$action = $_GET['action'] ?? $_POST['action'] ?? '';
$uid = (int)$user['id'];

// All data-changing actions require a CSRF token, except download/template/status/result.
$readOnly = ['status', 'result', 'download', 'template'];
if (!in_array($action, $readOnly, true)) {
    $tok = $_SERVER['HTTP_X_CSRF_TOKEN'] ?? ($_POST['t'] ?? '');
    if (!csrf_check($tok)) json_out(['ok' => false, 'error' => 'Invalid session token. Refresh the page.'], 403);
}

function must_job(int $uid): array {
    $id = $_GET['job'] ?? $_POST['job'] ?? '';
    $job = get_job($id, $uid);
    if (!$job) json_out(['ok' => false, 'error' => 'Job not found.'], 404);
    return $job;
}

function is_xlsx(string $path): bool {
    $h = @file_get_contents($path, false, null, 0, 4);
    return $h === "PK\x03\x04";
}

function start_worker(string $jobPath): void {
    $script = ROOT_DIR . '/engine/worker.py';
    $args = ' --job ' . escapeshellarg($jobPath);
    if (GA_POPULATION > 0)  $args .= ' --population '  . (int)GA_POPULATION;
    if (GA_GENERATIONS > 0) $args .= ' --generations ' . (int)GA_GENERATIONS;
    $py  = (strpos(PYTHON_BIN, ' ') !== false && PYTHON_BIN[0] !== '"') ? '"' . PYTHON_BIN . '"' : PYTHON_BIN;
    $log = $jobPath . '/worker.log';

    if (stripos(PHP_OS, 'WIN') === 0) {
        $cmd = 'start /B "" ' . $py . ' ' . escapeshellarg($script) . $args . ' > ' . escapeshellarg($log) . ' 2>&1';
        pclose(popen($cmd, 'r'));
    } else {
        $cmd = 'nohup ' . $py . ' ' . escapeshellarg($script) . $args . ' > ' . escapeshellarg($log) . ' 2>&1 &';
        exec($cmd);
    }
}

function read_json_file(string $path): ?array {
    if (!is_file($path)) return null;
    $d = json_decode((string)file_get_contents($path), true);
    return is_array($d) ? $d : null;
}

try {
switch ($action) {

// ------------------------------------------------------ INSPECT SCHEDULE ROOM TYPES
case 'inspect_room_types': {
    $sched = $_FILES['schedules'] ?? null;
    $schedFiles = [];
    if ($sched && is_array($sched['name'])) {
        foreach ($sched['name'] as $i => $name) {
            if (($sched['error'][$i] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
                json_out(['ok' => false, 'error' => 'A schedule file could not be uploaded.'], 422);
            }
            $schedFiles[] = ['name' => $name, 'tmp' => $sched['tmp_name'][$i], 'size' => $sched['size'][$i]];
        }
    }
    if (!$schedFiles) json_out(['ok' => false, 'error' => 'Upload at least one schedule Excel file.'], 422);

    $max = MAX_UPLOAD_MB * 1024 * 1024;
    foreach ($schedFiles as $file) {
        if (!preg_match('/\.xlsx$/i', $file['name'])) {
            json_out(['ok' => false, 'error' => "'{$file['name']}' is not an .xlsx file."], 422);
        }
        if ($file['size'] > $max) {
            json_out(['ok' => false, 'error' => "'{$file['name']}' is too large (maximum " . MAX_UPLOAD_MB . " MB)."], 422);
        }
        if (!is_xlsx($file['tmp'])) {
            json_out(['ok' => false, 'error' => "'{$file['name']}' is not a valid Excel file."], 422);
        }
    }

    $script = ROOT_DIR . '/engine/inspect_room_types.py';
    $py = (strpos(PYTHON_BIN, ' ') !== false && PYTHON_BIN[0] !== '"') ? '"' . PYTHON_BIN . '"' : PYTHON_BIN;
    $args = ' ' . escapeshellarg($script);
    foreach ($schedFiles as $file) $args .= ' ' . escapeshellarg($file['tmp']);
    $output = [];
    $exitCode = 0;
    exec($py . $args, $output, $exitCode);
    $inspection = json_decode(implode("\n", $output), true);
    if ($exitCode !== 0) {
        $message = is_array($inspection) && !empty($inspection['error'])
            ? $inspection['error']
            : 'Could not read room types from the schedule Excel files.';
        json_out(['ok' => false, 'error' => $message], 422);
    }
    $roomTypes = $inspection;
    if (!is_array($roomTypes) || !$roomTypes) {
        json_out(['ok' => false, 'error' => 'No room types were found in the schedule files.'], 422);
    }
    json_out(['ok' => true, 'room_types' => array_values($roomTypes)]);
}

// ------------------------------------------------------------------ UPLOAD + RUN
case 'run': {
    if (empty($_FILES['instructors']) || $_FILES['instructors']['error'] !== UPLOAD_ERR_OK) {
        json_out(['ok' => false, 'error' => 'Upload an instructor preference Excel file.'], 422);
    }
    $sched = $_FILES['schedules'] ?? null;
    $schedFiles = [];
    if ($sched && is_array($sched['name'])) {
        foreach ($sched['name'] as $i => $n) {
            if ($sched['error'][$i] === UPLOAD_ERR_OK) $schedFiles[] = ['name' => $n, 'tmp' => $sched['tmp_name'][$i], 'size' => $sched['size'][$i]];
        }
    }
    if (!$schedFiles) json_out(['ok' => false, 'error' => 'Upload at least one schedule Excel file.'], 422);

    $roomCounts = json_decode((string)($_POST['room_counts'] ?? ''), true);
    if (!is_array($roomCounts) || !$roomCounts) {
        json_out(['ok' => false, 'error' => 'Enter a quantity for each room type before generating.'], 422);
    }
    $validatedRoomCounts = [];
    foreach ($roomCounts as $roomType => $quantity) {
        $roomType = (string)$roomType;
        if (trim($roomType) === '' || !is_int($quantity) || $quantity < 0 || $quantity > 500) {
            json_out(['ok' => false, 'error' => 'Room quantities must be whole numbers from 0 to 500.'], 422);
        }
        $validatedRoomCounts[$roomType] = $quantity;
    }
    $roomCounts = $validatedRoomCounts;

    $max = MAX_UPLOAD_MB * 1024 * 1024;
    $all = array_merge([['name' => $_FILES['instructors']['name'], 'tmp' => $_FILES['instructors']['tmp_name'], 'size' => $_FILES['instructors']['size']]], $schedFiles);
    foreach ($all as $f) {
        if (!preg_match('/\.xlsx$/i', $f['name'])) json_out(['ok' => false, 'error' => "'{$f['name']}' is not an .xlsx file. Save it as an Excel Workbook (.xlsx)."], 422);
        if ($f['size'] > $max) json_out(['ok' => false, 'error' => "'{$f['name']}' is too large (maximum " . MAX_UPLOAD_MB . " MB)."], 422);
        if (!is_xlsx($f['tmp'])) json_out(['ok' => false, 'error' => "'{$f['name']}' is not a valid Excel file."], 422);
    }

    $id = bin2hex(random_bytes(10));
    $dir = job_dir($id);
    mkdir($dir, 0775, true);
    move_uploaded_file($_FILES['instructors']['tmp_name'], "$dir/instructors.xlsx");
    $names = [];
    foreach ($schedFiles as $i => $f) {
        $fn = 'schedule_' . ($i + 1) . '.xlsx';
        move_uploaded_file($f['tmp'], "$dir/$fn");
        $names[$fn] = $f['name'];
    }
    file_put_contents("$dir/meta.json", json_encode([
        'schedule_names' => $names,
        'instructor_name' => $_FILES['instructors']['name'],
        'room_counts' => (object)$roomCounts,
    ], JSON_UNESCAPED_UNICODE));
    file_put_contents("$dir/progress.json", json_encode(['status' => 'running', 'phase' => 'loading', 'generation' => 0, 'generations' => 0, 'message' => 'Starting...', 'elapsed' => 0]));

    $pdo = db();
    $createdAt = date('Y-m-d H:i:s');
    $pdo->beginTransaction();
    try {
        $claimFreeUse = $pdo->prepare('INSERT OR IGNORE INTO schedule_free_uses (user_id, used_at) VALUES (?, ?)');
        $claimFreeUse->execute([$uid, $createdAt]);
        $paymentId = null;
        if ($claimFreeUse->rowCount() === 0) {
            $st = $pdo->prepare('SELECT id FROM simulated_schedule_payments WHERE user_id = ? AND used_at IS NULL ORDER BY id LIMIT 1');
            $st->execute([$uid]);
            $paymentId = $st->fetchColumn();
            if ($paymentId === false) {
                $pdo->rollBack();
                rrmdir($dir);
                json_out([
                    'ok' => false,
                    'payment_required' => true,
                    'amount' => SCHEDULE_GENERATION_PRICE,
                    'currency' => 'PHP',
                    'error' => 'Your free schedule generation has been used. Continue without a real payment to proceed.',
                ], 402);
            }
        }

        $pdo->prepare('INSERT INTO jobs (id,user_id,status,inst_name,sched_names,created_at) VALUES (?,?,?,?,?,?)')
            ->execute([$id, $uid, 'running', $_FILES['instructors']['name'], json_encode(array_values($names), JSON_UNESCAPED_UNICODE), $createdAt]);
        if ($paymentId !== null) {
            $st = $pdo->prepare('UPDATE simulated_schedule_payments SET used_at = ?, job_id = ? WHERE id = ? AND user_id = ? AND used_at IS NULL');
            $st->execute([$createdAt, $id, $paymentId, $uid]);
            if ($st->rowCount() !== 1) {
                throw new RuntimeException('The simulated payment could not be applied. Please try again.');
            }
        }
        $pdo->commit();
    } catch (Throwable $e) {
        if ($pdo->inTransaction()) $pdo->rollBack();
        rrmdir($dir);
        throw $e;
    }

    start_worker($dir);
    json_out(['ok' => true, 'job' => $id]);
}

// ------------------------------------------------------ SIMULATED PAYMENT
case 'mock_payment': {
    db()->prepare('INSERT INTO simulated_schedule_payments (user_id, amount, currency, created_at) VALUES (?, ?, ?, ?)')
        ->execute([$uid, SCHEDULE_GENERATION_PRICE, 'PHP', date('Y-m-d H:i:s')]);
    json_out(['ok' => true, 'amount' => SCHEDULE_GENERATION_PRICE, 'currency' => 'PHP', 'simulated' => true]);
}

// ------------------------------------------------------------------ STATUS (polled)
case 'status': {
    $job = must_job($uid);
    $dir = job_dir($job['id']);
    $p = read_json_file("$dir/progress.json") ?? ['status' => 'running', 'message' => 'Waiting...'];

    // kung patay na ang worker pero "running" pa rin (>3 min walang update)
    if (($p['status'] ?? '') === 'running' && is_file("$dir/progress.json") && time() - filemtime("$dir/progress.json") > 180) {
        $log = is_file("$dir/worker.log") ? trim(substr((string)file_get_contents("$dir/worker.log"), -400)) : '';
        $p = ['status' => 'error', 'message' => 'The Python worker stopped. ' . ($log ?: 'Make sure Python and pandas/openpyxl/numpy are installed.')];
    }
    // hindi pa nagsimula ang Python at walang progress na na-update? ipakita ang log kung may error
    if (($p['status'] ?? '') === 'running' && ($p['elapsed'] ?? 0) == 0 && is_file("$dir/worker.log") && filesize("$dir/worker.log") > 0 && time() - filemtime("$dir/progress.json") > 8) {
        $p = ['status' => 'error', 'message' => 'Python did not start: ' . trim(substr((string)file_get_contents("$dir/worker.log"), -400))];
    }

    if (($p['status'] ?? '') === 'done' && $job['status'] !== 'done') {
        $res = read_json_file("$dir/result.json");
        db()->prepare('UPDATE jobs SET status=?, summary=? WHERE id=?')->execute(['done', json_encode($res['summary'] ?? []), $job['id']]);
    } elseif (($p['status'] ?? '') === 'error' && $job['status'] !== 'error') {
        db()->prepare('UPDATE jobs SET status=? WHERE id=?')->execute(['error', $job['id']]);
    }
    json_out(['ok' => true] + $p);
}

// ------------------------------------------------------------------ RESULT
case 'result': {
    $job = must_job($uid);
    $res = read_json_file(job_dir($job['id']) . '/result.json');
    if (!$res) json_out(['ok' => false, 'error' => 'No results are available yet.'], 404);
    json_out(['ok' => true] + $res);
}

// ------------------------------------------------------------------ STOP
case 'stop': {
    $job = must_job($uid);
    file_put_contents(job_dir($job['id']) . '/STOP', '1');
    json_out(['ok' => true]);
}

// ------------------------------------------------------------------ DOWNLOAD
case 'download': {
    $job = must_job($uid);
    $dir = job_dir($job['id']);
    $what = $_GET['file'] ?? 'zip';
    if ($what === 'conflict') {
        $f = glob("$dir/exports/conflict_reports/*.xlsx");
        if (!$f) { http_response_code(404); exit('No conflict report is available.'); }
        $path = $f[0]; $name = 'conflict_report.xlsx';
        $type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
    } else {
        $path = "$dir/schedules.zip"; $name = 'timetable_schedules.zip'; $type = 'application/zip';
    }
    if (!is_file($path)) { http_response_code(404); exit('The file is not available yet.'); }
    header('Content-Type: ' . $type);
    header('Content-Disposition: attachment; filename="' . $name . '"');
    header('Content-Length: ' . filesize($path));
    readfile($path);
    exit;
}

// ------------------------------------------------------------------ TEMPLATE FILES
case 'template': {
    $type = $_GET['type'] ?? '';
    $map = ['instructors' => 'sample_instructors.xlsx', 'schedule' => 'sample_schedule_BA.xlsx'];
    if (!isset($map[$type])) { http_response_code(404); exit; }
    $path = ROOT_DIR . '/samples/' . $map[$type];
    header('Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    header('Content-Disposition: attachment; filename="' . ($type === 'instructors' ? 'template_instructor_preference.xlsx' : 'BA.xlsx') . '"');
    readfile($path);
    exit;
}

case 'delete_job': {
    $job = must_job($uid);
    rrmdir(job_dir($job['id']));
    db()->prepare('DELETE FROM jobs WHERE id=?')->execute([$job['id']]);
    json_out(['ok' => true]);
}

default:
    json_out(['ok' => false, 'error' => 'Unknown action.'], 400);
}
} catch (Throwable $e) {
    json_out(['ok' => false, 'error' => $e->getMessage()], 500);
}
