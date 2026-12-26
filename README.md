# 微码支付：独立支付网关、商户工作台与平台运营后台

这是一个基于 FastAPI、SQLAlchemy 2 和 Vue 3 重写的支付平台。它把**支付网关**、**商户工作台**和**平台运营后台**分开部署，对外提供一套支付接口：`/pay/createOrder`、`/pay/getOrder`、`/pay/payInfo`、`/pay/getPayUrl`、`/appPush`、`/appHeart`。

当前版本是可运行、可测试的完整纵切，包含真实的数据库事务、退款约束、托管收银台、签名回调、商户门户/工作台、基于 `py-admin-framework` 的独立平台运营后台，以及基于 `budpay.apk` 到账上报的支付确认链路。**尚未接入任何正式收单渠道**：仓库内置的 `test` 渠道只用于联调，不产生真实扣款；平台管理员可将渠道切换为 `personal_qr`（商户上传个人收款码 + 监控端 AppPush 确认），用于旧平台兼容的扫码收款模式，不等同于持牌收单。生产收款默认关闭，不能把本地测试通过当作已经具备对外收款资质。

## 已实现

- **独立的部署与职责边界**
  - `app.gateway.main`：支付接口、移动 App 收款上报 `/appPush`、托管收银台、渠道适配层和私有服务接口。
  - `app.cli worker`：网关的到期处理、通知投递和重发。它和 API 用同一份代码、分别启动，不依赖管理服务。
  - `app.management.main`：商户门户、商户认证和商户工作台 API；不含平台管理页面或平台权限。
  - `platform_admin/backend`：独立平台运营后台（`py-admin-framework` 底座 + 支付平台业务接口），默认 8100 同时提供页面和 API；有自己的平台员工账号库和 JWT。
  - `platform_admin/frontend`：独立平台员工前端，构建后由平台后台 8100 同端口托管；5174 仅用于开发热更新。它和商户工作台不共用布局、菜单或会话。
  - 管理通过数据库读取网关统计，不调用网关发布页面；退款和重发通知才调用只开放给内网的网关接口。网关从不反向调用管理。
- **商户门户与商户工作台**：官网、注册登录和 `/console` 只服务商户。平台审核、渠道管理、跨商户订单和平台审计不在商户工作台展示，也不能通过商户后端调用。商户可以在多个自己拥有的商户工作空间之间切换。每个登录用户都可以进入“账号设置”（`/console/account`）修改自己的姓名、登录邮箱（需验证当前密码）和密码（需验证当前密码，修改后其他设备会话立即退出）；商户资料仍在“商户设置”维护。平台管理入口账号的登录邮箱与平台员工账号绑定，不能在商户门户修改。
- **平台运营后台**：基于 `py-admin-framework` 单独开发，使用平台员工账号、独立 RBAC/菜单/JWT 和操作日志；包含运营总览、商户审核、商户用户、渠道管理、跨商户只读应用概览、全平台订单/退款、异步通知监控、AppPush 监控、二维码资产、数据统计、业务审计和系统参数设置。平台总览和商户审核待办始终为全平台；经营数据页使用“商户 → 应用”筛选，列表与对应汇总范围一致，筛选不影响管理页和权限。商户用户即拥有商户的门户账号，可按商户/状态查看其拥有的商户，并可按 `payment:merchant_user:password` 权限修改或重置其商户门户登录密码，或按停用/启用权限管理账号状态；修改或重置密码会立即退出该账号的全部商户门户会话，重置时随机生成 20 位密码且只在当次结果中显示一次，不修改商户归属、账号状态或独立平台员工账号。框架自带的公告/客户示例、部门管理、数据权限范围控制、字典管理和示例仪表盘已彻底删除；系统参数设置以通用业务参数表形式保留，框架其余部分只保留员工、角色、菜单和系统日志；支付业务只按 RBAC 权限码判断。
- **系统参数与业务开关**：平台后台“系统管理 → 参数设置”维护存于支付业务库的通用键值参数（`ctl_system_configs`），支持 `string/int/bool/json`，内置参数不可删除或改键/类型。两个内置布尔开关默认开启：`merchant.registration.enabled`（允许注册新商户）关闭后，带商户名称的公开注册和登录后新建商户返回 403 `MERCHANT_REGISTRATION_DISABLED` 与“平台暂未开放新商户注册”，纯账号注册和已有商户不受影响；`app.creation.enabled`（允许创建新应用）关闭后，商户自主新建应用返回 403 `APP_CREATION_DISABLED` 与“平台暂未开放创建新应用”，已有应用查看/编辑/密钥轮换和平台审核自动创建默认应用不受影响。开关修改后立即生效，没有缓存。
- **商户预付款账户与在线充值**：每个商户有一个预付款账户（`pay_merchant_wallets`）和只追加的变动记录（`pay_wallet_ledger`），记录在线充值、管理员充值、管理员赠送和系统赠送。平台后台“充值设置”选择一个普通商户及其应用作为充值收款方，并配置预设金额、自定义金额开关和上下限；该收款商户照常登录管理二维码和查看收款。充值单支付成功后按实际支付金额给目标商户入账，不通知商户、不计入平台全局经营统计，不能通过系统退款但可以由收款商户补单，补单只入账一次。迁移会预置“平台充值收款商户”，在线充值默认关闭；管理员在平台后台重置该账号密码后登录上传二维码，再在“充值设置”启用。新商户首次审核通过时按系统参数 `wallet.initial_gift_amount`（默认 10 元）发放一次初始赠送。在线充值不可用时，初始赠送、管理员手工充值和手工赠送仍可使用。
- **平台管理入口**：平台管理员仍可在商户门户登录，商户侧栏会多一个“平台管理”入口；商户后端只返回入口标记，不给它任何平台权限。点击入口通过 60 秒 HMAC 短时凭据跳到独立平台后台（`/sso`），换取平台后台自己的 JWT。普通商户账号没有该入口。
- **最简商户运营**：名称、联系人、电话、备注和待审核/已启用/已暂停状态；不维护部门、证件附件、合同和多级审批。渠道要求的实名认证在渠道侧完成。
- **应用级接入**：每个商户可以创建多个应用；应用独立拥有接入号 `mid`、通信密钥、默认回调地址、回调域名白名单、查询来源 IP 限制、渠道和费率。
- **审批与默认应用**：平台审核通过商户时，如果该商户尚无任何应用，系统在同一事务中自动创建一个普通应用“默认收款应用”，使用普通新建应用的默认渠道、费率和超时配置，生成完整密钥和发布配置。它可改名、停用和正常配置；已有任何应用（含停用或改名应用）时不补建，重复或并发审批不会重复创建。历史已启用但无应用的商户通过 `python -m app.cli backfill-default-apps` 先预览、再用 `--apply` 幂等补建。
- **多应用经营视角**：商户在经营概览、数据统计、支付订单、二维码管理、退款记录、通知记录和 AppPush 监控共用“全部应用 / 指定应用”视角，选择跨页保留并写入 `?app=应用公开 ID`；切换商户或退出后重置。平台经营页按商户再按应用下钻，无筛选时为全平台。
- **二维码管理**：商户可以上传/替换二维码图片，维护名称、渠道、固定/不限金额、内容、备注和启停状态；每张二维码必须且只归属一个应用，应用视角只展示该应用的码。上传时自动解析二维码内容，并用迁移过来的 CnOCR 辅助识别文字，支持重新识别。图片经过校验并重新编码后存入数据库，按商户隔离。
- **数据统计**：商户工作台展示当前商户及所选应用；平台后台展示全平台，支持按渠道、商户和应用筛选，均支持 7/14/30/90 天、收退款趋势、渠道贡献、状态分布和贡献榜。商户端另有“收款二维码表现”：按支付单二维码归属汇总成功收款、退款、净额、客单价、占比和每日趋势，支持搜索/排序、详情抽屉与支付订单下钻；未关联二维码的支付单独对账，并列出本期未收款的有效码。
- **网站接口文档**：公开的“接口文档”页面直接读取仓库中的 `docs/api.md` 并用 Markdown 渲染，带目录、代码块和 Markdown 下载。门户、控制台侧栏和应用管理页都有入口；接口示例只维护在 Markdown 里，网站不再复制一份。接口文档说明 `budpay.apk` 的作用、监控端配置方式和完整到账流程。
- **下载中心与监控端配置**：公开的 `/downloads` 页面提供 `budpay.apk`、`demo.zip`、`屏幕永亮.apk`，并展示版本、大小和 SHA-256。两个 APK 保持原始字节不变；`demo.zip` 由 `examples/php-demo/` 构建并随接口维护。商户归属账号可在应用管理中打开“密钥管理”随时查看接入号和通信密钥、轮换密钥，也可打开“监控端配置”查看并复制监控端的配置二维码和 `网关主机/通信密钥/接入号` 字符串；查看与轮换记录审计，不修改文件。
- **支付接口**：`/pay/createOrder`、`/pay/getOrder`、`/pay/payInfo`、`/pay/getPayUrl`，使用签名、固定响应字段和 GET 回调；`/appPush` 接收监控端到账上报并确认支付。
- **支付事实**：整数分金额、订单幂等、渠道尝试、超时保持待核对、迟到成功纠正、退款额度、失败/处理中状态和每笔费用快照。前台跳回不被当作付款成功。
- **后台任务**：事务发件箱、可过期租约的任务认领、带签名的重试；通知回调 HTTP 2xx 且去空白后正文为 `success` 才确认送达。
- **通知重发与 state=2**：支付单详情的“商户通知”和“通知记录”页可对 `failed` / `delivered` 任务重发；重发会清理旧送达时间、HTTP 结果并重新排入队列，不改变已收款事实。接口 `state=2` 表示已确认收款但通知尚未确认，应重发通知而不是补单。
- **商户端补单**：商户归属账号可在支付单详情对未终态或已过期的订单发起补单；系统同步向订单 `notifyUrl` 发送带签名成功通知，只有商户返回 HTTP 2xx 且正文去空白后为 `success` 才确认支付并把本次通知记录为已送达，通知失败保持原状态。补单原因必填、凭证号可选，每次尝试写入 `pay_manual_completions`，成功补单写业务审计。
- **多数据库**：SQLAlchemy + Alembic，支持 SQLite、MySQL 5.7+、PostgreSQL；业务条件更新、唯一约束和数据库任务租约不依赖 MySQL 专属锁语法。
- **AppPush 关键链路监控**：接收移动收款监控端的 `/appPush` 上报，按 `id/t/type/price/sign` 验签和时间戳校验后匹配进行中的支付单，确认支付并触发商户异步通知。时间戳同时接受 10 位秒和 APK 的 13 位毫秒，验签始终使用原始 `t` 字符串。平台后台记录每一次请求（包括验签失败、时间戳过期、无可支付订单、成功确认和异常）的完整请求/响应包、命中支付单和后续通知；异步通知每次真实 HTTP 投递也保存请求头、请求体、响应状态/响应体、耗时和确认结果。商户工作台的“AppPush 监控”按当前商户和统一应用视角隔离记录，可按处理结果和关键字筛选；无归属应用的请求只在“全部应用”展示并标记为“未识别应用”。公开接口文档只介绍监控端作用和流程，AppPush 完整签名与内部协议仍只在平台运营后台向管理员开放。
- **安全基线**：服务端会话 Cookie、CSRF、bcrypt 密码、AES-GCM 凭据加密、回调域名限制、内网回调拦截（生产）、操作审计。通信密钥可由商户归属账号在“密钥管理”中按需查看和轮换，查看与轮换动作写审计但不记录密钥；应用列表和普通接口仍不直接返回密钥。`/appPush` 使用通信密钥签名、时间戳窗口和单次匹配规则，详细协议仅管理员可见；`/appHeart` 只做验签与连通性响应，不参与支付确认。

## 当前边界与上线前事项

- 正式上线前必须选定**有合法收单资质**的渠道，按 `docs/architecture.md` 的适配器边界实现正式渠道，并完成其沙箱认证。`production_payments_enabled` 只是一个开关，不会把测试渠道变成正式渠道。平台不代收、不清分、不经营钱包余额或提现。
- 二维码管理是资产登记和识别辅助，**不是到账确认依据**：不会根据 OCR 识别出的“付款成功截图”、二维码文本或人工标记自动把支付单改成成功。自动确认只接受经通信密钥签名和时间戳校验的 `/appPush` 收款监控上报；商户控制台补单是受控例外，必须由当前商户归属账号发起且同步通知商户服务器返回 `success` 后才置为成功。
- 到账依赖挂机手机：`budpay.apk`、`屏幕永亮.apk` 原样放在下载中心，不重新打包；`demo.zip` 由 `examples/php-demo/` 构建，作为 PHP 接入参考；`/appPush` 同时接受 10 位秒和 13 位毫秒时间戳，`/appHeart` 只做验签与连通性响应。`successOrder` 不开放，补单走商户控制台的受控接口；公开文档说明监控端作用、配置和流程，完整 AppPush 签名协议仅管理员可见。
- 通知回调使用 HTTP 和 MD5 签名，`getOrder` 没有签名；生产环境要求为接入配置来源 IP（空列表会在生产拒绝查询），并应在边界限制访问频率。
- 本项目不导入外部数据库。开发数据由 `seed-dev` 生成。
- 当前没有接入邮件/短信发送，所以注册是直接生效的；修改登录邮箱只校验当前密码，不发送验证邮件，也不会自动通知邮箱。平台管理员代改或重置商户密码同样不发送通知，重置出的随机密码只在平台后台当次展示，关闭后不能再次查询，只能重新重置；也不会强制商户下次登录改密。平台员工二次验证、细粒度应用级限流和真实渠道对账还没有实现。这些是面向公网正式运营前需要补齐的部分，不能以测试环境默认配置直接上线。
- PostgreSQL 已完成模型和 SQL 编译检查，当前工作区没有 PostgreSQL 服务，因此未做本机运行集成测试。

## 目录结构

```text
backend/
  app/
    core/        配置、数据库、时间、加解密
    models/      控制面和网关的 SQLAlchemy 模型
    services/    认证/权限、商户配置发布、支付、退款、通知、报表
    gateway/     支付接口、收银台、任务入口、内部接口
    management/  门户/登录 API、控制台 API、静态前端入口
    seed.py      仅非生产可执行的演示数据
  migrations/
    control/     管理拥有的表，版本表 ctl_alembic_version
    gateway/     网关拥有的表，版本表 gw_alembic_version
  tests/         SQLite/MySQL 可复用的集成测试
frontend/        Vue 3 + TypeScript + Element Plus
bin/             Windows / Linux 进程运维入口（每个进程一个 .cmd 和一个 .sh）
platform_admin/
  backend/       基于 py-admin-framework 的独立平台后台（员工账号库、RBAC、JWT、支付运营 API）
  frontend/      独立平台员工前端（默认由 8100 托管，开发可 5174）
ocr_service/     可选的二维码 OCR 辅助服务与识别模型
docs/            接口与架构说明
examples/        PHP 接入示例源码（构建为 downloads/demo.zip）
downloads/       下载文件（budpay.apk、屏幕永亮.apk 原始文件，demo.zip 构建产物）
scripts/         数据库检查脚本和示例压缩包构建脚本
tests/           独立运维脚本测试
```

数据归属：

- `ctl_*`：账号、会话、商户（含归属用户）、应用、当前发布给网关的配置、渠道、审计和后台会话。
- `pay_*`：支付单、渠道尝试、退款、渠道事件、通知任务和投递记录。
- 网关运行时只读 `ctl_app_publications` 中的已发布快照，不读账号或编辑中的草稿。应用/渠道/商户状态改变时会重新发布。
- 两边的迁移互不依赖，也没有跨服务外键。管理先启动但没有网关表时，登录、开户等不依赖网关数据的功能仍可用。

## 本地运行

需要 Python 3.12、Node.js 20+；数据库服务按需准备。下面命令在 PowerShell 中执行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install -r .\platform_admin\backend\requirements.txt
cd .\frontend
npm install
cd ..\platform_admin\frontend
npm install
cd ..\..
.\bin\management.cmd build
.\bin\platform-admin.cmd build
```

Linux 下使用 `.venv/bin/python` 安装依赖，并使用对应的 `./bin/management.sh build`、`./bin/platform-admin.sh build`。前端的 Vite 开发热更新仍可用 `npm run dev`，不属于生产进程。

配置数据库。复制 `backend\.env.example` 为 `backend\.env`，填写一种 `WM_DATABASE_URL`：

```dotenv
# SQLite（开发或单机小规模）
WM_DATABASE_URL=sqlite:///./data/weimapay.db

# MySQL 5.7+ （先创建空数据库 py_weimapay_dev）
WM_DATABASE_URL=mysql+pymysql://user:password@127.0.0.1:3306/py_weimapay_dev?charset=utf8mb4

# PostgreSQL
WM_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5432/py_weimapay_dev
```

初始化数据库，然后只在开发环境生成演示数据：

```powershell
.\bin\migrate.cmd
cd .\backend
..\.venv\Scripts\python.exe -m app.cli seed-dev
```

如果已有二维码资产没有应用归属，收紧归属的迁移 `9f2c6d4a8b71` 会把“商户只有一个应用”的未归属二维码确定地归入该应用；如果仍有无法唯一判断的记录，迁移会停止并列出待处理项，不猜测归属。先预览、再显式映射，完成后重新执行迁移：

```powershell
cd .\backend
..\.venv\Scripts\python.exe -m app.cli assign-unowned-qrcodes
..\.venv\Scripts\python.exe -m app.cli assign-unowned-qrcodes --map qr_xxx=app_xxx --apply
cd ..
.\bin\migrate.cmd
```

演示账号：

| 用途 | 邮箱 | 密码 | 登录位置 |
|---|---|---|---|
| 平台管理员入口 + 独立后台账号 | `admin@weimapay.local` | `Admin@123456` | 门户登录后点击“平台管理”，或直接访问独立后台 8100 |
| 已启用商户所有者 | `merchant@weimapay.local` | `Merchant@123456` | 商户门户 <http://127.0.0.1:8000> |
| 待审核商户所有者 | `pending@weimapay.local` | `Pending@123456` | 商户门户 <http://127.0.0.1:8000> |

示例商户接口：`mid=10001`、通信密钥 `demoKey2026ChangeMe`。这些值只存在于开发种子中；生产环境禁止运行 `seed-dev`。

## 运维脚本（Windows / Linux）

`bin` 为每个进程提供 Windows `.cmd` 和 Linux `.sh` 两个薄入口，共用同一个 `_servicectl.py`。每个脚本开头的注释说明本进程的作用和用法，也可以在命令后加 `--help` 查看共享控制器的完整参数。同一套命令同时用于开发和生产的启停，运行环境仍由 `WM_ENV` 和服务配置决定，不再按环境维护两套脚本。

> Windows `.cmd` 入口只写纯 ASCII 注释：`cmd.exe` 按控制台代码页（中文 Windows 为 CP936）解析批处理文件，UTF-8 中文会被误读成乱码命令，甚至让脚本循环报错。各服务的中文说明见 `.\bin\<服务>.cmd --help` 或 `bin/_servicectl.py` 顶部文档字符串。

| 进程 | Windows | Linux | 地址 / 健康检查 |
|---|---|---|---|
| 网关 | `bin\gateway.cmd` | `bin/gateway.sh` | `8001` / `/readyz` |
| 商户后台 | `bin\management.cmd` | `bin/management.sh` | `8000` / `/readyz` |
| 平台后台 | `bin\platform-admin.cmd` | `bin/platform-admin.sh` | `8100` / `/ready` |
| 后台任务 | `bin\worker.cmd` | `bin/worker.sh` | 无端口，检查进程存活 |
| OCR | `bin\ocr.cmd` | `bin/ocr.sh` | `8890` / `/health` |

每个进程脚本都支持 `start`、`stop`、`restart`、`status`、`logs [-n N] [-f]`。`platform-admin` 还支持 `build`、`init`，`management` 支持 `build`；数据库迁移使用 `bin\migrate.cmd` / `bin/migrate.sh`。

一键操作全部服务使用 `.\bin\all.cmd` 或 `./bin/all.sh`，支持 `start`、`stop`、`restart`、`status`、`logs`。例如 `.\bin\all.cmd start` 会依次启动全部进程，`.\bin\all.cmd stop` 按相反顺序停止；`.\bin\all.cmd logs -n 50` 查看各服务最近日志，`logs -f` 持续跟随。`status --json` 输出全部状态，全部健康时退出码为 0。

```powershell
# Windows
.\bin\gateway.cmd start
.\bin\management.cmd start
.\bin\worker.cmd start
.\bin\platform-admin.cmd start
.\bin\ocr.cmd start          # 可选
.\bin\gateway.cmd status --json
.\bin\all.cmd status
.\bin\all.cmd start
.\bin\all.cmd logs -n 50
.\bin\gateway.cmd logs -n 100
.\bin\gateway.cmd stop
```

```bash
# Linux
./bin/gateway.sh start
./bin/management.sh start
./bin/worker.sh start
./bin/platform-admin.sh start
./bin/ocr.sh start            # 可选
./bin/gateway.sh status --json
./bin/all.sh status
./bin/all.sh start
./bin/all.sh logs -n 50
./bin/gateway.sh logs -n 100
./bin/gateway.sh stop
```

`start` 后台启动并等待健康检查通过，重复启动不会产生第二个进程；`stop` 先优雅停止，超时后只终止校验过身份的进程树；`status` 返回 `0`（运行且健康）、`1`（未运行）、`2`（进程存在但不健康）。状态和日志默认在仓库根目录的 `runtime\run` / `runtime\logs`，可用 `WM_RUNTIME_DIR` 改到部署目录；运行日志默认保留最近 20 个启动日志文件。项目 Python 不在默认 `.venv` 时，可用 `WM_PYTHON` 指定解释器完整路径。

`start` 默认只启动服务，不再自动执行 npm 构建；前端缺失时先执行对应 `build`。可以通过 `--env-file <文件>` 为一次启动注入 dotenv 配置，已有系统环境变量优先，值不会写入状态文件或日志。

平台运营后台使用独立员工账号库；首次使用先复制业务配置、初始化平台库，再启动：

```powershell
Copy-Item .\backend\.env .\platform_admin\backend\.env
.\bin\platform-admin.cmd init
.\bin\platform-admin.cmd start
```

Linux 对应执行 `cp backend/.env platform_admin/backend/.env`、`./bin/platform-admin.sh init` 和 `./bin/platform-admin.sh start`。`management` 与 `platform-admin` 分别在 `8000`、`8100` 同端口托管已构建的商户前端和平台前端；平台后台直接访问 <http://127.0.0.1:8100>，默认开发账号 `admin@weimapay.local` / `Admin@123456`，详情见 [platform_admin/README.md](platform_admin/README.md)。

只部署网关时不需要启动商户端进程。收银台由网关自己的 `/c/...` 页面提供，不依赖管理进程；Vite 的 5173/5174 仅是开发热更新工具，普通运行不需要。

健康检查：网关、商户管理有 `/healthz`、`/readyz`，平台后台有 `/health`、`/ready`。开发环境还提供 `/docs`（网关）、`/api/docs`（商户后端）、`/docs`（平台后端）方便查看路由。

## 接口接入

详细字段、签名和响应见 [接口文档](docs/api.md)。

最短路径：

1. 商户在自己的“商户工作台 → 应用管理”新增应用，填写接入号 `mid` 和通信密钥，登记通知/返回地址所在域名。平台管理员不进入商户工作空间，也不能新增或修改商户应用。
2. 网关独立部署到可访问的地址，回调地址仍指向商户自己的服务器。
3. 商户按接口文档调用 `/pay/createOrder`、`/pay/getOrder` 并接收 GET 通知；使用手机监控端时在控制台生成监控端配置。
4. 在商户控制台“到账监控”查看监控端上报、支付确认和后续通知结果。

## 二维码 OCR 服务

旧项目的 `py_cnocr_server` 已复制并改造为仓库里的 `ocr_service/`：

- 保留 `/cnocr/path`、`/cnocr/path/single_line`，但只允许读取 `ocr_service/images`（或 `OCR_ALLOWED_DIR`）内的文件，避免旧接口的任意路径读取风险。
- 新增 multipart 识别接口 `/ocr/recognize`：OpenCV 解析二维码内容，CnOCR 识别图片里的文字，返回结构化行与位置。
- 仓库内置旧平台使用的 `densenet_lite_136-fc` 识别模型、`PP-OCRv3` 检测模型和对应词表，离线可用，不写用户 AppData。
- **OCR 是独立可选的进程**；主服务不导入 CnOCR 依赖。OCR 未启动或模型不可用时二维码仍可保存，界面会提示手动填写内容或稍后重试。

```powershell
# 仅首次需要；OCR 依赖包含 PyTorch，体积较大
.\.venv\Scripts\python.exe -m pip install -r .\ocr_service\requirements.txt
.\bin\ocr.cmd start      # http://127.0.0.1:8890
```

管理端通过 `WM_OCR_SERVICE_URL` 访问它；设置 `OCR_SERVICE_TOKEN` 时，两边要配置相同的 `WM_OCR_SERVICE_TOKEN`。详细说明见 [OCR 服务](ocr_service/README.md)。

## 接口文档与网站展示

商户可从这些入口直接查看接口文档和示例：

- 门户顶部导航和页脚都进入接口文档与下载中心：<http://127.0.0.1:8000/docs/api>、<http://127.0.0.1:8000/downloads>；文档页沿用同一套网站导航，正文左侧为本页目录。
- 商户控制台侧栏“接入帮助”、顶部“接口文档”，以及“应用管理”页面的接口文档按钮。
- 平台运营后台顶部也有“商户接口文档”入口。平台管理员使用独立员工账号进入后台；平台端的“应用概览”是只读的，不显示密钥，也不提供新增、配置或轮换按钮。

**文档只维护一份**：源文件是 [接口文档](docs/api.md)。后端的 `/api/integration-docs` 系列接口按白名单读取该 Markdown 并返回标题、摘要、正文和原文下载；前端的 `/docs/api` 页面用 Markdown 渲染返回内容，不保存接口字段、签名说明或接入示例的副本。改文档只需编辑该 `.md`，刷新网站即可看到，不需要改动前端代码或数据库。

对外公开路径只有 `api` 一份；其他内部文档（架构等）不在白名单内。可由 `WM_DOCS_DIR` 指定 Markdown 文档目录，默认是仓库根目录的 `docs/`。

接口文档包含“接入示例”章节，提供 PHP 下单与回调验签示例，以现有实现的签名顺序和请求格式为准。

## 运行规则与数据设计

- 金额用整数分；时间存 UTC 秒精度。MySQL 5.7 的 `DATETIME` 会舍入小数秒，因此统一截断，避免“立即发送”的任务被舍入到下一秒。
- `Payment.amount` 创建后不变；创建时保存商户佣金费率快照，成功时写 `commission_amount` 并从商户预付款账户扣佣；退款成功后按退款比例退回佣金。退款先占用 `refund_pending_amount`，成功后再移入 `refunded_amount`，并发退款由带余额条件的更新限制。
- 支付尝试由 `active_attempt_id` 占位；同一支付同时只有一个可能扣款的尝试。测试渠道取消即成功，正式渠道适配器必须只在渠道确认后释放。
- 任务没有使用 `SKIP LOCKED`：先查到期候选，再用带预期状态的 `UPDATE` 和随机租约令牌认领；完成时校验令牌。过期实例不能覆盖新实例结果。
- 消息体、元数据和配置快照使用带应用语义的文本，不依赖 JSONB 或数据库专用 JSON 查询；状态是短字符串，由服务校验转换。
- 通知：平台生成带签名的 GET 地址，商户响应 `success` 才确认送达；告警不回滚收款。

## 测试与验证

### 一笔完整支付的自动模拟

`scripts/e2e_simulation.py` 会使用独立端口和名字以 `_e2e` 结尾的隔离库，启动真实的网关、管理、worker 子进程，并启动一个本地“商户服务器”接收通知回调。它不会使用正在运行的演示服务端口，也不会清空 `py_weimapay_dev`。

```powershell
$env:WM_E2E_DATABASE_URL = 'sqlite:///./data/e2e_simulation.db'
.\.venv\Scripts\python.exe .\scripts\e2e_simulation.py
```

脚本执行以下检查并输出 `backend/data/e2e_report.json`：

1. 商户登录控制台，登记本地回调/返回域名并发布应用。
2. **关闭管理服务进程**，确认管理端口不可访问。
3. 使用接口签名创建 ¥10.00 支付单，打开由网关自己提供的收银台，选择测试渠道并付款。
4. 不启动 worker 时，网关已经确认收款但查询为 `state=2`；`getOrder` 返回带签名的完成地址，商户返回页可打开。
5. 启动独立 worker，向本地商户服务器发送 GET 回调；商户校验签名后返回 `success`，查询状态变为 `state=1`。
6. 重启管理服务，控制台查到该笔支付、费用 ¥0.04、通知已送达；通过管理端接口退款 ¥3.00，网关确认成功，累计已退变为 ¥3.00。
7. AppPush 场景：接口创建 ¥6.60 待支付单，用签名调用 `/appPush` 确认收款；验证 worker 投递回调后 `state=1`；在商户控制台到账监控接口查到本商户的 `accepted` 记录、请求数据包、已送达通知和汇总计数。

脚本不会调用真实支付渠道，也不会产生真实扣款。

## 自动化测试

SQLite：

```powershell
cd .\backend
..\.venv\Scripts\python.exe -m pytest -q
```

MySQL 5.7+ 使用以 `_test` 结尾的独立库（测试会清空该库表）：

```powershell
$env:WM_TEST_DATABASE_URL = 'mysql+pymysql://user:password@127.0.0.1:3306/py_weimapay_test?charset=utf8mb4'
..\.venv\Scripts\python.exe -m pytest -q
```

商户后端覆盖：接口签名/表单/查询/收银台/返回地址、回调确认和失败重试、迟到成功、金额不符、退款额度、已支付关闭冲突、商户 CSRF/商户注册/应用创建/租户隔离/退款内部调用、二维码、统计、文档接口、个人资料/登录邮箱/密码修改与会话吊销，以及新商户注册和新应用创建开关的拒绝、放行和已有功能不受影响。平台运营后台另有独立测试，覆盖平台员工登录、业务 API 鉴权、商户状态及密码管理、系统参数 CRUD 与内置保护、权限与审计脱敏、门户到平台后台的 SSO 凭据校验。

当前工作区实测结果：

- 商户后端：SQLite `62 passed, 4 skipped`（并发用例由服务型数据库验证）。
- 独立平台后台：SQLite `13 passed`。
- 商户前端 `vue-tsc`、Vite 构建和平台后台前端 `vue-tsc`、Vite 构建均通过。

构建前端：

```powershell
cd .\frontend
npm run typecheck
npm run build
```

## 配置项

完整示例见 `backend/.env.example`；平台后台还需要在 `platform_admin/backend/.env` 配置自己的 `WM_*` 和 `ADMIN_*` 项（示例见 `platform_admin/backend/.env.example`）。生产环境启动校验会拒绝默认的会话密钥、服务令牌和缺失的主密钥。

| 变量 | 用途 |
|---|---|
| `WM_ENV` | `development/test/production`。生产会关闭接口文档、要求安全配置并禁止测试渠道收款 |
| `WM_DATABASE_URL` | 数据库连接串 |
| `WM_SECRET_KEY` | 会话、一次性/收银台令牌的 HMAC 密钥 |
| `WM_MASTER_KEY` | 加密应用密钥和渠道凭据的主密钥；与数据库备份分开保管 |
| `WM_SERVICE_TOKEN` | 管理调用网关私有接口的身份凭据 |
| `WM_OCR_SERVICE_URL` / `WM_OCR_SERVICE_TOKEN` | 可选 OCR 服务地址和共享识别凭据 |
| `WM_DOCS_DIR` | 网站接口文档的 Markdown 目录；默认是仓库根目录的 `docs/` |
| `WM_DOWNLOADS_DIR` | 下载中心的原样文件目录；默认是仓库根目录的 `downloads/` |
| `WM_PLATFORM_ADMIN_URL` | 平台管理入口跳转的独立后台地址，默认 `http://127.0.0.1:8100` |
| `WM_PLATFORM_HANDOFF_SECRET` | 商户门户到独立平台后台的 60 秒短时登录凭据 HMAC 密钥；生产必须为随机值，两边一致 |
| `WM_GATEWAY_PUBLIC_URL` | 拼出收银台地址，也决定监控端配置二维码里的网关主机；必须是手机和客户能访问的站点根地址，不能是 `127.0.0.1` |
| `WM_GATEWAY_PUBLIC_URLS` | 可选，`/pay/getPayUrl` 返回的多个网关主机，逗号或换行分隔完整 URL；为空时使用 `WM_GATEWAY_PUBLIC_URL` 的单个主机 |
| `WM_GATEWAY_BIND_HOST` | 服务脚本的网关监听地址，默认 `127.0.0.1`；局域网开发可设为 `0.0.0.0`，生产放在反向代理后时仍建议仅本机监听 |
| `WM_MANAGEMENT_BIND_HOST` | 商户后台监听地址（在 `backend/.env` 配置），默认 `127.0.0.1`；直接通过 `http://IP:8000` 暴露时设为 `0.0.0.0` |
| `WM_PLATFORM_ADMIN_BIND_HOST` | 平台后台监听地址（在 `platform_admin/backend/.env` 配置），默认 `127.0.0.1`；直接通过 `http://IP:8100` 暴露时设为 `0.0.0.0` |
| `WM_GATEWAY_INTERNAL_URL` | 管理进程访问网关私有接口的地址 |
| `WM_ALLOW_PRIVATE_CALLBACKS` | 仅开发/测试可开启；生产保持 false |
| `WM_COOKIE_SECURE` | HTTPS 部署时设为 true |
| `WM_ALLOW_INSECURE_HTTP` | 仅明确使用纯 HTTP（如 `http://IP:port`）时设为 true，并同时设置 `WM_COOKIE_SECURE=false`；生产默认要求 HTTPS |
| `WM_PRODUCTION_PAYMENTS_ENABLED` | 正式渠道适配和认证完成后才允许开启 |

## 生产部署建议

- 网关、商户后端和平台后台使用独立进程/域名；平台后台的 `pa_*` 员工账号库与业务库分离，生产应使用独立数据库或受控账号。业务库权限按服务最小化：网关只写支付事实、只读发布快照；商户后端只操作当前商户；平台后台按平台职责操作全平台数据。SQLite 只适合本机开发，跨主机请使用 MySQL/PostgreSQL。
- 生产必须修改 `ADMIN_JWT_SECRET`、`ADMIN_APP_SECRET`、平台管理员初始密码和 `WM_PLATFORM_HANDOFF_SECRET`，平台后台与商户后台使用同一个 handoff secret；不要在公网使用默认开发口令。
- 私有网关接口 `/internal/v1/*` 不暴露到公网；只允许管理服务的出口访问。生产模式下网关只接受来自回环地址的 `/internal/v1/*` 请求，因此单机部署时 `WM_GATEWAY_INTERNAL_URL` 必须指向 `127.0.0.1`/`::1`；跨主机部署需在网关前增加仅允许管理服务访问的内部通道。
- 网关的 API 和 worker 分别扩容，迁移先于新代码；两类服务的迁移可分别执行。
- 反向代理终止 TLS 时只信任指定代理，并把真实客户端地址传给 Uvicorn。查询来源 IP 白名单和审计依赖正确配置。
- 监控端的 `/appPush` 和 `/appHeart` 固定使用 HTTP 访问网关；网关公开地址必须能从挂机手机通过 HTTP 到达或正确跳转到 HTTPS，同时配置好 `WM_GATEWAY_PUBLIC_URL` 以便控制台生成可用的监控端二维码。
- 数据库至少每日备份并定期恢复演练；凭据密文离开 `WM_MASTER_KEY` 无法恢复，二者不能只放在同一个备份里。
- 保留 `pay_provider_events` 与通知任务作为核对、补发和人工排障依据。金额不符、渠道结果不明不能由管理员直接改成成功。

## License

内部项目，未附公开许可证。
