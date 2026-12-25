CREATE TABLE IF NOT EXISTS orders (
    pay_id VARCHAR(128) PRIMARY KEY,
    order_id VARCHAR(64) NULL,
    user_id VARCHAR(128) NOT NULL,
    param VARCHAR(500) NOT NULL,
    channel_type INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    really_price_cents INTEGER NULL,
    status VARCHAR(16) NOT NULL,
    created_at VARCHAR(32) NOT NULL,
    paid_at VARCHAR(32) NULL
);

CREATE TABLE IF NOT EXISTS balances (
    user_id VARCHAR(128) PRIMARY KEY,
    balance_cents INTEGER NOT NULL
);
