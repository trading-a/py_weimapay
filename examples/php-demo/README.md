# 微码支付 PHP 接入示例

这是一个不依赖 Composer 的最小 PHP 示例，演示：

- 调用 `/pay/createOrder` 创建支付单并跳转托管收银台；
- 接收 `/notify` 异步通知，验签、核对金额并幂等入账；
- 调用 `/pay/getOrder` 查询状态，补偿丢失的通知；
- 通过签名返回地址展示结果，但不把页面跳转当作到账确认。

接口字段、签名和状态含义以微码支付公开接口文档为准。本示例不包含 `budpay.apk` 监控端协议，也不负责生成 AppPush 上报。

## 环境要求

- PHP 8.0 或更高版本
- `curl` 扩展
- `pdo_sqlite` 扩展（默认 SQLite）；如使用 MySQL，需要 `pdo_mysql`
- Web 服务器或 PHP 内置服务器

## 配置

示例不包含任何真实密钥或数据库密码。请通过环境变量配置：

```bash
export WEIMAPAY_GATEWAY="https://pay.example.com"
export WEIMAPAY_MID="100001"
export WEIMAPAY_KEY="your-communication-key"
export WEIMAPAY_NOTIFY_URL="https://merchant.example.com/notify.php"
export WEIMAPAY_RETURN_URL="https://merchant.example.com/return.php"
```

数据库默认使用 `data/demo.sqlite`，首次访问时自动建表。也可以指定 MySQL：

```bash
export WEIMAPAY_DB_DSN="mysql:host=127.0.0.1;dbname=weimapay_demo;charset=utf8mb4"
export WEIMAPAY_DB_USER="demo"
export WEIMAPAY_DB_PASS="change-me"
```

Apache 可以在虚拟主机或 `.htaccess` 中使用 `SetEnv` 设置同样的变量。不要把通信密钥写进公开页面或代码仓库。

## 运行

将本目录部署到能访问的 Web 根目录，确保：

1. `WEIMAPAY_NOTIFY_URL` 指向 `notify.php`，且主机在应用的允许回调域名内。
2. `WEIMAPAY_RETURN_URL` 指向 `return.php`，且主机在允许域名内。
3. 主动查询会调用 `/pay/getOrder`；生产环境需要把运行 PHP 的服务器 IP 加入应用的“查询来源 IP”。
4. `data/` 目录不可被公网直接访问。示例提供了 Apache 的 `data/.htaccess`；使用 Nginx 时请自行拒绝 `/data/`。

本地可以使用 PHP 内置服务器验证（仅用于开发）：

```bash
php -S 127.0.0.1:8080
```

然后访问 `http://127.0.0.1:8080/index.php`。

## 文件说明

- `index.php`：填写充值账号和金额，提交本地下单。
- `create.php`：校验 CSRF、生成商户订单号、签名并调用 `/pay/createOrder`。
- `notify.php`：接收平台 GET 通知，验签、核对金额、事务入账，成功后才返回 `success`。
- `status.php`：调用 `/pay/getOrder` 展示状态，并在 `state=1` 或 `2` 时复用幂等入账逻辑。
- `return.php`：校验返回参数签名并展示本地状态，不改变订单状态。
- `lib/payment.php`：签名、金额换算和网关 HTTP 请求。
- `lib/orders.php`：本地订单查询、创建和幂等入账。
- `database/schema.sql`：订单表和余额表。

## 安全说明

- 示例用 `param` 传递充值账号，并在本地订单中保存该账号；正式业务应从登录会话确定用户，不要直接信任表单中的账号。
- 通知必须先验签、查本地订单、核对金额，再在事务中入账；只有事务提交成功后才返回 `success`。
- 重复通知和重复查询不能重复增加余额。
- `returnUrl` 只用于页面展示，任何人都可以伪造浏览器跳转；到账结果以异步通知和主动查询为准。
- 不要把 `data/demo.sqlite`、数据库密码或通信密钥提交到代码仓库或放到公网可访问目录。
