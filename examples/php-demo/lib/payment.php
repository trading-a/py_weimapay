<?php
declare(strict_types=1);

function payment_sign_create(array $config, string $payId, string $param, string $type, string $price): string
{
    return md5(
        (string) $config['mid'] . $payId . $param . $type . $price . (string) $config['key']
    );
}

function payment_callback_params(array $source): array
{
    $params = [];
    foreach (['mid', 'payId', 'param', 'type', 'price', 'reallyPrice', 'sign'] as $key) {
        $value = $source[$key] ?? '';
        $params[$key] = is_string($value) ? $value : '';
    }
    return $params;
}

function payment_sign_callback(array $config, array $params): string
{
    return md5(
        (string) ($params['mid'] ?? '')
        . (string) ($params['payId'] ?? '')
        . (string) ($params['param'] ?? '')
        . (string) ($params['type'] ?? '')
        . (string) ($params['price'] ?? '')
        . (string) ($params['reallyPrice'] ?? '')
        . (string) $config['key']
    );
}

function payment_verify_callback(array $config, array $params): bool
{
    $supplied = strtolower((string) ($params['sign'] ?? ''));
    if ($supplied === '') {
        return false;
    }
    return hash_equals(payment_sign_callback($config, $params), $supplied);
}

function payment_money_to_cents(string $value): int
{
    $value = trim($value);
    if (!preg_match('/^(0|[1-9]\d{0,8})(?:\.(\d{1,2}))?$/', $value, $matches)) {
        throw new InvalidArgumentException('金额格式不正确，最多两位小数');
    }
    $fraction = isset($matches[2]) ? str_pad($matches[2], 2, '0') : '00';
    $cents = ((int) $matches[1]) * 100 + (int) $fraction;
    if ($cents <= 0) {
        throw new InvalidArgumentException('金额必须大于零');
    }
    return $cents;
}

function payment_cents_to_text(int $cents): string
{
    return sprintf('%d.%02d', intdiv($cents, 100), $cents % 100);
}

function payment_http_json(string $method, string $url, ?array $payload = null): array
{
    if (!function_exists('curl_init')) {
        throw new RuntimeException('PHP 需要启用 curl 扩展');
    }
    $ch = curl_init($url);
    if ($ch === false) {
        throw new RuntimeException('无法初始化 HTTP 请求');
    }
    $headers = ['Accept: application/json'];
    $options = [
        CURLOPT_CUSTOMREQUEST => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 5,
        CURLOPT_TIMEOUT => 15,
        CURLOPT_FOLLOWLOCATION => false,
    ];
    if ($payload !== null) {
        $body = json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
        $headers[] = 'Content-Type: application/json';
        $options[CURLOPT_POSTFIELDS] = $body;
    }
    $options[CURLOPT_HTTPHEADER] = $headers;
    curl_setopt_array($ch, $options);
    $raw = curl_exec($ch);
    $error = curl_error($ch);
    $status = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    curl_close($ch);

    if ($raw === false) {
        throw new RuntimeException('请求支付网关失败：' . $error);
    }
    $data = json_decode($raw, true);
    if (!is_array($data)) {
        throw new RuntimeException('支付网关返回格式异常（HTTP ' . $status . '）');
    }
    if ($status < 200 || $status >= 300) {
        throw new RuntimeException('支付网关返回 HTTP ' . $status);
    }
    return $data;
}

function payment_create_order(array $config, string $payId, string $param, string $type, string $price): array
{
    $payload = [
        'mid' => (string) $config['mid'],
        'payId' => $payId,
        'param' => $param,
        'type' => $type,
        'price' => $price,
        'sign' => payment_sign_create($config, $payId, $param, $type, $price),
    ];
    if (trim((string) ($config['notify_url'] ?? '')) !== '') {
        $payload['notifyUrl'] = (string) $config['notify_url'];
    }
    if (trim((string) ($config['return_url'] ?? '')) !== '') {
        $payload['returnUrl'] = (string) $config['return_url'];
    }
    $response = payment_http_json('POST', (string) $config['gateway'] . '/pay/createOrder', $payload);
    if (($response['code'] ?? null) !== 1 || !is_array($response['data'] ?? null)) {
        throw new RuntimeException((string) ($response['msg'] ?? '创建支付失败'));
    }
    return $response['data'];
}

function payment_query_order(array $config, string $orderId): array
{
    $url = (string) $config['gateway'] . '/pay/getOrder?' . http_build_query(['orderId' => $orderId]);
    $response = payment_http_json('GET', $url);
    if (($response['code'] ?? null) !== 1 || !is_array($response['data'] ?? null)) {
        throw new RuntimeException((string) ($response['msg'] ?? '查询支付订单失败'));
    }
    return $response['data'];
}
