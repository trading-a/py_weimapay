# Playwright MCP 驱动 Chrome 的浏览器测试

本次测试不再使用临时 Node 脚本，而是使用会话内的 **Playwright MCP** 工具直接驱动浏览器。

浏览器探测结果：

```text
userAgent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
           (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36
browserVersion: 159.0.8154.112
User-Agent Client Hints: Google Chrome 159
```

## 测试步骤与实际结果

1. Playwright MCP 打开 `http://127.0.0.1:8000/`，进入登录页；使用商户账号登录，进入统一控制台。经营概览正常渲染。
2. 点击侧边栏“应用管理”，点击“配置”，在真实浏览器表单中填入本地回调 `http://127.0.0.1:8899/legacy`、返回地址 `http://127.0.0.1:8899/return`、域名 `127.0.0.1`，点击“保存并发布”。PATCH 返回 200，列表显示“已登记默认回调”。
3. 模拟商户服务端通过旧接口创建订单：
   - `payId = MCP-1798042328`
   - `orderId = 202612240012088378`
   - 金额 ¥18.80
   - 初始 `state=0`。
4. 在同一 Playwright 浏览器上下文新开标签，打开 `payUrl`。页面标题为“安全收银台 · 微码支付”，显示金额 ¥18.80；点击“微信支付”，页面出现二维码区域和“模拟支付成功”按钮。
5. 点击“模拟支付成功”。浏览器 POST 表单提交后 303 跳转到模拟商户返回页 `http://127.0.0.1:8899/return?...`，页面正确显示 `payId`。浏览器无 JavaScript 异常。
6. 在回调到达前轮询旧 `/pay/getOrder`，观察到中间态 `state=2`（已付款、通知未确认）；独立 worker 随后向本地模拟商户服务器发出 GET 回调，商户服务器验签成功并返回 `success` 后，轮询到 `state=1`。
7. 回到控制台“支付订单”，搜索 `MCP-1798042328`，列表显示“已支付”。点击进入支付单详情：金额 ¥18.80、平台费用 ¥0.07、回调“已确认”，页面可见支付时间和状态轨迹。
8. 点击“发起退款”，在弹窗填写 ¥2.50 和原因“Playwright MCP 浏览器退款测试”，点击“确认退款”。HTTP 200，退款单 `ref_TRE7g7qSw4HlYVd_` 状态 `succeeded`；详情页显示“已退款”，累计已退 ¥2.50，支付仍为“已支付”。
9. 收尾通过同一浏览器表单清空演示应用默认回调、返回地址和域名，PATCH 200，避免之后演示向已停止的临时回调服务发送通知。

## 网络错误说明

- 管理页初始化时 `/api/auth/me` 返回 401，用于探测未登录状态，属于预期行为。
- 收银台与模拟商户页请求 `/favicon.ico` 返回 404，属于测试页面的静态资源缺失，不影响业务流程。
- 没有浏览器 JavaScript 异常，没有失败的业务请求。

## 截图

截图由 Playwright MCP 浏览器页面直接保存，目录为 `docs/preview/browser-mcp/`：

- [商户控制台](preview/browser-mcp/01-console-dashboard.png)
- [应用回调配置弹窗](preview/browser-mcp/02-app-config-dialog.png)
- [收银台选择微信](preview/browser-mcp/04-checkout-select-channel.png)
- [收银台等待付款](preview/browser-mcp/05-checkout-waiting.png)
- [模拟商户返回页](preview/browser-mcp/06-merchant-return-page.png)
- [控制台显示已支付](preview/browser-mcp/07-console-payment-paid.png)
- [支付单详情](preview/browser-mcp/08-payment-detail-paid.png)
- [退款弹窗](preview/browser-mcp/09-refund-dialog.png)
- [退款后支付单详情（MCP 最终截图）](preview/browser-mcp/11-mcp-final-payment-detail.png)

结构化结果见 [playwright-mcp-result.json](playwright-mcp-result.json)。

