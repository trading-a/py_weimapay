# 旧商户接口兼容说明

本说明对应实现中的路由与行为。兼容目标是让现有商户服务端通常只修改网关地址；字段名、签名输入、返回层级和通知格式沿用旧协议。`huidiao=2`、`is_epay`、QQ 钱包以及移动收款监控端的内部接入不在公开文档范围内；平台内部的 AppPush 收款上报协议只在平台运营后台向平台管理员提供。

## 接入示例

以下示例只用于商户服务端，不要把通信密钥写进浏览器、App 或公开仓库。可通过环境变量读取网关地址、接入号和密钥。

### PHP：创建订单并跳转收银台

```php
<?php
$gateway = getenv('WEIMAPAY_GATEWAY');      // 例如 https://pay.example.com
$mid = getenv('WEIMAPAY_MID');              // 应用管理里的旧版接入号
$key = getenv('WEIMAPAY_LEGACY_KEY');       // 旧版通信密钥，仅放服务端

$order = [
    'mid' => $mid,
    'payId' => 'M' . date('YmdHis') . bin2hex(random_bytes(2)),
    'param' => '',
    'type' => '1',                           // 1 微信、2 支付宝；渠道需在应用中启用
    'price' => '0.10',                       // 元，两位小数
    'notifyUrl' => 'https://merchant.example.com/pay/notify',
    'returnUrl' => 'https://merchant.example.com/pay/result',
];
$order['sign'] = md5(
    $order['mid'] . $order['payId'] . $order['param'] .
    $order['type'] . $order['price'] . $key
);

$ch = curl_init($gateway . '/createOrder');
curl_setopt_array($ch, [
    CURLOPT_POST => true,
    CURLOPT_POSTFIELDS => http_build_query($order),
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_HTTPHEADER => ['Content-Type: application/x-www-form-urlencoded'],
    CURLOPT_TIMEOUT => 10,
]);
$response = curl_exec($ch);
$httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);
if ($httpCode !== 200 || !is_string($response)) {
    throw new RuntimeException('创建支付请求失败');
}
$result = json_decode($response, true);
if (($result['code'] ?? -1) !== 1) {
    throw new RuntimeException($result['msg'] ?? '创建支付失败');
}
header('Location: ' . $result['data']['payUrl']); // 跳转到托管收银台
exit;
```

### PHP：验证异步通知并按订单幂等处理

```php
<?php
$key = getenv('WEIMAPAY_LEGACY_KEY');
$fields = ['mid', 'payId', 'param', 'type', 'price', 'reallyPrice'];
$params = [];
foreach ($fields as $field) {
    $params[$field] = isset($_GET[$field]) ? (string) $_GET[$field] : '';
}
$expected = md5(
    $params['mid'] . $params['payId'] . $params['param'] .
    $params['type'] . $params['price'] . $params['reallyPrice'] . $key
);
if (!hash_equals($expected, isset($_GET['sign']) ? (string) $_GET['sign'] : '')) {
    http_response_code(400);
    exit('bad signature');
}

// 在本地数据库按 payId 找到自己的订单，校验金额，并在同一事务中幂等标记已支付。
// 只有本地业务处理成功后才返回 success；同一 payId 的重复通知不要重复发货。
header('Content-Type: text/plain');
echo 'success';
```

接入时先看下方“认证配置”和“创建支付”。回调必须校验签名，并且只以平台确认的支付结果为准；`returnUrl` 仅用于页面展示。

## 认证配置

在管理控制台的“应用管理”中：

- `旧版接入号 mid`：可填写商户在旧平台使用的数字接入号。
- `旧版通信密钥`：可填写原密钥；不会在创建后再次明文显示。
- 默认 `notifyUrl` / `returnUrl`：订单没有显式传入时使用。
- 允许的回调域名：按行登记主机名。订单级 URL 必须落在这些主机及其子域；默认 URL 的主机会在保存时自动补入。
- 旧查询来源 IP：每行一个地址。生产环境该列表为空时，`getOrder`、`checkOrder` 会拒绝查询；开发环境允许为空。
- 允许的渠道和费率：以应用为单位保存，创建支付时使用已发布渠道，成功收款时固化费率。

旧版 `mid` 在应用之间全局唯一。管理后台只显示密钥是否已配置。

## 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET、POST | `/createOrder` | 查询参数或 `application/x-www-form-urlencoded` 表单，不接收 JSON |
| GET、POST | `/pay/getOrder`、`/getOrder` | 按云端订单号查询 |
| GET、POST | `/pay/checkOrder`、`/checkOrder` | 成功后返回带旧参数的 `returnUrl` |
| GET | `/pay/payinfo?orderId=...` | 302 到新托管收银台 |
| GET | `/getpayurl` | 返回配置的网关域名，纯文本 |

## 创建支付

请求参数：

| 参数 | 必填 | 说明 |
|---|---|---|
| `mid` | 是 | 应用登记的旧版接入号 |
| `payId` | 是 | 商户订单号，应用内唯一；重复返回失败 |
| `param` | 否 | 原样保存、带回到查询结果与回调，默认空字符串 |
| `type` | 是 | `1` 微信、`2` 支付宝、`4` 仅当正式渠道支持时可用 |
| `price` | 是 | 正数金额，最多两位小数，例如 `0.10`；内部换算为整数分 |
| `sign` | 是 | 见下方签名 |
| `isHtml` | 否 | `1` 返回 302 到收银台，其他值返回 JSON |
| `notifyUrl` | 否 | 订单级成功回调地址，必须匹配应用域名白名单 |
| `returnUrl` | 否 | 订单级返回地址，必须匹配应用域名白名单 |

签名用原请求中的字符串拼接，不使用分隔符：

```text
sign = lower_hex(md5(mid + payId + param + type + price + 旧版通信密钥))
```

`param` 缺省时用空字符串。同一参数在查询与表单中重复出现会直接失败。

成功 JSON：

```json
{
  "code": 1,
  "msg": "成功",
  "data": {
    "payId": "M202612230001",
    "orderId": "202612232330121896",
    "payType": 1,
    "price": "0.10",
    "reallyPrice": "0.10",
    "payUrl": "https://新网关地址/c/支付令牌",
    "isAuto": 0,
    "state": 0,
    "timeOut": 5,
    "date": 1798039812
  }
}
```

- `orderId`：18 位数字，沿用“服务器本地时间 14 位 + 4 位随机数字”的规则，全局唯一；不要从其中解析创建时间，创建时间用 `date`。
- `payType`：请求中的 `type`。
- `price` / `reallyPrice`：按旧回调使用的两位小数文本格式输出，两者数值相同。正式渠道按订单金额收费，不再为区分个人账户到账额外加减分。
- `payUrl`：新平台收银台地址，可生成二维码或直接打开；扫描后还会经过新收银台。
- `isAuto`：新收银台金额由订单固定，返回 0，沿用旧字段“是否还要用户输入金额”的含义。
- `timeOut`：应用的旧版有效期分钟数；`date` 为创建时间 Unix 秒。
- `state`：见状态映射。

失败 JSON 仍是 `{"code": -1, "msg": "..."}`；商户或应用不可用时可能为 `code=-6`。旧版余额和套餐不存在，所以旧专用余额错误码不会出现。签名错误、重复订单、没有可用渠道均不会创建支付单。

## 查询

`orderId` 是参数。查询接口没有签名。

`getOrder` 返回与创建时相同的 `data` 字段，`state` 和 `payUrl` 为当前值。订单不存在返回 `code=-1`。

`checkOrder`：

- 未支付或不可支付：`code=-1`，消息分别为未支付/已过期。
- 已确认收款：`code=1`，`data` 为字符串形式的返回地址：

```text
{returnUrl}?mid=...&payId=...&param=...&type=...&price=...&reallyPrice=...&sign=...
```

即使通知尚未被商户确认（`state=2`），只要平台已确认付款，`checkOrder` 就返回完成地址。该地址和回调参数签名使用：

```text
lower_hex(md5(mid + payId + param + type + price + reallyPrice + 旧版通信密钥))
```

`returnUrl` 已带查询串时追加 `&`。返回页只作展示，不能当作收款确认。

### 状态映射

| 网关实际状态 | 旧 `state` |
|---|---|
| 等待付款、待用户付款、渠道处理中、正在关闭 | `0` |
| 已确认收款但成功通知还未送达/确认 | `2` |
| 已确认收款并且通知已确认，或订单没有配置成功通知 | `1` |
| 明确未收款就失败、取消，或本地过期后未确认到账 | `-1` |

已显示 `-1` 的订单如果后来取得渠道核验过的成功证据，会改为 `succeeded` 并发送成功回调。

## 成功通知

平台向订单确认的 `notifyUrl` 发 GET，保留原 URL 的查询参数并追加：

```text
mid, payId, param, type, price, reallyPrice, sign
```

签名规则同 `checkOrder`。不加入事件号或其他新字段。平台把 **HTTP 2xx 且响应正文 `trim()` 后等于 `success`** 视为送达，其他响应继续重试。一次失败不改收款事实；持续失败只使旧状态保持 `2`，并可在控制台重发。

兼容策略：

- 接受已登记主机上的 HTTP 和 HTTPS 地址；生产仍会拒绝内网、回环、链路本地和重定向。HTTP 是旧协议兼容风险，商户换成 HTTPS 不需要改代码。
- 没有事件号，可能因超时重复到达，商户应以 `payId`（以及订单金额）做幂等。
- 旧接口没有退款业务，因此不会发送格式不同的退款回调；退款由控制台管理和查看。

## 收银台与配置发布

`/pay/payinfo?orderId=...` 与 `/c/{token}` 都只接受订单令牌定位。收银台展示服务端确定的金额，用户点击方式后发起测试/正式渠道尝试；付款成功与否只由网关核验渠道结果决定。测试渠道会显示“模拟支付成功”，生产环境禁用该按钮和测试渠道。

保存应用配置会立即发布新版本；渠道或商户状态变化也会重新发布。已有支付单继续关联创建时的金额、费率与订单内容；停止一个渠道不影响已有订单的确认和退款。

旧订单不导入。切换时针对单个商户停止旧网关的新下单，等待其开放订单完成或过期，再把商户配置指向新网关；不要把仍有展示中付款链接的同一域名直接切走。
