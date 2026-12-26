# 微码支付平台运营后台

基于 `py-admin-framework` 拆出的独立平台员工后台。它和商户工作台是两个独立后台：

| 项目 | 商户工作台 | 平台运营后台 |
|---|---|---|
| 后端 | `backend/`，默认 8000 | `platform_admin/backend/`，默认 8100，同时提供页面和 API |
| 前端 | `frontend/`，默认 8000 同端口托管 | `platform_admin/frontend/`，构建后由 8100 同端口托管；5174 仅用于开发热更新 |
| 认证 | 商户账号 Cookie + 会话 | 独立平台员工账号 JWT + RBAC |
| 数据 | 仅当前商户 | 全平台、按权限操作 |

平台后台使用平台员工自己的账号库（框架表 `pa_*`，默认 `backend/data/platform_admin.db`）；业务读写使用与商户后端相同的支付数据库（`WM_DATABASE_URL`）。两个数据库互不共享会话。

## 已迁移的平台功能

- 运营总览：始终全平台的收款、退款、费用、商户概况、待审核商户和最近支付单；最近支付单展示所属应用并支持下钻。
- 商户审核：平台审核通过、暂停、重新启用；通过时若无任何应用，自动创建普通应用“默认收款应用”，重复或并发审批不重复创建。
- 商户用户：按关键字、账号状态、商户筛选拥有商户的门户账号，查看其拥有的商户与最近登录；有 `payment:merchant_user:password` 权限时可把密码修改为指定值，或重置为由服务端随机生成、只在当次结果中展示一次的 20 位密码；可停用/启用商户门户账号。修改或重置密码会立即吊销该用户的现有门户会话，不修改商户归属或账号状态，也不影响独立的平台员工账号。停用即吊销现有会话；以上操作都不会改变商户归属。
- 商户密码权限：`payment:merchant_user:password` 与停用/启用权限 `payment:merchant_user:manage` 分离。已有部署升级后运行一次平台后台初始化（`bin/platform-admin.cmd init`，Linux 用 `bin/platform-admin.sh init`）同步菜单和“修改/重置商户用户密码”按钮；超级管理员自动获得，其他角色需在角色管理中显式授权。
- 支付渠道：查看测试渠道，停用/启用并重新发布应用配置。
- 应用概览：跨商户只读查看接入号、渠道、费率；不显示或管理密钥。
- 支付订单：跨商户搜索、状态/渠道/日期筛选、查看尝试/退款/通知，平台发起退款。
- 经营数据范围：数据统计、支付订单、退款记录、通知、AppPush 和二维码资产共用以“商户 → 应用”为顺序的筛选；默认全平台，商户/应用只缩小本页列表与汇总。商户审核、渠道、应用概览等管理页不受筛选影响。
- 二维码资产：每张码只归属一个本商户应用，筛选按应用精确匹配；新建时必须选择应用，跨商户归属会被拒绝，调整应用归属需确认并记审计。没有应用归属的码由迁移按上述规则补齐。
- 退款记录、异步通知监控（任务状态、每次实际 HTTP 投递的请求头/请求体、响应码/响应体、耗时、成功确认标准、重发）、数据统计、业务审计（可按商户/应用筛选并显示应用归属）。
- AppPush 监控：查看移动 App `/appPush` 上报是否到达、验签/时间戳/订单匹配结果、请求响应原始数据包、命中的支付单和后续商户通知投递结果。每一次请求都会留痕，包括失败请求。
- AppPush 协议说明：原型接口、鉴权签名、时间戳窗口、订单匹配和响应规则只在平台后台 `支付运营 → AppPush 协议说明` 页面提供；接口要求平台员工 JWT 并具备 `payment:app_push:docs` 权限。公开接口文档只说明监控端作用、控制台配置和业务流程，不列出完整签名协议。
- 商户账户与充值设置：`支付运营 → 商户账户` 查看各商户预付款余额和变动记录，并可按权限执行管理员手工充值（可填外部凭证号）或手工赠送（原因必填），两者只增加余额。`支付运营 → 充值设置` 选择在线充值的收款商户和应用，配置启用开关、预设金额、是否允许自定义金额及上下限；保存时校验商户和应用已启用并重新发布收款应用。迁移会预置“平台充值收款商户”，可在“商户用户”中重置其密码后登录商户控制台上传收款二维码。
- 参数设置：系统管理下的通用键值参数表（存于支付业务库 `ctl_system_configs`），支持按名称/参数键搜索、分组筛选及新增、修改、删除，值类型支持 `string/int/bool/json`，使用 `system:config:list/add/edit/delete` 权限。内置参数不可删除、不可改参数键和类型；修改值和说明会立即生效，所有变更写业务审计与操作日志。比固定开关字段更便于后续增加系统级参数。
- 内置业务开关：`merchant.registration.enabled`（允许注册新商户）与 `app.creation.enabled`（允许创建新应用）默认均为 `true`。关闭新商户注册后，公开注册携带商户名称及控制台 `POST /api/console/merchants` 返回 403 `MERCHANT_REGISTRATION_DISABLED`（“平台暂未开放新商户注册”），不带商户名称的纯账号注册和已有商户不受影响；关闭新应用创建后，商户自主 `POST /api/console/apps` 返回 403 `APP_CREATION_DISABLED`（“平台暂未开放创建新应用”），已有应用配置/密钥轮换与平台审核自动创建默认应用不受影响。平台初始化会幂等补种内置参数并保留已修改的值，其余业务参数可在参数设置页直接维护。
- 框架自带的平台员工、角色、菜单、操作日志和登录日志、个人中心。
- 已从平台后台**彻底删除**框架示例模块（公告管理、客户管理）、部门管理、数据权限范围控制（角色 `data_scope`、部门数据范围、`role_dept`、自定义数据部门）、字典管理、示例仪表盘及其 API/服务/模型/菜单/前端页面；参数配置已替换为上述存于支付业务库的通用系统参数实现。支付接口只按 RBAC 权限码判断，不做任何部门或数据范围过滤。

商户后端已经移除平台菜单、平台前端页面，并在认证层忽略历史 `platform_role` 授予的平台权限。

AppPush 关键链路为：移动端监控 `POST /appPush` → 平台验签并记录 `pay_app_push_logs` → 匹配待支付单 → 确认支付 → 创建商户异步通知任务 → worker 投递并记录 `pay_notification_attempts`。管理员可在 AppPush 详情直接看到命中的支付单和后续通知状态，在“异步通知监控”查看每次商户 HTTP 请求/响应包。

## 启动

平台后台的业务连接配置在 `platform_admin/backend/.env`。本地可直接从商户后端复制，以访问同一个业务库、网关和 OCR：

```powershell
Copy-Item .\backend\.env .\platform_admin\backend\.env
```

安装依赖（框架额外需要 PyJWT，已包含在根 `requirements` 安装说明中）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\platform_admin\backend\requirements.txt
cd .\platform_admin\frontend
npm install
cd ..\..
```

初始化平台员工库、菜单和平台管理员账号：

```powershell
.\bin\platform-admin.cmd init
```

Linux 使用 `./bin/platform-admin.sh init`。本次清理删除了 `pa_dept`、`pa_role_dept`、`pa_demo_*`、`pa_dict_*`、`pa_sys_config` 等表和 `pa_role.data_scope`、`pa_user.dept_id` 字段，平台员工库使用新的精简初始迁移。已有的 `data/platform_admin.db` 不要复用；本地已重建，其他环境请在确认没有需保留的平台员工数据后删除旧库并重新运行 `bin/platform-admin.cmd init`（Linux 用 `bin/platform-admin.sh`）。

默认开发账号：`admin@weimapay.local` / `Admin@123456`。生产必须通过 `PLATFORM_ADMIN_PASSWORD` 设置高强度密码，并修改 `ADMIN_JWT_SECRET`、`ADMIN_APP_SECRET`。

已有环境增加系统参数功能时，先执行 `.\bin\migrate.cmd`（Linux 用 `./bin/migrate.sh`）升级支付业务库的控制库迁移，再执行一次平台后台初始化以补种内置参数并同步“参数设置”菜单；种子脚本不会覆盖管理员已经修改的参数值。

构建一次平台前端，之后由 `8100` 同时提供页面和 API：

```powershell
.\bin\platform-admin.cmd build
.\bin\platform-admin.cmd start   # 页面和 API：http://127.0.0.1:8100
```

Linux 使用 `./bin/platform-admin.sh build` 和 `./bin/platform-admin.sh start`。`start` 不会隐式构建前端，缺少 `dist/index.html` 时会提示先执行 `build`。平台后台直接访问 <http://127.0.0.1:8100>，接口文档在 `http://127.0.0.1:8100/docs`（开发环境）。需要前端热更新时可在 `platform_admin/frontend` 手动运行 `npm run dev`（5174）；普通开发和部署不需要它。生产也可由 Nginx 托管构建产物并反向代理 `/api` 到 8100，但不再需要额外前端端口。所有启停、日志和状态命令见根 [README](../README.md) 的“运维脚本”一节。

## 平台管理员入口

平台管理员仍然可以在商户门户使用账号登录；商户后端只把该账号识别为“平台管理入口”（`platform_admin_entry`），不给它任何平台管理权限，也不把平台菜单放进商户工作台。侧栏会多一个“平台管理”入口。

点击入口时，商户后端校验登录会话并签发 **60 秒 HMAC 短时凭据**，跳转到独立后台的 `/sso` 页面，由平台后台校验凭据并换取自己的 JWT。凭据的 `sub` 必须匹配平台库中的员工用户名，所以仅修改商户后端 `platform_role` 不能获得平台权限。

- 平台管理员入口账号（商户门户）：`admin@weimapay.local` / `Admin@123456`。
- 平台员工库账号（独立后台直接登录或 SSO）：同一邮箱和密码；部署时必须修改。
- 相关环境变量：`WM_PLATFORM_ADMIN_URL`（默认 `http://127.0.0.1:8100`，即平台后台页面与 API 的同端口地址）和 `WM_PLATFORM_HANDOFF_SECRET`；平台后台和商户后台需要配置相同的 handoff secret。生产环境必须使用随机值。

## 边界

- 平台管理员不能以平台角色进入商户应用管理或商户设置；应用凭据与商户资料由对应商户的归属账号维护。平台后台“商户用户”只查看商户归属与账号状态，并可按权限停用/启用商户门户账号、修改或重置其商户门户密码；不能在此修改商户归属，也不能修改独立平台员工账号的密码。
- 商户归属账号不会获得平台菜单或平台权限。
- 平台后台操作会同时写入框架操作日志和业务审计（`actor_type=platform_admin`）。
