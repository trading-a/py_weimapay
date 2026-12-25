<?php
declare(strict_types=1);

require __DIR__ . '/lib/bootstrap.php';
require __DIR__ . '/lib/payment.php';
require __DIR__ . '/lib/orders.php';

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'GET') {
    demo_plain('仅支持 GET', 405);
    exit;
}

$params = payment_callback_params($_GET);
foreach (['mid', 'payId', 'type', 'price', 'reallyPrice', 'sign'] as $required) {
    if ($params[$required] === '') {
        demo_plain('缺少通知参数', 400);
        exit;
    }
}

try {
    $config = demo_config();
    if (!payment_verify_callback($config, $params)) {
        demo_plain('签名校验失败', 400);
        exit;
    }
    if (!hash_equals((string) $config['mid'], $params['mid'])) {
        demo_plain('商户号不匹配', 400);
        exit;
    }

    $order = orders_find($params['payId']);
    if ($order === null) {
        demo_plain('订单不存在', 404);
        exit;
    }
    if ((string) $order['param'] !== $params['param']) {
        demo_plain('订单参数不匹配', 400);
        exit;
    }
    if ((string) $order['channel_type'] !== $params['type']) {
        demo_plain('支付方式不匹配', 400);
        exit;
    }

    $priceCents = payment_money_to_cents($params['price']);
    $reallyPriceCents = payment_money_to_cents($params['reallyPrice']);
    if ($priceCents !== (int) $order['amount_cents']) {
        demo_plain('订单金额不匹配', 400);
        exit;
    }
    if ($reallyPriceCents < $priceCents) {
        demo_plain('实付金额小于订单金额', 400);
        exit;
    }

    orders_settle($params['payId'], $reallyPriceCents);
    demo_plain('success', 200);
} catch (InvalidArgumentException | DomainException $error) {
    error_log('通知参数或订单异常: ' . $error->getMessage());
    demo_plain('error', 400);
} catch (Throwable $error) {
    error_log('通知入账失败: ' . $error->getMessage());
    demo_plain('error', 500);
}
