<?php
declare(strict_types=1);

function orders_find(string $payId): ?array
{
    $statement = demo_db()->prepare('SELECT * FROM orders WHERE pay_id = ?');
    $statement->execute([$payId]);
    $row = $statement->fetch();
    return is_array($row) ? $row : null;
}

function orders_recent(int $limit = 10): array
{
    $limit = max(1, min($limit, 50));
    $statement = demo_db()->query('SELECT * FROM orders ORDER BY created_at DESC LIMIT ' . $limit);
    return $statement->fetchAll();
}

function orders_create(
    string $payId,
    string $userId,
    string $param,
    string $channelType,
    int $amountCents
): void {
    $pdo = demo_db();
    $pdo->beginTransaction();
    try {
        $insert = $pdo->prepare(
            'INSERT INTO orders (pay_id, order_id, user_id, param, channel_type, amount_cents, status, created_at) '
            . 'VALUES (?, NULL, ?, ?, ?, ?, ?, ?)'
        );
        $insert->execute([
            $payId,
            $userId,
            $param,
            (int) $channelType,
            $amountCents,
            'pending',
            gmdate('c'),
        ]);

        $exists = $pdo->prepare('SELECT user_id FROM balances WHERE user_id = ?');
        $exists->execute([$userId]);
        if ($exists->fetch() === false) {
            $balance = $pdo->prepare('INSERT INTO balances (user_id, balance_cents) VALUES (?, 0)');
            try {
                $balance->execute([$userId]);
            } catch (PDOException $error) {
                // 并发创建同一账号的订单时，另一个请求可能已插入余额行。
                $exists->execute([$userId]);
                if ($exists->fetch() === false) {
                    throw $error;
                }
            }
        }
        $pdo->commit();
    } catch (Throwable $error) {
        if ($pdo->inTransaction()) {
            $pdo->rollBack();
        }
        throw $error;
    }
}

function orders_set_platform_id(string $payId, string $orderId): void
{
    $statement = demo_db()->prepare('UPDATE orders SET order_id = ? WHERE pay_id = ?');
    $statement->execute([$orderId, $payId]);
}

function orders_mark_failed(string $payId): void
{
    $statement = demo_db()->prepare("UPDATE orders SET status = 'failed' WHERE pay_id = ? AND status = 'pending'");
    $statement->execute([$payId]);
}

/**
 * 幂等入账：只有待支付订单会变成已支付并增加余额。
 * 返回 paid 表示本次完成入账，already_paid 表示重复通知或重复查询。
 */
function orders_settle(string $payId, int $reallyPriceCents): string
{
    if ($reallyPriceCents <= 0) {
        throw new InvalidArgumentException('实付金额必须大于零');
    }
    $pdo = demo_db();
    $pdo->beginTransaction();
    try {
        $order = orders_find($payId);
        if ($order === null) {
            throw new DomainException('订单不存在');
        }
        if ($order['status'] === 'paid') {
            $pdo->commit();
            return 'already_paid';
        }
        if ($order['status'] !== 'pending') {
            throw new DomainException('当前订单状态不能入账');
        }

        $update = $pdo->prepare(
            "UPDATE orders SET status = 'paid', really_price_cents = ?, paid_at = ? "
            . "WHERE pay_id = ? AND status = 'pending'"
        );
        $update->execute([$reallyPriceCents, gmdate('c'), $payId]);
        if ($update->rowCount() !== 1) {
            $current = orders_find($payId);
            if ($current !== null && $current['status'] === 'paid') {
                $pdo->commit();
                return 'already_paid';
            }
            throw new RuntimeException('订单状态已变化，未完成入账');
        }

        $amount = (int) $order['amount_cents'];
        $userId = (string) $order['user_id'];
        $credit = $pdo->prepare('UPDATE balances SET balance_cents = balance_cents + ? WHERE user_id = ?');
        $credit->execute([$amount, $userId]);
        if ($credit->rowCount() === 0) {
            $insert = $pdo->prepare('INSERT INTO balances (user_id, balance_cents) VALUES (?, ?)');
            try {
                $insert->execute([$userId, $amount]);
            } catch (PDOException $error) {
                // 并发入账时另一个请求可能已经创建余额行，重试累加。
                $credit->execute([$amount, $userId]);
                if ($credit->rowCount() !== 1) {
                    throw $error;
                }
            }
        }

        $pdo->commit();
        return 'paid';
    } catch (Throwable $error) {
        if ($pdo->inTransaction()) {
            $pdo->rollBack();
        }
        throw $error;
    }
}
