<?php
declare(strict_types=1);

require __DIR__ . '/lib/bootstrap.php';
require __DIR__ . '/lib/payment.php';
require __DIR__ . '/lib/orders.php';

$payId = isset($_GET['payId']) && is_string($_GET['payId']) ? trim($_GET['payId']) : '';
$order = null;
$lookupError = '';
if ($payId !== '') {
    try {
        $order = orders_find($payId);
    } catch (Throwable $error) {
        $lookupError = $error->getMessage();
        error_log('读取本地订单失败: ' . $error->getMessage());
    }
}
if ($lookupError !== '') {
    http_response_code(500);
} elseif ($order === null) {
    http_response_code(404);
}

$platform = null;
$queryError = '';
$settleMessage = '';
if ($order !== null && trim((string) $order['order_id']) !== '') {
    try {
        $config = demo_config();
        $platform = payment_query_order($config, (string) $order['order_id']);
        $state = (int) ($platform['state'] ?? 0);
        if ($state === 1 || $state === 2) {
            if ((string) ($platform['payId'] ?? '') !== (string) $order['pay_id']) {
                throw new RuntimeException('平台返回的商户订单号与本地订单不一致');
            }
            if ((int) ($platform['payType'] ?? 0) !== (int) $order['channel_type']) {
                throw new RuntimeException('平台返回的支付方式与本地订单不一致');
            }
            if ((string) ($platform['param'] ?? '') !== (string) $order['param']) {
                throw new RuntimeException('平台返回的透传参数与本地订单不一致');
            }
            $priceCents = payment_money_to_cents((string) ($platform['price'] ?? ''));
            $reallyPriceCents = payment_money_to_cents((string) ($platform['reallyPrice'] ?? ''));
            if ($priceCents !== (int) $order['amount_cents']) {
                throw new RuntimeException('平台返回的订单金额与本地订单不一致');
            }
            $result = orders_settle((string) $order['pay_id'], $reallyPriceCents);
            $settleMessage = $result === 'paid' ? '已根据平台查询结果完成入账' : '订单此前已入账，本次未重复增加余额';
            $order = orders_find((string) $order['pay_id']);
        }
    } catch (Throwable $error) {
        $queryError = $error->getMessage();
        error_log('查询支付订单失败: ' . $error->getMessage());
    }
}
?>
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>订单状态 · 微码支付 PHP 示例</title>
  <style>
    body { margin:0; background:#f4f6f8; color:#22262b; font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif; }
    .page { width:min(620px,calc(100% - 24px)); margin:0 auto; padding:28px 0 40px; }
    .card { padding:22px; border:1px solid #e3e7ec; border-radius:14px; background:#fff; box-shadow:0 10px 30px rgba(30,42,55,.06); }
    h1 { margin:0 0 12px; font-size:21px; }
    p { color:#5f6872; line-height:1.8; }
    .alert { margin:12px 0; padding:11px 13px; border-radius:9px; background:#fff2f0; color:#b03a2e; font-size:14px; }
    .notice { margin:12px 0; padding:11px 13px; border-radius:9px; background:#eef8f1; color:#176d3d; font-size:14px; }
    dl { display:grid; grid-template-columns:auto 1fr; gap:7px 14px; margin:16px 0 0; font-size:14px; }
    dt { color:#6d7680; }
    dd { margin:0; word-break:break-all; }
    a { color:#178a4c; }
  </style>
</head>
<body>
<div class="page">
  <div class="card">
    <h1>订单状态</h1>
    <?php if ($order === null): ?>
      <p><?= $lookupError !== '' ? '读取本地订单失败：' . h($lookupError) : '没有找到对应的本地订单。' ?></p>
      <a href="index.php">返回示例首页</a>
    <?php else: ?>
      <?php if ($queryError !== ''): ?><div class="alert">查询平台失败：<?= h($queryError) ?></div><?php endif; ?>
      <?php if ($settleMessage !== ''): ?><div class="notice"><?= h($settleMessage) ?></div><?php endif; ?>
      <dl>
        <dt>商户订单号</dt><dd><code><?= h((string) $order['pay_id']) ?></code></dd>
        <dt>平台订单号</dt><dd><code><?= h((string) ($order['order_id'] ?? '')) ?></code></dd>
        <dt>充值账号</dt><dd><?= h((string) $order['user_id']) ?></dd>
        <dt>订单金额</dt><dd>¥<?= h(payment_cents_to_text((int) $order['amount_cents'])) ?></dd>
        <dt>本地状态</dt><dd><?= h((string) $order['status']) ?></dd>
        <dt>实付金额</dt><dd><?= $order['really_price_cents'] === null ? '—' : '¥' . h(payment_cents_to_text((int) $order['really_price_cents'])) ?></dd>
        <?php if (is_array($platform)): ?>
          <dt>平台 state</dt><dd><?= h((string) ($platform['state'] ?? '')) ?></dd>
          <dt>平台实付</dt><dd>¥<?= h((string) ($platform['reallyPrice'] ?? '')) ?></dd>
        <?php endif; ?>
      </dl>
      <p style="margin-top:16px">查询结果只作为对账和通知补偿，最终入账以本地订单状态为准。</p>
      <a href="status.php?payId=<?= h(rawurlencode((string) $order['pay_id'])) ?>">刷新状态</a>
      &nbsp;·&nbsp;
      <a href="index.php">返回示例首页</a>
    <?php endif; ?>
  </div>
</div>
</body>
</html>
