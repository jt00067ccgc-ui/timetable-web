<?php
require_once __DIR__ . '/includes/bootstrap.php';
require_once __DIR__ . '/includes/layout.php';
$user = require_login();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $token = $_POST['t'] ?? '';
    if (!csrf_check(is_string($token) ? $token : '')) {
        $_SESSION['flash_error'] = 'Your session expired. Please try again.';
        redirect('settings.php');
    }

    $theme = $_POST['theme'] ?? '';
    $fontSize = $_POST['font_size'] ?? '';
    $accent = $_POST['accent'] ?? '';
    if (!is_string($theme) || !in_array($theme, ['light', 'dark'], true)
        || !is_string($fontSize) || !in_array($fontSize, ['small', 'medium', 'large'], true)
        || !is_string($accent) || !in_array($accent, ['teal', 'blue', 'violet', 'rose', 'amber', 'green', 'indigo', 'orange', 'slate', 'cyan'], true)) {
        $_SESSION['flash_error'] = 'Choose a valid theme, accent color, and font size.';
        redirect('settings.php');
    }

    db()->prepare('INSERT OR REPLACE INTO user_preferences (user_id, theme, font_size, accent, updated_at) VALUES (?, ?, ?, ?, ?)')
        ->execute([(int)$user['id'], $theme, $fontSize, $accent, date('Y-m-d H:i:s')]);
    $_SESSION['flash_info'] = 'Your display settings have been saved.';
    redirect('settings.php');
}

$preferences = user_preferences((int)$user['id']);
$flash = $_SESSION['flash_info'] ?? '';
$error = $_SESSION['flash_error'] ?? '';
unset($_SESSION['flash_info'], $_SESSION['flash_error']);
render_head('Settings', $user, 'settings');
?>
<main class="page settings-page">
  <div class="page-heading">
    <div>
      <p class="eyebrow">PERSONALIZE YOUR WORKSPACE</p>
      <h1 class="page-title">Settings</h1>
      <p class="page-subtitle">Preview your choices below. Save them to apply across your workspace.</p>
    </div>
  </div>

  <?php if ($flash): ?><div class="alert alert-ok" role="status"><?= e($flash) ?></div><?php endif; ?>
  <?php if ($error): ?><div class="alert alert-danger" role="alert"><?= e($error) ?></div><?php endif; ?>

  <div class="settings-layout">
    <form class="card settings-controls" id="settingsForm" method="post">
      <input type="hidden" name="t" value="<?= e(csrf_token()) ?>">
      <fieldset class="setting-field">
        <legend>Color theme</legend>
        <p class="muted">Choose how the workspace looks.</p>
        <div class="setting-options">
          <label class="setting-option">
            <input type="radio" name="theme" value="light" <?= $preferences['theme'] === 'light' ? 'checked' : '' ?>>
            <span class="setting-option-card"><b>Light</b><small>Bright surfaces and calm contrast</small></span>
          </label>
          <label class="setting-option">
            <input type="radio" name="theme" value="dark" <?= $preferences['theme'] === 'dark' ? 'checked' : '' ?>>
            <span class="setting-option-card"><b>Dark</b><small>Low-light workspace</small></span>
          </label>
        </div>
      </fieldset>

      <fieldset class="setting-field">
        <legend>Font size</legend>
        <p class="muted">Adjust text throughout the workspace.</p>
        <div class="setting-options font-options">
          <?php foreach (['small' => 'Small', 'medium' => 'Medium', 'large' => 'Large'] as $value => $label): ?>
            <label class="setting-option">
              <input type="radio" name="font_size" value="<?= e($value) ?>" <?= $preferences['font_size'] === $value ? 'checked' : '' ?>>
              <span class="setting-option-card"><b class="font-sample font-<?= e($value) ?>">Aa</b><small><?= e($label) ?></small></span>
            </label>
          <?php endforeach; ?>
        </div>
      </fieldset>

      <fieldset class="setting-field">
        <legend>Accent color</legend>
        <p class="muted">Choose the highlight color for navigation and actions.</p>
        <div class="setting-options accent-options">
          <?php foreach (['teal' => 'Teal', 'blue' => 'Blue', 'violet' => 'Violet', 'rose' => 'Rose', 'amber' => 'Amber', 'green' => 'Green', 'indigo' => 'Indigo', 'orange' => 'Orange', 'slate' => 'Slate', 'cyan' => 'Cyan'] as $value => $label): ?>
            <label class="setting-option accent-option">
              <input type="radio" name="accent" value="<?= e($value) ?>" <?= $preferences['accent'] === $value ? 'checked' : '' ?>>
              <span class="setting-option-card accent-option-card"><i class="accent-swatch accent-<?= e($value) ?>"></i><small><?= e($label) ?></small></span>
            </label>
          <?php endforeach; ?>
        </div>
      </fieldset>

      <div class="settings-save">
        <p class="muted" id="settingsDraftNote">Changes appear in Live Overview only until you save them.</p>
        <button class="btn btn-primary" type="submit">Save settings</button>
      </div>
    </form>

    <section class="card settings-preview-card" aria-labelledby="settingsPreviewTitle">
      <div class="section-heading">
        <div>
          <p class="eyebrow">LIVE OVERVIEW</p>
          <h2 id="settingsPreviewTitle">Workspace preview</h2>
        </div>
        <span class="preview-badge" id="previewPreference"><?= e(ucfirst($preferences['theme'])) ?> · <?= e(ucfirst($preferences['font_size'])) ?> · <?= e(ucfirst($preferences['accent'])) ?></span>
      </div>
      <div class="settings-demo" id="settingsDemo" data-theme="<?= e($preferences['theme']) ?>" data-font-size="<?= e($preferences['font_size']) ?>" data-accent="<?= e($preferences['accent']) ?>">
        <aside class="demo-sidebar" aria-hidden="true">
          <span class="demo-logo"></span>
          <i class="selected"></i><i></i><i></i><i></i>
        </aside>
        <div class="demo-main">
          <div class="demo-topline"><b>Generate Schedule</b><span class="demo-avatar">A</span></div>
          <div class="demo-card">
            <span class="demo-kicker">SAMPLE WORKSPACE</span>
            <h3>A clearer view of your schedule</h3>
            <p>Theme, font size, and accent preview. Your preferences are saved to your account when you save settings.</p>
            <div class="demo-actions"><span class="demo-button-primary">Generate schedule</span><span class="demo-button-secondary">View history</span></div>
          </div>
          <div class="demo-lines" aria-hidden="true"><i></i><i></i><i></i></div>
        </div>
      </div>
    </section>
  </div>
</main>
<div class="toasts" id="toasts" aria-live="polite"></div>
<?php render_footer(); ?>
