# 接口文档

本文面向接入微码支付接口的开发者，说明创建支付、查询结果、托管收银台、异步通知、签名和接入示例。

## 1. 接入前准备

### 1.1 适用对象与支付方式

- 本文面向需要接入微码支付的商户系统，字段、签名和通知格式保持固定。
- 支付到账使用 `budpay.apk` 在专用安卓手机上确认微信、支付宝到账。
- 本文只涵盖列出的接口和支付方式；QQ 钱包等其他功能不受支持。

### 1.2 最短接入路径

先用测试渠道跑通一笔，不需要先准备收款码和挂机手机：

1. **准备接入信息**：在商户控制台创建应用，获取接入号 `mid` 和通信密钥；登记默认通知地址、返回地址和允许的回调域名。查询接口没有签名，生产环境还需配置查询来源 IP。
2. **创建订单**：商户服务端按 2.2 节签名，调用 `POST /pay/createOrder`，保存返回的 `orderId` 和 `payUrl`。
3. **用户付款**：把 `payUrl` 生成二维码或直接发给用户；测试渠道可在收银台完成模拟付款。
4. **确认结果**：平台向 `notifyUrl` 发送带签名的 GET 通知。商户验签、核对金额并幂等处理后返回 HTTP 2xx 和 `success`。通知未到或 `state=2` 时调用 `/pay/getOrder` 查询；`state` 为 `1` 或 `2` 都表示已收款。
5. **联调验收**：跑通“创建 → 付款 → 查询 → 通知 → 重复通知 → 对账”，上线前按 1.7 节检查。

使用个人收款码收款时，再完成以下准备：

- 在商户控制台“二维码管理”上传真实可扫的收款码，填写与二维码一致的“二维码内容/支付链接”并选择金额模式，确认对应渠道已启用 `personal_qr`。
- 在“应用管理 → 监控端配置”生成配置二维码或配置字符串，用官方 `budpay.apk` 扫码或粘贴，保持手机联网、校时并允许后台运行；确认流程见 1.3 节。

### 1.3 支付如何确认到账

创建支付接口只负责**创建一笔待付款订单并返回收银台地址**，不会在请求里等待顾客输入密码，也不会因为浏览器跳转回来就代表付款成功。接口使用移动监控端确认到账：商户在自己的专用安卓手机上安装 `budpay.apk`，由手机监听微信、支付宝到账通知并上报平台。完整过程是：

```text
[0] 商户在应用管理打开“监控端配置”，用 budpay.apk 扫描二维码
    或粘贴配置字符串；保持挂机手机联网、校时并允许通知使用权
          ↓
[1] 商户服务端 POST /pay/createOrder（带签名）
          ↓
[2] 平台按 type 选择该应用的活跃收款二维码，分配唯一实付金额
    创建支付单和支付尝试，返回 orderId + payUrl
          ↓
[3] 用户打开 payUrl，收银台立即展示商户二维码和应支付的实付金额
          ↓
[4] 用户扫码并按页面显示的实付金额付款；挂机手机收到到账通知，
    budpay.apk 上报到账金额和渠道
          ↓
[5] 平台验签、校时，按应用、渠道、实付金额匹配 personal_qr 支付尝试
    确认成功，支付单变为已收款（state=2 或 1）
          ↓
[6] 平台向 notifyUrl 发送带签名的 GET 通知
          ↓
[7] 商户验签 → 幂等更新订单 → 返回 HTTP 2xx 且正文 success
          ↓
[8] 通知失败时平台重试；商户随时可调用 /pay/getOrder 查询对账
```

关键点：

- **准备监控端**：在专用安卓手机上安装 `budpay.apk`，开启系统“通知使用权”。在商户控制台“应用管理 → 监控端配置”打开该应用的配置，用 APK 扫码，或把同一份配置字符串粘贴到 APK 的手工配置中。配置和下载入口见下文及[工具下载](/downloads)。
- **创建支付**：商户服务端向平台提交订单号、金额、渠道、回调地址等，平台保存支付单并返回 `orderId`（平台订单号）和 `payUrl`（托管收银台）。
- **用户付款**：用户打开 `payUrl`，收银台直接展示商户上传的收款二维码和实付金额；`any`（不限金额）码需要用户扫码后手动输入页面显示的准确金额，`fixed`（固定金额）码必须与订单金额完全相等才会被选中。页面提示、截图、二维码文本都不是到账依据；是否到账由平台确认的支付结果决定。
- **监控端确认收款**：`budpay.apk` 是商户侧的手机监听工具，不是顾客付款 App。它收到微信或支付宝的到账通知后，把渠道、金额和时间签名上报给平台。平台验签、校时后，只匹配应用、渠道、实付金额一致且当前尝试为 `personal_qr` 的进行中支付单；测试渠道和未来官方渠道不会被 AppPush 确认。监控端上报失败、手机离线、金额不一致或监控端不在线时，平台不会仅凭页面或通知提示确认到账。
- **商户异步通知**：平台向订单的 `notifyUrl` 发起 GET，带上订单号和签名参数。只有商户服务器完成验签、校验金额并在本地幂等地记录/发货后，才返回 `HTTP 2xx` 且正文为 `success`；其他响应会重试。
- **查询兜底**：异步通知可能延迟、超时或重复。商户应使用 `/pay/getOrder` 核对；不能只等通知，也不能只依赖用户浏览器返回。

监控端上报用于确认通过 `/pay/createOrder` 创建的支付单。它支持微信和支付宝到账通知，不处理 QQ 钱包。

**监控端的配置二维码和配置字符串**

商户控制台“应用管理 → 监控端配置”会为每个应用显示：

- 一张供 `budpay.apk` 扫描的二维码；
- 与二维码内容完全一致的配置字符串，可复制后粘贴到 APK 的手工配置框。

两者内容都是 `网关主机[:端口]/通信密钥/接入号`。原版 APK 会自动去掉配置开头的 `http://` 或 `https://`，并按 `/` 拆成这三段，因此请直接使用控制台显示的完整字符串，不要改动分隔符或顺序。二维码和字符串包含通信密钥，只应交给本商户的挂机手机；商户归属账号可以在控制台按需重新查看，每次查看都会留下操作记录。

挂机手机需要联网、系统时间准确，并被允许在后台运行。APK 请求固定使用 `http://`，所以服务地址必须让手机通过 HTTP 可达，或能从 HTTP 正确跳转到 HTTPS。`屏幕永亮.apk` 是工具下载中的可选挂机辅助工具，用于保持亮屏或 CPU 唤醒，不参与支付上报和到账确认。

如果订单没有配置 `notifyUrl`，平台不会发送成功通知，支付确认后状态显示为 `1`；此时必须靠商户主动查询。

### 1.4 `returnUrl`、`notifyUrl` 和查询分别做什么

| 地址/动作 | 触发方 | 用途 | 是否等于到账确认 |
|---|---|---|---|
| `payUrl` | 商户服务端拿到后发给用户 | 打开平台托管收银台 | 否 |
| `returnUrl` | 用户浏览器支付后跳回 | 给用户展示结果页，提升体验 | **否，任何人都可以伪造页面跳转** |
| `notifyUrl` | 平台服务端 | 向商户业务系统发送支付结果通知 | 是商户获取付款结果的主要异步入口，但必须验签并幂等处理 |
| `/pay/getOrder` | 商户服务端主动调用 | 查询、对账、补偿丢失的回调 | 是平台查询结果来源 |

`/pay/getOrder` 在平台确认收款后返回带签名的 `returnUrl`，可用于恢复用户的结果页。它只用于页面展示，不能作为收款确认；商户仍应以 `state`、验签后的异步通知或商户自己的查询结果为准。

推荐做法：前端只在用户支付完成后轮询**商户自己的服务端**，再由商户服务端调用平台查询接口后告诉前端结果；不要在浏览器里判断到账，也不要把通信密钥写进公开网页或不受控的应用。监控端应通过商户控制台生成的二维码或配置字符串获取配置。

### 1.5 `state` 的正确读法

| `state` | 含义 | 商户应该做什么 |
|---|---|---|
| `0` | 等待付款、渠道处理中或正在关闭 | 展示付款入口，提示用户完成支付；按自己的业务超时处理，不能当成失败去重复创建同号订单 |
| `2` | 平台已确认收款，但成功通知尚未送达/确认 | **已经付款**，可通过查询结果发货或等待回调；不要因为 `2` 又让用户付款 |
| `1` | 已确认收款，并且通知已确认；或订单没有配置通知地址 | 已付款，按本地订单幂等完成业务 |
| `-1` | 明确失败/取消，或超时未确认到账 | 通常视为未收款；但平台如果之后取得可核验的迟到成功证据，仍可能纠正为已支付并补发回调，需保留订单并处理迟到通知 |

因此：**`1` 和 `2` 都是已收款**；`2` 只是“钱已确认、通知尚未被商户成功确认”，不是未付款。

### 1.6 回调必须做到的四件事

1. 用 `mid + payId + param + type + price + reallyPrice + 通信密钥` 验签，不能只看 `payId`。
2. 按 `payId` 找到自己的订单，再核对金额、商户和应用，防止串单。
3. 在同一个本地事务里把你方订单置为已支付并完成发货/记账，用订单状态做幂等；同一条通知重复到达不能重复发货。
4. 本地业务处理成功后，才返回 HTTP 2xx、响应正文 `success`。如果数据库写失败，不要返回 `success`。

通知没有事件号，平台可能在超时后再次发送同一条通知；商户必须用 `payId` 做幂等。接口不发送退款通知，不要等待退款回调。

### 1.7 上线前检查

- 确认应用已启用、所需支付方式已开通，通知和返回地址已经登记在允许的域名下。
- 确认通信密钥只保存在商户服务端和受控监控端，没有写进前端页面、安装包或公开仓库。
- 确认 `notifyUrl` 已做验签、金额核对和幂等处理，成功处理后才返回 HTTP 2xx 且正文为 `success`。
- 确认有定时查询补偿；使用手机监控端时，确认手机保持联网、时间准确并允许后台运行。
- 确认页面跳转、重复通知和 `state=2` 都不会导致重复发货；**最终支付结果以平台查询与验签后的状态为准**。

## 2. 通用约定

### 2.1 请求格式与编码

- `GET` 接口只从查询串读取参数，参数值需要按 URL 规则编码。
- `POST` 接口同时接受 `application/x-www-form-urlencoded` 和 `application/json`。两种格式的字段名、字符串值和签名规则完全相同。
- JSON 请求体必须是对象，且每个字段值都必须是字符串。例如金额写 `"0.10"`，不要写数字 `0.10`；布尔值、数组、对象和 `null` 都会被拒绝。签名使用传入的字符串本身，不经过 JSON 序列化或数值格式化。
- 参数可以同时出现在查询串和请求体中，但同一个参数只能出现一次；查询串内重复、表单内重复、JSON 重复键以及查询串与请求体同名都会被拒绝。
- 请求和响应统一使用 UTF-8。JSON 响应类型为 `application/json`。
- 非空请求体只支持表单或 JSON。使用其他类型时返回参数错误，不会创建支付单。
- 创建支付支持 `GET` 和 `POST`，建议使用 `POST`，避免订单参数进入 URL 和访问日志。

### 2.2 签名

创建支付使用：

```text
sign = lower_hex(md5(mid + payId + param + type + price + 通信密钥))
```

异步通知和 `/pay/getOrder` 返回的签名完成地址使用：

```text
sign = lower_hex(md5(mid + payId + param + type + price + reallyPrice + 通信密钥))
```

拼接时使用参数解码后的原始字符串，不加分隔符、不排序、不做 URL 编码，也不使用 JSON 文本。`param` 缺省时按空字符串参与签名。

以 `mid=100001`、`payId=M202612250001`、`param=order-42`、`type=1`、`price=0.10`、通信密钥 `test_secret_key` 为例：

- 创建支付签名：`df40335d681f4d9b8846d8d99a53b9e6`
- 回调签名（`reallyPrice` 也为 `0.10`）：`2d14eef7f6f90ce8d645a1f35017bc8b`

示例中的通信密钥仅用于演示，不能用于实际接入。

### 2.3 响应与错误

业务接口通常返回 JSON：

```json
{
  "code": 1,
  "msg": "成功",
  "data": {}
}
```

- `code=1` 表示请求成功；`code=-1` 表示参数、签名、状态或业务校验失败；`code=-6` 表示商户不存在或状态异常。
- 业务失败通常仍是 HTTP 200，响应体为 `{"code": -1, "msg": "..."}`，`data` 不存在。不要只判断 HTTP 状态码。
- 创建支付在 `isHtml=1` 时返回 HTTP 302 到收银台，不返回 JSON。
- `/pay/payInfo` 返回 HTTP 302 或 404，响应体不是 JSON；缺少必填参数时可能返回 422。
- `/pay/getPayUrl` 返回 HTTP 200 纯文本，不是 JSON。
- 创建失败不会产生支付单，例如签名错误、重复订单号、没有可用渠道或回调地址不在白名单。
- 商户预付款余额不足或为负时，创建销售支付单会返回 `{"code": -1, "msg": "预付款余额不足，请先充值"}`；充值单不受此限制。

### 2.4 金额、时间与订单号

- 金额在接口中使用两位小数字符串，例如 `"0.10"`、`"12.50"`。`price` 是商户下单金额，`reallyPrice` 是实际应付/实收金额。
- 个人收款码不限金额模式会从 `price` 起按 1 分递增，避开同应用、同渠道类型下仍在进行中的金额，因此 `price` 与 `reallyPrice` 可能不同。回调与返回地址会同时携带两个字段，验签必须使用原值。
- `date` 是创建时间的 Unix 秒。`timeOut` 是应用的支付有效期分钟数。
- `orderId` 是 18 位数字的平台订单号，全局唯一；不要从中解析创建时间。
- 金额和订单号都应作为字符串保存和比较，不要用浮点数计算金额。

## 3. 接口

### 3.1 创建支付

`GET /pay/createOrder`、`POST /pay/createOrder`

创建一笔待付款订单，返回平台订单号和托管收银台地址。该接口不会等待用户付款。

请求参数：

| 参数 | 必填 | 说明 |
|---|---|---|
| `mid` | 是 | 应用登记的接入号 |
| `payId` | 是 | 商户订单号，应用内唯一；重复返回失败 |
| `param` | 否 | 原样保存、带回到查询结果与回调，默认空字符串 |
| `type` | 是 | `1` 微信、`2` 支付宝、`4` 仅当正式渠道支持时可用 |
| `price` | 是 | 正数金额，最多两位小数，例如 `"0.10"` |
| `sign` | 是 | 按 2.2 节计算 |
| `isHtml` | 否 | `"1"` 返回 302 到收银台，其他值返回 JSON |
| `notifyUrl` | 否 | 订单级成功回调地址，必须匹配应用域名白名单 |
| `returnUrl` | 否 | 订单级返回地址，必须匹配应用域名白名单 |

请求示例（POST 表单）：

```http
POST /pay/createOrder HTTP/1.1
Host: pay.example.com
Content-Type: application/x-www-form-urlencoded

mid=100001&payId=M202612250001&param=order-42&type=1&price=0.10&sign=df40335d681f4d9b8846d8d99a53b9e6&notifyUrl=https%3A%2F%2Fmerchant.example.com%2Fpay%2Fnotify&returnUrl=https%3A%2F%2Fmerchant.example.com%2Fpay%2Fresult
```

请求示例（POST JSON）：

```http
POST /pay/createOrder HTTP/1.1
Host: pay.example.com
Content-Type: application/json

{
  "mid": "100001",
  "payId": "M202612250001",
  "param": "order-42",
  "type": "1",
  "price": "0.10",
  "sign": "df40335d681f4d9b8846d8d99a53b9e6",
  "notifyUrl": "https://merchant.example.com/pay/notify",
  "returnUrl": "https://merchant.example.com/pay/result"
}
```

请求示例（GET 查询串）：

```http
GET /pay/createOrder?mid=100001&payId=M202612250001&param=order-42&type=1&price=0.10&sign=df40335d681f4d9b8846d8d99a53b9e6 HTTP/1.1
Host: pay.example.com
```

成功响应（HTTP 200）：

```json
{
  "code": 1,
  "msg": "成功",
  "data": {
    "payId": "M202612250001",
    "param": "order-42",
    "orderId": "202612251030001234",
    "payType": 1,
    "price": "0.10",
    "reallyPrice": "0.10",
    "payUrl": "https://pay.example.com/c/9f2c4d7a1b",
    "isAuto": 0,
    "state": 0,
    "timeOut": 5,
    "date": 1798194600
  }
}
```

响应字段：

- `orderId`：平台订单号。
- `payId`、`param`、`payType`：创建时提交的商户订单号、附加参数和支付方式。
- `price`、`reallyPrice`：下单金额和当前实际应付金额，均为两位小数文本。
- `payUrl`：托管收银台地址，可生成二维码或直接打开。
- `isAuto`：选中不限金额码时为 `1`，需要用户扫码后输入 `reallyPrice`；固定金额码或其他渠道为 `0`。
- `state`：见 1.5 节。
- `timeOut`、`date`：支付有效期分钟数和创建时间。

当 `isHtml=1` 时，响应为：

```http
HTTP/1.1 302 Found
Location: https://pay.example.com/c/9f2c4d7a1b
```

失败响应示例（HTTP 200）：

```json
{
  "code": -1,
  "msg": "签名错误"
}
```

### 3.2 查询支付

`GET /pay/getOrder`、`POST /pay/getOrder`

按平台订单号查询支付状态和当前字段。平台已确认收款后，响应还会返回带签名的完成地址，替代单独的状态确认接口。

查询接口没有签名，受应用“查询来源 IP”限制。生产环境未配置来源 IP 时拒绝查询；开发环境允许为空。`orderId` 必填。

请求参数：

| 参数 | 必填 | 说明 |
|---|---|---|
| `orderId` | 是 | 创建支付时返回的平台订单号 |

请求示例（GET）：

```http
GET /pay/getOrder?orderId=202612251030001234 HTTP/1.1
Host: pay.example.com
```

请求示例（POST 表单）：

```http
POST /pay/getOrder HTTP/1.1
Host: pay.example.com
Content-Type: application/x-www-form-urlencoded

orderId=202612251030001234
```

请求示例（POST JSON）：

```http
POST /pay/getOrder HTTP/1.1
Host: pay.example.com
Content-Type: application/json

{
  "orderId": "202612251030001234"
}
```

待付款响应（HTTP 200）：

```json
{
  "code": 1,
  "msg": "成功",
  "data": {
    "payId": "M202612250001",
    "param": "order-42",
    "orderId": "202612251030001234",
    "payType": 1,
    "price": "0.10",
    "reallyPrice": "0.10",
    "payUrl": "https://pay.example.com/c/9f2c4d7a1b",
    "isAuto": 0,
    "state": 0,
    "timeOut": 5,
    "date": 1798194600,
    "returnUrl": ""
  }
}
```

已确认收款、但通知尚未确认的响应（HTTP 200）：

```json
{
  "code": 1,
  "msg": "成功",
  "data": {
    "payId": "M202612250001",
    "param": "order-42",
    "orderId": "202612251030001234",
    "payType": 1,
    "price": "0.10",
    "reallyPrice": "0.10",
    "payUrl": "https://pay.example.com/c/9f2c4d7a1b",
    "isAuto": 0,
    "state": 2,
    "timeOut": 5,
    "date": 1798194600,
    "returnUrl": "https://merchant.example.com/pay/result?mid=100001&payId=M202612250001&param=order-42&type=1&price=0.10&reallyPrice=0.10&sign=2d14eef7f6f90ce8d645a1f35017bc8b"
  }
}
```

- `returnUrl` 始终存在，是字符串。只有平台已确认收款（`state` 为 `1` 或 `2`）且订单配置了返回地址时才非空；未支付或未配置返回地址时为空字符串。
- 非空 `returnUrl` 是在订单返回地址后追加回调参数并签名的结果，签名规则与 4 节异步通知相同。`returnUrl` 已带查询串时使用 `&` 追加。
- `returnUrl` 只用于给用户展示结果页，不能当作到账确认。商户服务端应以 `state` 和验签后的通知为准。
- `state=1` 和 `state=2` 都表示已收款，区别见 1.5 节。
- 订单不存在或缺少 `orderId` 时返回失败 JSON；来源 IP 不在允许列表时返回 `来源地址未授权`。

失败响应示例（HTTP 200）：

```json
{
  "code": -1,
  "msg": "云端订单编号不存在"
}
```

### 3.3 托管收银台跳转

`GET /pay/payInfo?orderId=...`

按平台订单号跳转到该订单的托管收银台。这个接口面向浏览器，不返回 JSON，也没有签名和查询来源 IP 限制。

请求参数：

| 参数 | 必填 | 说明 |
|---|---|---|
| `orderId` | 是 | 创建支付时返回的平台订单号 |

请求示例：

```http
GET /pay/payInfo?orderId=202612251030001234 HTTP/1.1
Host: pay.example.com
```

订单存在时的响应：

```http
HTTP/1.1 302 Found
Location: https://pay.example.com/c/9f2c4d7a1b
```

订单不存在时的响应：

```http
HTTP/1.1 404 Not Found
Content-Type: text/plain; charset=utf-8

订单编号不存在
```

缺少 `orderId` 时由框架返回 HTTP 422。收银台展示的金额由平台按订单确定，并在页面每 3 秒查询一次状态；成功后跳转到带签名的 `returnUrl`。支付是否成功仍由平台确认，页面跳转和页面提示都不能作为到账依据。

### 3.4 获取网关主机

`GET /pay/getPayUrl`

返回可用的支付网关主机，供客户端拼接请求地址。响应是纯文本，不是完整 URL，也不包含协议；每行一个主机，末尾没有多余空行。

请求示例：

```http
GET /pay/getPayUrl HTTP/1.1
Host: pay.example.com
```

单主机响应示例：

```http
HTTP/1.1 200 OK
Content-Type: text/plain; charset=utf-8

pay.example.com
```

多主机响应示例：

```http
HTTP/1.1 200 OK
Content-Type: text/plain; charset=utf-8

pay1.example.com
pay2.example.com:8443
```

- 调用方应从非空行中随机选择一个主机，不要把第一行固定为唯一入口。
- 某个主机请求失败时，可以换另一个主机重试；创建订单仍使用同一套签名和参数。
- 如果服务配置包含端口，主机会形如 `127.0.0.1:8001`。客户端需要根据实际部署补上 `http://` 或 `https://`。
- 只有一个可用主机时，响应与单主机示例完全一致。

## 4. 异步通知

平台向订单确认的 `notifyUrl` 发 GET，保留原 URL 的查询参数并追加：

```text
mid, payId, param, type, price, reallyPrice, sign
```

签名规则与 `/pay/getOrder` 返回的 `returnUrl` 相同：

```text
lower_hex(md5(mid + payId + param + type + price + reallyPrice + 通信密钥))
```

请求示例：

```http
GET /pay/notify?from=platform&mid=100001&payId=M202612250001&param=order-42&type=1&price=0.10&reallyPrice=0.10&sign=2d14eef7f6f90ce8d645a1f35017bc8b HTTP/1.1
Host: merchant.example.com
```

商户处理成功后返回：

```http
HTTP/1.1 200 OK
Content-Type: text/plain; charset=utf-8

success
```

- 平台把 **HTTP 2xx 且响应正文 `trim()` 后等于 `success`** 视为送达，其他响应继续重试。
- 一次失败不改收款事实；持续失败只使状态保持 `2`，并可在商户控制台重发。
- 通知不加入事件号或其他字段，可能因超时重复到达，商户应以 `payId`（以及订单金额）做幂等。
- 接受已登记主机上的 HTTP 和 HTTPS 地址；生产环境仍会拒绝内网、回环、链路本地和重定向。HTTP 存在明文传输风险，商户换成 HTTPS 不需要改代码。
- 接口不提供退款 API，也不发送退款通知；退款由商户控制台管理和查看。

## 5. 接入示例

以下示例只用于商户服务端，不要把通信密钥写进公开网页、非受控应用或公开仓库。监控端配置只通过商户控制台生成。可通过环境变量读取服务地址、接入号和密钥。

### 5.1 PHP：创建订单并跳转收银台

```php
<?php
$gateway = getenv('WEIMAPAY_GATEWAY');      // 例如 https://pay.example.com
$mid = getenv('WEIMAPAY_MID');              // 应用管理里的接入号
$key = getenv('WEIMAPAY_KEY');              // 通信密钥，仅保存于商户服务端和受控监控端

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

$ch = curl_init($gateway . '/pay/createOrder');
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

### 5.2 PHP：验证异步通知并按订单幂等处理

```php
<?php
$key = getenv('WEIMAPAY_KEY');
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

## 6. 配置与生效

在商户控制台的“应用管理”中：

- `接入号 mid`：可填写商户的数字接入号。
- `通信密钥`：商户归属账号可以在应用行的“密钥管理”中随时查看或轮换，也可以在“监控端配置”中查看包含该密钥的配置二维码和字符串；查看和轮换都会留下操作记录。
- 默认 `notifyUrl` / `returnUrl`：订单没有显式传入时使用。
- 允许的回调域名：按行登记主机名。订单级 URL 必须落在这些主机及其子域；默认 URL 的主机会在保存时自动补入。
- 查询来源 IP：每行一个地址。生产环境该列表为空时，`/pay/getOrder` 会拒绝查询；开发环境允许为空。`/pay/payInfo` 不使用这个列表。
- 允许的渠道：以应用为单位保存。创建支付时只使用应用当前可用的渠道。平台佣金费率由平台按商户设置，创建订单时确定并记录，支付成功时从商户预付款账户扣除。

`mid` 在应用之间全局唯一。应用列表和普通接口只显示密钥是否已配置，不直接展示密钥；查看或轮换密钥时打开“密钥管理”，配置监控端时打开“监控端配置”。

`/pay/payInfo?orderId=...` 与 `payUrl` 中的 `/c/{token}` 都可以打开托管收银台，但定位方式不同：前者按平台订单号，后者按订单令牌。收银台每 3 秒查询一次状态，成功后跳转到带签名的 `returnUrl`。

每笔个人收款码支付单会记录下单时选中的 `qrcode_public_id`、`qrcode_name`、`qr_mode` 和渠道快照；二维码之后改名、停用、换归属或删除都不改变历史订单归属，后续可按 `qrcode_public_id` 统计收款。支付单在平台确认到账后才算成功：由 `budpay.apk` 签名上报，经平台验签、校时并按应用、渠道、实付金额匹配后确认。页面提示、浏览器跳转、截图和二维码文本都不能作为到账依据。个人收款码不支持平台在线退款，需线下处理。

保存应用配置后，对之后创建的支付单生效；已有支付单继续保留创建时的金额、佣金费率和订单内容。停止一个收款方式不影响已有订单的确认和退款。
