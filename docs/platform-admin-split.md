# 平台运营后台拆分说明与浏览器验证

## 最终边界

- 商户门户/商户工作台：`backend + frontend`，默认 8000；商户 Cookie 会话，只展示当前商户工作空间。
- 平台运营后台：`platform_admin/backend + platform_admin/frontend`，构建后由 8100 同端口提供页面和 API；5174 仅用于前端开发热更新。基于 `py-admin-framework` 的独立员工账号、JWT、RBAC、菜单和操作日志。
- 商户后台不再显示：商户审核、支付渠道、跨商户订单/应用筛选、操作审计、平台运营中心。相关路由和页面已移除；认证层忽略旧 `platform_role` 授予的任何平台权限。
- 平台运营后台提供：运营总览、商户审核、支付渠道、跨商户只读应用概览、全平台支付订单（详情/平台退款）、退款记录、异步通知监控（每次 HTTP 数据包）、AppPush 监控（含验签失败数据包）、AppPush 管理员协议说明、二维码资产、数据统计、业务审计，以及框架自带的员工/角色/菜单/日志。
- 不需要机构级数据权限：支付平台业务接口只按 RBAC 权限码判断，不按部门过滤。框架示例模块（公告、客户）、部门管理、数据权限范围控制（角色数据范围、角色部门、自定义数据部门）、字典管理、参数配置和示例仪表盘已从后端模型/服务/API、前端页面/路由/菜单和数据库中彻底删除，不是仅隐藏。

## 平台管理入口

平台管理员仍可在商户门户登录。商户后端给这类账号返回 `platform_admin_entry=true`，但它：

- 不拥有任何 `platform:*` 权限；
- 登录后的工作空间不是 `platform`；
- 不能访问旧商户后端中的平台接口；
- 侧栏比其他用户多一个“平台管理”入口。

点击入口后，商户后端用 HMAC-SHA256 签发 60 秒有效的短时凭据，跳转到独立平台后台 `/sso?token=...`；平台后台校验凭据、确认 `sub` 匹配平台员工库中的用户名后，签发自己的 JWT。普通商户账号访问入口返回 403。

开发环境同一组账号可以进入两个入口：商户门户使用 `admin@weimapay.local / Admin@123456`，独立平台后台直接登录也是这个账号；平台员工信息在独立 `pa_user` 表中，商户库中的同邮箱账号只是入口标记。

## 浏览器验证

使用 Playwright MCP 分两个独立浏览器上下文验证：

1. 普通商户 `merchant@weimapay.local` 登录商户门户：
   - 侧栏只有经营概览、统计、支付订单、二维码、退款、通知、应用、成员、设置和开发文档；
   - 没有“平台管理”，没有商户审核/支付渠道/操作审计；
   - `a[href="/api/auth/platform-entry"]` 数量为 0。
2. 平台管理员 `admin@weimapay.local` 登录商户门户：
   - 页面显示“平台管理员账号已登录”；
   - 工作空间为“平台管理账号 / 平台员工账号”，没有创建商户入口；
   - 侧栏多“平台管理 → 进入独立平台运营后台”；
   - 没有商户审核/支付渠道/操作审计菜单。
3. 点击“平台管理”：
   - 新标签页经商户后端 `/api/auth/platform-entry` 302 到 `http://127.0.0.1:8100/sso?token=...`；
   - 自动进入独立后台 `/dashboard`，标题为“运营总览 - 微码支付平台运营后台”；
   - 平台后台菜单：运营总览、支付运营及其下商户审核/渠道/应用概览/订单/退款/通知/二维码/统计/业务审计，以及系统监控/系统管理；
   - 页面无 JavaScript 错误。
4. 独立平台后台用 `admin@weimapay.local / Admin@123456` 直接登录，依次打开 12 个业务/协议页面：
   - `/dashboard`、`/payment/merchants`、`/payment/channels`、`/payment/apps`、`/payment/payments`、`/payment/refunds`、`/payment/notifications`、`/payment/app-push`、`/payment/app-push-protocol`、`/payment/qrcodes`、`/payment/statistics`、`/payment/audit`；
   - 全部标题正确、无 API 4xx/5xx、无 JavaScript 异常；二维码图片通过带 JWT 的 Blob 请求显示；
   - 异步通知详情展示每次真实 HTTP 投递的请求 URL/请求头/请求体、响应码/响应体、耗时与确认结果；
   - AppPush 详情展示请求数据包、处理结果、命中的支付单及后续通知状态；验签失败的请求也展示原签名、请求参数、请求头、原始请求体和失败响应。

## 单端口与路由边界验证

- 平台后台 `8100` 同端口加载全部 12 个页面，页面资源与业务 API 均为 `127.0.0.1:8100`；`/dashboard`、`/payment/app-push`、`/sso` 等直接访问和刷新均返回页面。
- 未登录访问带查询条件的深链 `/payment/payments?status=succeeded&page=2` 会进入登录页，登录后回到原页面并保留查询条件。
- 平台后台 `/api`、`/api/v1/missing`、缺失的静态文件、路径穿越请求均返回 JSON 404；`/docs` 仍为接口文档，`HEAD /` 返回 200。
- 删除平台前端 `dist` 后运行 `bin/platform-admin.cmd build` 完成构建，再通过该脚本的 `start` 启动 `8100` 单端口服务。
- 商户后台由 `8000` 同时提供页面和 API：`/`、`/console`、`/docs/legacy-api` 和 `/api` 均同源；`/api` 和缺失静态资源返回 404，不再被 SPA 回退吞掉；商户 favicon 生效，`HEAD` 返回 200。`5173`、`5174` 不启动也可正常使用。

## 测试与清理

- 商户后端 SQLite：`28 passed, 2 skipped`；MySQL 5.7.36：`30 passed`。
- 平台后台独立测试：`5 passed`，覆盖独立登录、业务 API 鉴权、商户状态变更、从商户门户带凭据到平台后台、伪造凭据被拒绝、通知投递数据包、AppPush 协议管理员隔离，以及 8100 单端口的静态资源、SPA 回退和 API 路由隔离。
- 商户前端和平台后台前端 `vue-tsc`、生产构建通过。
- 已删除此前验收留下的“浏览器验收测试商户”及其成员关系；商户库旧的 `admin@weimapay.local` 仅作为门户入口标记，没有任何商户后端平台权限。

## 截图

- [商户门户里的平台管理入口](preview/platform-admin-merchant-portal-entry.png)
- [通过入口自动登录后的独立平台后台](preview/platform-admin-via-portal-entry.png)
- [平台后台运营总览](preview/platform-admin-framework-dashboard.png)
- [平台后台二维码资产](preview/platform-admin-framework-qrcodes.png)
- [平台后台数据统计](preview/platform-admin-framework-statistics.png)
