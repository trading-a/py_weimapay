# 浏览器端到端支付测试

测试对象为运行中的本地服务：管理端 `http://127.0.0.1:8000`，网关 `http://127.0.0.1:8001`。使用 Google Chrome 和 Playwright 进行真实点击、表单提交与跨页跳转，浏览器窗口为 1440×1000。测试订单和截图只来自 `test` 渠道，没有真实扣款。

## 测试结果

- 商户通过登录页进入统一控制台。
- 在“应用管理”中打开配置弹窗，通过页面表单设置默认通知地址、默认返回地址和回调域名并保存，配置成功发布。
- 商户服务端调用旧 `/createOrder` 创建 ¥12.34 支付单；顾客在另一个浏览器标签打开返回的 `payUrl`。
- 收银台正确显示商户、订单号、金额和可用渠道；点击微信测试渠道后显示二维码区域和“模拟支付成功”按钮。
- 点击模拟付款后，浏览器成功跳到跨域模拟商户返回页，页面显示订单 `BROWSER-1798041303`。
- 后台 worker 向模拟商户服务器发送旧格式 GET 回调；商户服务器校验 `sign` 成功并返回 `success`，控制台显示旧查询状态从 `2` 变为 `1`，通知状态为“已送达”。
- 回到商户控制台搜索商户订单号，支付列表显示“已支付”；进入详情可以看到金额、渠道尝试、通知确认和 ¥0.05 费用。
- 在详情页点击“发起退款”，填写 ¥3.00 和退款原因并确认。管理端经内网接口调用网关退款成功，页面显示退款“已退款”，累计已退 ¥3.00，仍保留“已支付”状态。
- 收尾时通过页面把演示应用的默认通知/返回地址清空，恢复为适合继续演示的配置。测试支付保留在开发库中供查看。

## 浏览器测试发现并修复的问题

第一次完整点击时，收银台付款已经成功，但 Chrome 在 POST 付款后跳往商户返回页时报 `net::ERR_ABORTED`。原因是收银台的 `Content-Security-Policy` 包含 `form-action 'self'`，而付款表单提交后的 303 需要跳到已登记的跨域商户返回地址；浏览器按 CSP 拦截了这次跳转。

移除了窄化的 `form-action 'self'` 指令，保留 `default-src 'self'`、图片 data URI、样式、`frame-ancestors 'none'` 和 `base-uri 'none'` 约束，然后重启网关重测。最终跨域返回页正常到达。自动化测试增加了对应的 CSP 回归断言；SQLite 和 MySQL 5.7 测试均通过。

## 截图

- [控制台经营概览](preview/browser/01-console-dashboard.png)
- [应用回调配置弹窗](preview/browser/02-app-config-dialog.png)
- [托管收银台：选择渠道](preview/browser/04-checkout-select-channel.png)
- [托管收银台：测试付款](preview/browser/05-checkout-waiting.png)
- [模拟商户返回页](preview/browser/06-merchant-return-page.png)
- [控制台支付列表（已支付）](preview/browser/07-console-payment-paid.png)
- [支付详情与退款记录](preview/browser/10-payment-detail-refunded.png)

结构化结果见 [browser-test-result.json](browser-test-result.json)。

