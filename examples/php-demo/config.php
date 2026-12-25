<?php
declare(strict_types=1);

return [
    'gateway' => rtrim((string) (getenv('WEIMAPAY_GATEWAY') ?: ''), '/'),
    'mid' => (string) (getenv('WEIMAPAY_MID') ?: ''),
    'key' => (string) (getenv('WEIMAPAY_KEY') ?: ''),
    'notify_url' => (string) (getenv('WEIMAPAY_NOTIFY_URL') ?: ''),
    'return_url' => (string) (getenv('WEIMAPAY_RETURN_URL') ?: ''),
    'db_dsn' => (string) (getenv('WEIMAPAY_DB_DSN') ?: 'sqlite:' . __DIR__ . '/data/demo.sqlite'),
    'db_user' => getenv('WEIMAPAY_DB_USER') ?: null,
    'db_pass' => getenv('WEIMAPAY_DB_PASS') ?: null,
];
