<?php
declare(strict_types=1);

require __DIR__ . '/lib/bootstrap.php';
require __DIR__ . '/lib/payment.php';
require __DIR__ . '/lib/orders.php';

$params = payment_callback_params($_GET);
$valid = false;
$order = null;
$message = '返回地址参数不完整或签名无效。';
$status = 400;

try {
    if ($params['payId'] !== '' && $params['sign'] !== '') {
        $config = demo_config();
        if (payment_verify_callback($config, $params) && hash_equals((string) $config['mid'], $params['mid'])) {
            $order = orders_find($params['payId']);
            if ($order === null) {
                $message = '没有找到对应的本地订单。';
                $status = 404;
            } else {
                $valid = true;
                $status = 200;
            }
        }
    }
} catch (Throwable $error) {
    error_log('返回页处理失败: ' . $error->getMessage());
    $message = '返回页暂时无法读取订单，请稍后从商户页面查询。';
    $status = 500;
}
http_response_code($status);
?>
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>支付返回页 · 微码支付 PHP 示例</title>
  <style>
    body { margin:0; min-height:100vh; display:grid; place-items:center; padding:20px; background:#f4f6f8; color:#22262b; font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif; }
    .card { width:min(480px,100%); padding:30px 22px; border:1px solid #e3e7ec; border-radius:14px; background:#fff; text-align:center; box-shadow:0 10px 30px rgba(30,42,55,.06); }
    .icon { width:54px; height:54px; margin:0 auto 14px; display:grid; place-items:center; border-radius:50%; font-size:26px; font-weight:700; }
    .ok { background:#e8f6ed; color:#178a4c; }
    .wait { background:#fff4dc; color:#b26a00; }
    .bad { background:#fff0ee; color:#b03a2e; }
    h1 { margin:0 0 10px; font-size:21px; }
    p { margin:6px 0; color:#5f6872; line-height:1.8; }
    .meta { margin:18px 0; padding:12px; border-radius:10px; background:#f8fafb; text-align:left; font-size:13px; line-height:1.9; }
    a { display:inline-block; margin-top:10px; color:#178a4c; }
  </style>
</head>
<body>
<div class="card">
  <?php if ($valid && $order !== null): ?>
    <?php if ($order['status'] === 'paid'): ?>
      <div class="icon ok">✓</div>
      <h1>订单已确认收款</h1>
      <p>本地订单已通过平台通知或查询完成入账。</p>
    <?php elseif ($order['status'] === 'pending'): ?>
      <div class="icon wait">!</div>
      <h1>正在等待平台确认</h1>
      <p>页面跳转不代表已经到账，请等待异步通知或稍后查询订单状态。</p>
    <?php else: ?>
      <div class="icon bad">×</div>
      <h1>订单未完成</h1>
      <p>当前本地订单状态：<?= h((string) $order['status']) ?>。</p>
    <?php endif; ?>
    <div class="meta">
      商户订单号：<code><?= h((string) $order['pay_id']) ?></code><br>
      充值账号：<?= h((string) $order['user_id']) ?><br>
      订单金额：¥<?= h(payment_cents_to_text((int) $order['amount_cents'])) ?><br>
      本地状态：<?= h((string) $order['status']) ?>
    </div>
    <a href="status.php?payId=<?= h(rawurlencode((string) $order['pay_id'])) ?>">查询订单状态</a>
  <?php else: ?>
    <div class="icon bad">×</div>
    <h1>无法确认支付结果</h1>
    <p><?= h($message) ?></p>
    <a href="index.php">返回示例首页</a>
  <?php endif; ?>
</div>
</body>
</html>
