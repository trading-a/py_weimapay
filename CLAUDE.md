# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

微码支付是一个中文支付平台，拆分为多个独立部署进程：支付网关（`backend/app/gateway`，端口 8001）、商户门户/工作台（`backend/app/management`，端口 8000，托管 `frontend/` 构建产物）、独立的平台运营后台（`platform_admin/`，端口 8100，托管 `platform_admin/frontend/` 构建产物）、网关后台任务 worker（`python -m app.cli worker`），以及可选的 OCR 服务（`ocr_service/`，端口 8890）。文档包括 `README.md`（详细的中文运维说明）、`docs/architecture.md`、`docs/api.md`（对外商户接口文档，唯一来源）、`platform_admin/README.md` 和 `platform_admin/docs/app-push-protocol.md`（仅平台管理员可见的 AppPush 协议）。

关键产品约束：

- 金额一律用整数分；时间统一为 UTC 并截断到秒（MySQL 5.7 的 DATETIME 会舍入小数秒）。
- 支付确认**只**接受经签名、时间戳校验的 `/appPush` 上报或已验签的正式渠道适配器；商户控制台补单是受控例外：仅当前商户归属账号可发起，同步向订单 `notifyUrl` 发送支付成功通知，只有商户返回 HTTP 2xx 且正文去空白后为 `success` 才把支付单置为成功，并写入 `pay_manual_completions` 与审计。OCR、截图、二维码内容永远不会改变支付状态。
- 当前没有接入任何正式收单渠道：`test` provider 仅用于本地联调；`personal_qr` 是兼容模式（个人收款码 + 监控端 APK 确认）。生产收款由 `WM_PRODUCTION_PAYMENTS_ENABLED` 控制，但开关不会把测试渠道变成正式渠道。
- `docs/api.md` 是唯一的商户接口文档；后端通过 `/api/integration-docs` 白名单读取并提供给 Vue 渲染。不要在前端代码里复制接口字段或示例。完整的 AppPush 签名协议只在平台后台向管理员开放。

## 常用命令

Python 使用仓库内 `.venv`（Python 3.12）；Node 20+。Windows 下用 `.venv\Scripts\python.exe`，Linux 下用 `.venv/bin/python`。

```powershell
# 安装依赖
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -r .\platform_admin\backend\requirements.txt
# 前端分别在 frontend/ 和 platform_admin/frontend/ 执行 npm install

# 构建前端（启动 management / platform-admin 前必须完成）
.\bin\management.cmd build
.\bin\platform-admin.cmd build
# Linux 对应 ./bin/management.sh build、./bin/platform-admin.sh build

# 数据库迁移（对 control 和 gateway 两套 Alembic 配置执行 upgrade head）
.\bin\migrate.cmd

# 开发种子数据（生产环境拒绝执行）
cd .\backend; ..\.venv\Scripts\python.exe -m app.cli seed-dev

# 平台后台首次初始化（创建 pa_* 库、菜单、内置参数、管理员账号）
.\bin\platform-admin.cmd init

# 服务控制（start/stop/restart/status/logs [-n N] [-f]，支持 --json）
.\bin\gateway.cmd start
.\bin\management.cmd start
.\bin\worker.cmd start
.\bin\platform-admin.cmd start
.\bin\ocr.cmd start            # 可选
.\bin\all.cmd start            # 全部服务，停止时按相反顺序
# Linux 对应 ./bin/*.sh；共用实现为 bin/_servicectl.py
```

注意：`bin/*.cmd` 文件只能写纯 ASCII 注释——`cmd.exe` 按控制台代码页（中文 Windows 为 CP936）解析批处理文件，UTF-8 中文会被误读甚至导致脚本循环报错。`.gitattributes` 规定 `*.cmd` 用 CRLF、`*.sh` 用 LF。

### 测试

```powershell
# 后端测试（默认 SQLite：backend/data/pytest_weimapay.db，每次运行前删除）
cd .\backend
..\.venv\Scripts\python.exe -m pytest -q
# 单个测试
..\.venv\Scripts\python.exe -m pytest tests/test_interface.py::test_name -q
# MySQL/PostgreSQL：库名必须以 _test 结尾（测试会清空该库表）
$env:WM_TEST_DATABASE_URL = 'mysql+pymysql://user:password@127.0.0.1:3306/py_weimapay_test?charset=utf8mb4'
..\.venv\Scripts\python.exe -m pytest -q

# 平台后台测试（自带 pytest.ini、pythonpath=.，需在其 backend 目录下运行）
cd .\platform_admin\backend
..\..\.venv\Scripts\python.exe -m pytest -q

# 运维控制器测试（仓库根目录运行）
.\.venv\Scripts\python.exe -m pytest tests -q

# 完整端到端模拟（独立端口和数据库，启动真实子进程）
$env:WM_E2E_DATABASE_URL = 'sqlite:///./data/e2e_simulation.db'
.\.venv\Scripts\python.exe .\scripts\e2e_simulation.py

# 前端类型检查 / 构建
cd .\frontend; npm run typecheck; npm run build
cd .\platform_admin\frontend; npm run typecheck; npm run build   # build 会先执行 vue-tsc
```

`backend/tests/conftest.py` 和 `platform_admin/backend/tests/conftest.py` 的 fixture 会按 SQLAlchemy 元数据直接 drop/create 全部表并设置 `WM_ENV=test`，**不会运行 Alembic**。因此任何表结构变更都需要同时修改模型并新增 Alembic 迁移。

## 架构

### 数据归属与服务边界

`backend/app/models/__init__.py` 中的两个 SQLAlchemy 元数据基类在同一个业务库中管理两类表：

- `ctl_*`（`ControlBase`）：账号、会话、商户（`owner_user_id` 为唯一归属用户）、应用、已发布配置、渠道、审计、会话、二维码资产、系统参数。归管理端/平台后台所有。由 `backend/alembic-control.ini`（`migrations/control`，版本表 `ctl_alembic_version`）迁移。
- `pay_*`（`GatewayBase`）：支付单、渠道尝试、退款、渠道事件、通知任务/投递记录、AppPush 日志。归网关所有。由 `backend/alembic-gateway.ini`（`migrations/gateway`，版本表 `gw_alembic_version`）迁移。

由此带来的规则：

- 网关不导入管理端代码，也不调用管理进程。它只从当前 `ctl_app_publications` 快照读取应用/商户配置（应用、渠道、商户状态变化时重新发布），从不读取草稿或账号。
- 管理端和平台后台直接读报表表，但写支付事实只能通过网关私有接口（`/internal/v1/*`，使用 `WM_SERVICE_TOKEN` 鉴权，生产环境只接受回环地址），调用封装在 `app/services/internal_client.py`。
- 没有跨服务外键；两套迁移互不依赖。管理端在网关表不存在时仍可提供登录、开户等不依赖网关数据的功能。
- 平台后台有独立的员工/RBAC/菜单/日志库（`pa_*` 表，默认 `platform_admin/backend/data/platform_admin.db`，自己的 Alembic 位于 `platform_admin/backend/alembic`），与业务库分离，使用自己的 JWT。

### 支付一致性与后台任务

核心逻辑在 `backend/app/services/payments.py`、`notifications.py`、`providers.py`、`control.py`。修改时需保持以下模式：

- 下单幂等依赖唯一约束 `(app_id, merchant_order_no)`。
- 同一支付同时只能有一个可能扣款的尝试：`start_attempt` 用 `active_attempt_id IS NULL AND status='pending' AND version=?` 条件更新占位。
- 确认成功时校验金额/币种，并使用带版本的条件更新；只有成功占位者写入佣金快照（`commission_amount`）、从商户预付款账户扣佣并在同一事务中创建通知任务。佣金按创建订单时的商户费率快照和下单金额计算；退款成功后按累计退款比例退回佣金。
- 退款按 `success_amount - refunded_amount - refund_pending_amount >= amount` 原子占用额度；从占用转为已退/释放同样是条件更新。
- 超时或渠道结果不明保持在处理中；只有可核验的迟到成功才能把 `expired` 改为 `succeeded`。
- 商户预付款账户由 `pay_merchant_wallets` 和 `pay_wallet_ledger` 保存。充值单（`Payment.business_type='recharge'`，`beneficiary_merchant_id` 指向目标商户）支付成功时由网关在 `confirm_payment` 同一事务内入账；管理员手工充值、手工赠送和初始赠送由平台后台直接通过 `app/services/wallets.py` 写入，这是 `pay_*` 写入方规则的唯一例外。充值单不通知商户、不能退款、可由收款商户补单，补单走 `confirm_payment`，流水幂等键保证只入账一次。平台全局统计排除充值单。
- 后台任务使用事务发件箱（`pay_notification_jobs`）和租约令牌 + 条件 `UPDATE` 认领，不用 `SKIP LOCKED`；投递语义是至少一次。通知只有在 HTTP 2xx 且正文去空白后等于 `success` 才算送达。
- 尽量使用可移植的 SQLAlchemy 写法：不使用数据库枚举、CHECK、JSONB/JSON 查询、窗口函数、CTE、`SKIP LOCKED`、`RETURNING`。SQLite、MySQL 5.7+、PostgreSQL 都必须可用。
- `app/services/providers.py`（`PROVIDERS`、`TestProvider`）是渠道适配边界。正式渠道适配器必须实现创建/查询/取消/退款/验签，不能用个人账户 Cookie、截图、OCR 或客户端上报作为确认依据。

### 认证、权限与 SSO

- 商户端（`backend/app/management`）：服务端会话存于 `ctl_sessions`，HttpOnly Cookie，每个会话有独立 CSRF token，写操作通过 `X-CSRF-Token` 校验；bcrypt 密码。一个账号可拥有多个商户，每个商户只有 `owner_user_id` 一个归属用户；处于自己拥有的商户时即拥有该商户全部功能，不再有商户角色或权限码。所有查询按当前商户隔离。商户端绝不授予平台权限。
- 平台后台（`platform_admin/backend`）：`admin_framework/` 提供员工登录、JWT、RBAC、菜单、操作日志。业务接口在 `business_api/router.py`（前缀 `/api/v1/payment-admin`）、`system_configs.py` 和 `handoff.py`，按 `payment:*`、`system:config:*` 权限码鉴权，权限码定义在 `scripts/seed_payment_menus.py`。
- 门户 → 平台后台入口使用 60 秒 HMAC 短时凭据（`WM_PLATFORM_HANDOFF_SECRET`），在 `/sso` 换取平台后台 JWT；`sub` 必须匹配平台员工用户名。
- 系统开关存于 `ctl_system_configs`（`app/services/system_configs.py`，由平台后台增删改查）。内置 `merchant.registration.enabled` 和 `app.creation.enabled` 实时读取、无缓存；内置参数不可删除或修改参数键/类型。
- 密钥使用从 `WM_MASTER_KEY` 派生的 AES-GCM 加密（`app/core/crypto.py`）；审计记录不保存密钥内容。

### 前端结构

- `frontend/`（商户端）：Vue 3 + TS + Element Plus + Pinia，构建到 `frontend/dist`，由管理进程在 8000 同端口托管。开发服务 5173 将 `/api` 和 `/download/` 代理到 8000。路由 meta 只声明 `meta.appScope`；页面可用 `AppScopePicker`，并通过 `stores/appScope.ts` 在各页保留选中的 `?app=<应用公开ID>`。
- `platform_admin/frontend/`：独立的员工前端，构建到自己的 `dist`，由 8100 托管；开发服务 5174 将 `/api` 代理到 8100。`src/views/payment/*` 是支付运营页面；`src/views/sso/index.vue` 处理 handoff。
- 两个前端都由 `app/core/frontend_host.py`（`mount_spa_frontend`）托管；`start` 不会自动构建，改完前端必须重新 build。

### 二维码资产与 OCR

- `ctl_qrcodes` 每行必须且只归属一个商户应用（图片经重新编码为 PNG 存入数据库，只能通过需登录的接口读取）。历史未归属记录由迁移/CLI `python -m app.cli assign-unowned-qrcodes` 处理。
- 识别通过可选的 `ocr_service/`（`WM_OCR_SERVICE_URL`）完成；OCR 不可用时必须优雅降级，且永远不影响支付状态。
- `personal_qr` 收银台从发布快照中读取启用的二维码内容；支付单永久保存二维码 ID/名称/金额模式/渠道快照，供按二维码统计（统计始终从 `pay_*` 事实表聚合，不维护缓存汇总）。

## 约定与注意事项

- `backend/app/cli.py` 子命令：`init-db`、`worker`、`worker-once`、`seed-dev`、`backfill-default-apps [--apply]`、`assign-unowned-qrcodes --map QR=APP [--apply]`（默认预览，加 `--apply` 才写入）。
- 配置来自 `backend/.env`（以及 `platform_admin/backend/.env`，本地从 backend 复制），环境变量前缀为 `WM_*`（`app/core/config.py`）；生产启动校验会拒绝默认开发值并要求 HTTPS/安全 Cookie，除非显式设置 `WM_ALLOW_INSECURE_HTTP`。
- 全新开发库初始化顺序：先 `bin/migrate`，再 `seed-dev`；平台员工库运行 `bin/platform-admin init`（同时幂等同步菜单和内置系统参数）。
- `WM_DOCS_DIR` / `WM_DOWNLOADS_DIR` 默认指向仓库 `docs/` 和 `downloads/`；`downloads/` 中的 `budpay.apk`、`屏幕永亮.apk` 必须保持字节不变，`demo.zip` 由 `examples/php-demo/` 通过 `scripts/build_demo_zip.py` 构建（下载中心展示校验和）。
- 平台后台的 `py-admin-framework` 已刻意删除公告/客户示例、部门管理、字典管理、数据权限范围等模块，不要重新引入。业务权限只按 RBAC 权限码判断。
- 本仓库提交信息使用中文（例如 `fix: 修复 ...`）。
