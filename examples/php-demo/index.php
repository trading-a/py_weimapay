<?php
declare(strict_types=1);

require __DIR__ . '/lib/bootstrap.php';
require __DIR__ . '/lib/payment.php';
require __DIR__ . '/lib/orders.php';

demo_start_session();
$flash = isset($_SESSION['flash_error']) && is_string($_SESSION['flash_error'])
    ? $_SESSION['flash_error']
    : '';
unset($_SESSION['flash_error']);

$configError = '';
$orders = [];
try {
    demo_config();
    $orders = orders_recent(10);
} catch (Throwable $error) {
    $configError = $error->getMessage();
}
?>
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>微码支付 PHP 接入示例</title>
  <style>
    :root { --ink:#22262b; --muted:#6d7680; --line:#e3e7ec; --brand:#178a4c; --bg:#f4f6f8; --danger:#b03a2e; }
    * { box-sizing:border-box; }
    body { margin:0; background:var(--bg); color:var(--ink); font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif; line-height:1.6; }
    .page { width:min(760px,calc(100% - 24px)); margin:0 auto; padding:28px 0 40px; }
    .card { background:#fff; border:1px solid var(--line); border-radius:14px; padding:22px; box-shadow:0 10px 30px rgba(30,42,55,.06); }
    .card + .card { margin-top:16px; }
    h1 { margin:0 0 6px; font-size:22px; }
    h2 { margin:0 0 14px; font-size:17px; }
    p { margin:0 0 14px; color:var(--muted); font-size:14px; }
    label { display:block; margin:12px 0 5px; font-size:14px; }
    input, select { width:100%; min-height:42px; padding:9px 11px; border:1px solid var(--line); border-radius:9px; background:#fff; color:var(--ink); font:inherit; }
    button { min-height:44px; margin-top:16px; padding:9px 18px; border:0; border-radius:9px; background:var(--brand); color:#fff; cursor:pointer; font:inherit; font-weight:600; }
    .alert { margin-bottom:14px; padding:11px 13px; border-radius:9px; background:#fff2f0; color:var(--danger); font-size:14px; }
    .muted { color:var(--muted); font-size:13px; }
    table { width:100%; border-collapse:collapse; font-size:13px; }
    th, td { padding:9px 6px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; }
    th { color:var(--muted); font-weight:600; }
    a { color:var(--brand); }
    code { font-family:Consolas,monospace; font-size:12px; word-break:break-all; }
    @media (max-width:640px) { .page { padding:14px 0 28px; } .card { padding:16px; } table { display:block; overflow-x:auto; white-space:nowrap; } }
  </style>
</head>
<body>
<div class="page">
  <div class="card">
    <h1>微码支付 PHP 接入示例</h1>
    <p>创建本地订单，跳转托管收银台；到账结果通过异步通知确认，返回页只展示状态。</p>
    <?php if ($configError !== ''): ?>
      <div class="alert">配置未完成：<?= h($configError) ?></div>
    <?php endif; ?>
    <?php if ($flash !== ''): ?>
      <div class="alert"><?= h($flash) ?></div>
    <?php endif; ?>
    <form method="post" action="create.php" autocomplete="off">
      <input type="hidden" name="csrf_token" value="<?= h(csrf_token()) ?>">
      <label for="user">充值账号</label>
      <input id="user" name="user" maxlength="64" required placeholder="例如 demo_user" value="demo_user">
      <label for="price">充值金额（元）</label>
      <input id="price" name="price" inputmode="decimal" required placeholder="例如 0.10" value="0.10">
      <label for="type">支付方式</label>
      <select id="type" name="type">
        <option value="1">微信支付</option>
        <option value="2">支付宝</option>
      </select>
      <button type="submit">发起支付</button>
    </form>
    <p class="muted" style="margin-top:14px">示例用表单里的账号作为本地订单归属；正式业务应从登录会话确定用户，不要直接信任表单账号。</p>
  </div>

  <div class="card">
    <h2>最近订单</h2>
    <?php if ($orders === []): ?>
      <p>还没有本地订单。</p>
    <?php else: ?>
      <table>
        <thead><tr><th>商户订单号</th><th>账号</th><th>金额</th><th>本地状态</th><th></th></tr></thead>
        <tbody>
        <?php foreach ($orders as $order): ?>
          <tr>
            <td><code><?= h((string) $order['pay_id']) ?></code></td>
            <td><?= h((string) $order['user_id']) ?></td>
            <td>¥<?= h(payment_cents_to_text((int) $order['amount_cents'])) ?></td>
            <td><?= h((string) $order['status']) ?></td>
            <td><a href="status.php?payId=<?= h(rawurlencode((string) $order['pay_id'])) ?>">查看 / 查询</a></td>
          </tr>
        <?php endforeach; ?>
        </tbody>
      </table>
    <?php endif; ?>
  </div>
</div>
</body>
</html>
