<?php
declare(strict_types=1);

require __DIR__ . '/lib/bootstrap.php';
require __DIR__ . '/lib/payment.php';
require __DIR__ . '/lib/orders.php';

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    demo_plain('仅支持 POST', 405);
    exit;
}
verify_csrf();

$user = trim((string) ($_POST['user'] ?? ''));
$priceInput = trim((string) ($_POST['price'] ?? ''));
$type = (string) ($_POST['type'] ?? '1');
$localOrderCreated = false;
$platformCreated = false;

try {
    if ($user === '' || strlen($user) > 64) {
        throw new InvalidArgumentException('充值账号不能为空且不能超过 64 个字符');
    }
    if (!in_array($type, ['1', '2'], true)) {
        throw new InvalidArgumentException('支付方式不正确');
    }
    $amountCents = payment_money_to_cents($priceInput);
    $price = payment_cents_to_text($amountCents);
    $config = demo_config();

    $payId = 'DEMO-' . gmdate('YmdHis') . '-' . bin2hex(random_bytes(4));
    $param = $user;
    orders_create($payId, $user, $param, $type, $amountCents);
    $localOrderCreated = true;

    $data = payment_create_order($config, $payId, $param, $type, $price);
    $platformCreated = true;
    $orderId = (string) ($data['orderId'] ?? '');
    $payUrl = (string) ($data['payUrl'] ?? '');
    if ($orderId === '' || $payUrl === '') {
        throw new RuntimeException('支付网关未返回完整的订单信息');
    }
    orders_set_platform_id($payId, $orderId);
    demo_redirect($payUrl);
} catch (Throwable $error) {
    if ($localOrderCreated && !$platformCreated) {
        try {
            orders_mark_failed($payId);
        } catch (Throwable $ignored) {
            error_log('标记本地订单失败: ' . $ignored->getMessage());
        }
    }
    error_log('创建支付失败: ' . $error->getMessage());
    demo_start_session();
    $_SESSION['flash_error'] = '创建支付失败：' . $error->getMessage();
    demo_redirect('index.php');
}
