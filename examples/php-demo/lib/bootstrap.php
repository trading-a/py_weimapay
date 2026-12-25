<?php
declare(strict_types=1);

function demo_config(): array
{
    static $config = null;
    if ($config === null) {
        $loaded = require __DIR__ . '/../config.php';
        if (!is_array($loaded)) {
            throw new RuntimeException('config.php 必须返回配置数组');
        }
        foreach (['gateway', 'mid', 'key'] as $name) {
            if (trim((string) ($loaded[$name] ?? '')) === '') {
                throw new RuntimeException('缺少配置：' . $name . '，请设置对应的 WEIMAPAY_* 环境变量');
            }
        }
        $config = $loaded;
    }
    return $config;
}

function h(?string $value): string
{
    return htmlspecialchars((string) $value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function demo_start_session(): void
{
    if (session_status() !== PHP_SESSION_ACTIVE) {
        session_start();
    }
}

function csrf_token(): string
{
    demo_start_session();
    if (empty($_SESSION['csrf_token']) || !is_string($_SESSION['csrf_token'])) {
        $_SESSION['csrf_token'] = bin2hex(random_bytes(32));
    }
    return $_SESSION['csrf_token'];
}

function verify_csrf(): void
{
    demo_start_session();
    $expected = $_SESSION['csrf_token'] ?? '';
    $supplied = $_POST['csrf_token'] ?? '';
    if (!is_string($expected) || !is_string($supplied) || $expected === '' || !hash_equals($expected, $supplied)) {
        http_response_code(400);
        header('Content-Type: text/plain; charset=utf-8');
        echo 'CSRF 校验失败，请返回重试';
        exit;
    }
}

function demo_db(): PDO
{
    static $pdo = null;
    if ($pdo instanceof PDO) {
        return $pdo;
    }

    $config = demo_config();
    $dsn = (string) $config['db_dsn'];
    if (str_starts_with($dsn, 'sqlite:')) {
        $path = substr($dsn, strlen('sqlite:'));
        if ($path !== '' && $path !== ':memory:' && !is_dir(dirname($path))) {
            mkdir(dirname($path), 0775, true);
        }
    }

    $pdo = new PDO(
        $dsn,
        $config['db_user'] ?? null,
        $config['db_pass'] ?? null,
        [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES => false,
        ]
    );
    if (str_starts_with($dsn, 'sqlite:')) {
        $pdo->exec('PRAGMA busy_timeout = 5000');
    }

    $schema = file_get_contents(__DIR__ . '/../database/schema.sql');
    if ($schema === false) {
        throw new RuntimeException('无法读取 database/schema.sql');
    }
    foreach (array_filter(array_map('trim', explode(';', $schema))) as $statement) {
        $pdo->exec($statement);
    }
    return $pdo;
}

function demo_redirect(string $location): void
{
    header('Location: ' . $location, true, 302);
    exit;
}

function demo_plain(string $message, int $status = 200): void
{
    http_response_code($status);
    header('Content-Type: text/plain; charset=utf-8');
    echo $message;
}
