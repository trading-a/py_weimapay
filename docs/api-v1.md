# V1 商户接口说明

V1 是新接入和以后升级用的接口，与旧接口共享支付核心。金额为整数分，币种目前仅 `CNY`，金额以服务端返回为准。

## 接入示例

下面的 Python 示例演示签名下单，以及验证 Webhook 的基本方式。`key_id`、`secret` 和网关地址只在商户服务端保存，不能放进浏览器代码或公开仓库。

### Python：签名并创建支付

```python
import hashlib
import hmac
import json
import secrets
import time
import requests

GATEWAY = "https://pay.example.com"
KEY_ID = "key_xxx"                 # 应用管理里的新接口 Key ID
SECRET = "sk_xxx"                  # 创建/轮换密钥时只显示一次，仅放服务端

def signed_headers(method: str, path: str, body: bytes, query: str = "") -> dict:
    timestamp = str(int(time.time()))
    nonce = secrets.token_hex(16)  # 每次请求重新生成，长度 16–80
    signing = "\n".join([
        method.upper(),
        path,
        query,
        timestamp,
        nonce,
        hashlib.sha256(body).hexdigest(),
    ])
    signature = hmac.new(
        SECRET.encode("utf-8"), signing.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Key-Id": KEY_ID,
        "X-Timestamp": timestamp,
        "X-Nonce": nonce,
        "X-Signature": signature,
    }

payload = {
    "merchant_order_no": "M" + secrets.token_hex(6),
    "amount": 100,                 # 分
    "currency": "CNY",
    "description": "测试订单",
    "channel": "wechat_qr",
    "expires_in": 900,
    "notify_url": "https://merchant.example.com/pay/notify",
    "return_url": "https://merchant.example.com/pay/result",
}
# 对实际发送的字节签名；不要签名后重新序列化 JSON。
body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
response = requests.post(
    GATEWAY + "/v1/payments", data=body, headers=signed_headers("POST", "/v1/payments", body), timeout=10
)
print(response.status_code, response.json())
checkout_url = response.json()["data"]["checkout_url"]  # 首次为 201，幂等返回为 200
```

带查询参数的 GET 请求也需要签名。查询串要按名称和值的 UTF-8 字节排序，再分别用 RFC 3986 编码、以 `&` 连接，空格编码为 `%20`；具体规则见下方“请求签名”。业务重试需要重新生成时间、Nonce 和签名，不能复用同一组请求头。

### Python：验证 Webhook 并幂等消费

```python
def verify_and_parse_webhook(headers: dict, raw_body: bytes):
    timestamp = headers.get("X-Webhook-Timestamp", "")
    event_id = headers.get("X-Webhook-Id", "")
    signature = headers.get("X-Webhook-Signature", "")
    signing = "\n".join([
        "v1",
        timestamp,
        event_id,
        hashlib.sha256(raw_body).hexdigest(),
    ])
    expected = hmac.new(SECRET.encode("utf-8"), signing.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise ValueError("webhook signature invalid")
    event = json.loads(raw_body)
    # 生产里先以 event["id"] 去重，再按 event["type"] / data 更新本地业务；
    # 也可以重新查询 /v1/payments/{payment_id} 或 /v1/refunds/{refund_id} 核对。
    return event
```

Webhook 返回任意 2xx 表示已收到；事件可能重试、重复和乱序，处理必须幂等。V1 下单和验签的完整字段见下文。

## 请求签名

每个请求携带：

```http
X-Key-Id: key_xxx
X-Timestamp: 1798039812
X-Nonce: 每次请求的随机字符串
X-Signature: 小写十六进制 HMAC-SHA256
Content-Type: application/json
```

签名原文按换行拼接：

```text
METHOD
PATH（例如 /v1/payments，不含域名）
CANONICAL_QUERY
X-Timestamp
X-Nonce
lower_hex(sha256(raw_body))
```

- `METHOD` 大写。
- 查询参数按名称、值 UTF-8 字节排序，以 `&` 连接；键和值用 RFC 3986 百分号编码，空格为 `%20`。没有参数时为空字符串。
- 对实际发送的 `raw_body` 求摘要，签名后服务端才解析 JSON；空 body 的摘要为 `e3b0c...`。
- 密钥为创建应用或轮换 V1 密钥时显示一次的 `sk_...`。
- 时间与服务器相差超过 300 秒返回 `TIMESTAMP_INVALID`。同一 Key ID 的 `X-Nonce` 在有效窗口内不能复用；业务重试需重新签名、换 Nonce。

成功统一为 `{"request_id":"req_...","data":{...}}`。错误为 HTTP 状态码 +：

```json
{"request_id":"req_...","code":"ORDER_NO_CONFLICT","message":"...","data":null}
```

常见错误代码：`UNAUTHORIZED`、`SIGNATURE_INVALID`、`TIMESTAMP_INVALID`、`NONCE_REUSED`、`INVALID_REQUEST`、`ORDER_NO_CONFLICT`、`PAYMENT_STATE_CONFLICT`、`REFUND_EXCEEDS_AVAILABLE`、`NOT_FOUND`、`CHANNEL_UNAVAILABLE`。

## 创建支付

```http
POST /v1/payments
```

```json
{
  "merchant_order_no": "M202612230001",
  "amount": 9900,
  "currency": "CNY",
  "description": "标准版会员一个月",
  "channel": "wechat_qr",
  "expires_in": 900,
  "notify_url": "https://merchant.example.com/pay/notify",
  "return_url": "https://merchant.example.com/pay/result",
  "metadata": {"sku": "standard"}
}
```

- `merchant_order_no`：4–64 位字母、数字、点、下划线和连字符；应用内唯一。
- `amount`：大于零的整数分，最多 1 亿元。
- `channel`：可选；省略时由用户在收银台选择当前可用渠道。渠道代码在应用管理中配置。
- `expires_in`：300–7200，默认 900。
- `notify_url`、`return_url`：可选，必须匹配应用登记域名；未传使用应用默认值。
- `metadata`：字符串键值，总编码长度不超过 2KB，入库/在 V1 回调中原样带回，不参与路由。

首次创建返回 `201`，`data` 包含：

```json
{
  "payment_id": "pay_xxx",
  "merchant_order_no": "M202612230001",
  "status": "pending",
  "amount": 9900,
  "currency": "CNY",
  "channel": "wechat_qr",
  "checkout_url": "https://网关地址/c/令牌",
  "expires_at": "2026-12-23T15:45:00Z",
  "paid_at": null,
  "fee_amount": null,
  "refunded_amount": 0,
  "created_at": "...",
  "updated_at": "...",
  "metadata": {"sku": "standard"}
}
```

相同的 `merchant_order_no` 再次提交：金额、币种和渠道相容时返回 `200` 与已有支付单；金额或币种等不同返回 `409 ORDER_NO_CONFLICT`。创建接口不等待渠道交互，用户打开 `checkout_url` 后才有渠道尝试。

## 查询

```http
GET /v1/payments/{payment_id}
GET /v1/payments/by-order/{merchant_order_no}
GET /v1/refunds/{refund_id}
```

查询不需要业务幂等键，但仍需请求签名。只能访问当前应用自己的记录，其他应用的资源按不存在返回。

### 状态

| 状态 | 含义 |
|---|---|
| `pending` | 已建单，还没有可付款指令 |
| `requires_action` | 收银台已经展示二维码/跳转，等待用户 |
| `processing` | 渠道处理中或暂时结果不明；不能当失败，也不能换渠道再收一次 |
| `closing` | 已请求关闭，等待渠道确认；可能仍会成功 |
| `succeeded` | 已取得可核验的收款证据；后续退款不会把支付状态改回未支付 |
| `failed` | 渠道明确失败，没有确认收款 |
| `canceled` | 已关闭，没有确认收款 |
| `expired` | 本地到期且未确认，可能因核验到的迟到成功纠正为 `succeeded` |

## 关闭

```http
POST /v1/payments/{payment_id}/close
```

无 body，仍需空请求体签名。关闭成功或已取消返回 `200`，结果为 `canceled`；仍在等渠道确认返回 `202` 和 `closing`；已成功则返回 `409 PAYMENT_STATE_CONFLICT`。重复关闭不产生新尝试，也不会产生新的扣款。

## 退款

```http
POST /v1/payments/{payment_id}/refunds
```

```json
{
  "merchant_refund_no": "R202612230001",
  "amount": 3000,
  "reason": "部分商品退货"
}
```

- 仅 `succeeded` 的支付可退；`amount` 为大于零的整数分。
- 同一 `merchant_refund_no` 再次提交相同支付/金额，返回 `200` 和原退款单；用于其他内容返回 `409`。
- 成功/处理中的退款共同占用可退额度；`processing` 不是失败，不能释放额度。渠道不支持部分退款时会明确拒绝。
- 当前测试渠道同步成功。正式渠道需按真实异步状态实现，`processing` 一直保留到明确结果。

返回：

```json
{
  "refund_id": "ref_xxx",
  "payment_id": "pay_xxx",
  "merchant_refund_no": "R202612230001",
  "status": "succeeded",
  "amount": 3000,
  "currency": "CNY",
  "reason": "部分商品退货",
  "failure_reason": "",
  "created_at": "...",
  "completed_at": "..."
}
```

新退款返回 `201`。`status` 是 `processing`、`succeeded` 或 `failed`。

## Webhook

V1 支付和 V1 退款若配置了提醒地址，会产生异步通知。V1 通知事件：

- `payment.succeeded`：金额、渠道、支付时间、费用、`metadata`。
- `refund.succeeded` / `refund.failed`：退款单号和结果。

不逐笔通知过程状态；以查询为准。请求为 POST JSON，例如：

```json
{
  "id": "evt_xxx",
  "type": "payment.succeeded",
  "version": "1",
  "created_at": "2026-12-23T15:31:02Z",
  "data": {
    "payment_id": "pay_xxx",
    "merchant_order_no": "M202612230001",
    "status": "succeeded",
    "amount": 9900,
    "currency": "CNY",
    "channel": "wechat_qr",
    "paid_at": "2026-12-23T15:31:00Z",
    "fee_amount": 59,
    "metadata": {"sku": "standard"}
  }
}
```

请求头：

```http
X-Webhook-Id: evt_xxx
X-Webhook-Timestamp: Unix 秒
X-Webhook-Key-Id: key_xxx
X-Webhook-Signature: hex(HMAC_SHA256(webhook_secret, signing))
```

签名原文：

```text
v1
X-Webhook-Timestamp
X-Webhook-Id
lower_hex(sha256(raw_body))
```

Webhook 使用应用的 V1 密钥验证。生产只接受登记过的 HTTPS 地址，不跟随重定向、不访问内网/本机。平台将任意 2xx 视为送达，失败会指数退避重试。一次事件可能多次到达，`id` 不变；可能乱序；商户按事件号去重，必要时重新查询支付/退款状态。重试和人工重发会重新生成时间与签名。投递失败不回滚收款或退款。

## 测试渠道说明

本地内置 `wechat_qr`、`alipay_qr` 两个 `test` 渠道，仅用于联调。收银台会显示“模拟支付成功”；生产模式禁用此按钮并拒绝测试渠道。正式渠道的接入必须实现服务端的创建、查询、取消、退款和回调验签，不以客户端页面显示为依据。
