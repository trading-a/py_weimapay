# 二维码管理与数据统计

## 二维码管理

入口：控制台“二维码管理”（`/console/qrcodes`）。

支持的能力：

- 上传 PNG、JPEG、WebP 二维码图片（最大 2MB），校验尺寸并重新编码为 PNG 存入数据库，移除原始元数据。
- 维护名称、渠道、金额类型（不限金额/固定金额）、二维码内容、备注、启用/停用状态。
- 按名称、内容、备注、渠道和状态筛选；统计总数、启用数、固定金额数和已识别数。
- 商户所有者/开发者可新增、编辑、替换图片、重新识别、启停和删除；财务与只读成员可查看；平台管理员/运营可跨商户管理，平台审计只读。
- 用户只能读取自己商户的图片和内容（平台管理员权限范围除外）。

### 自动识别

- 二维码解析：OpenCV `QRCodeDetector` 解析二维码中的 URL/文本；自动填入空的“二维码内容”，人工填写内容不会被覆盖。
- 文字识别：迁移旧 `py_cnocr_server` 的 CnOCR 能力，识别二维码图片中的标题、金额等文字。
- 图片替换后重新识别；也可点击“重新识别”重试。
- OCR 服务不可用时允许保存图片，显示提示，之后可手动填写内容或重试。

服务目录和旧代码对应关系：

| 旧项目 | 新项目 |
|---|---|
| `py_cnocr_server/main.py` | `ocr_service/app.py`（加入上传接口、二维码解析、懒加载、路径约束） |
| 旧 `/cnocr/path`、`/cnocr/path/single_line` | 保留相同端点，但限制路径在 `ocr_service/images` 或 `OCR_ALLOWED_DIR` |
| 旧平台下载的模型 | `ocr_service/models/legacy/` 内置模型与 `label_cn.txt` |
| `cnocr[ort-cpu]==2.2.2.1` | `cnocr[ort-cpu]==2.3.3` + 固定 `rapidocr==3.9.1`，兼容 Python 3.12；继续加载旧模型和旧词表 |

**边界**：二维码是资产登记和人工核对辅助，识别结果不会触发支付确认。平台不会用 OCR 识别转账截图或二维码文字直接把订单置为成功。

## 数据统计

入口：控制台“数据统计”（`/console/statistics`），接口 `GET /api/console/statistics`。

查询参数：`days`（1–90，页面提供 7/14/30/90）、`channel`、`merchant_id`（仅平台管理员）。商户视角强制限定当前商户。

页面和接口包含：

- 汇总：成功收款金额/笔数、退款金额/笔数、净额、平台费用、客单价、期间创建支付单数。
- 每日趋势：成功收款金额/笔数、退款金额/笔数、费用；按 `Asia/Shanghai` 自然日归档。
- 渠道贡献：成功金额、笔数、金额占比（基点）。
- 创建单状态分布：期间创建单按当前状态汇总的笔数和金额。
- 应用贡献：各应用成功金额和笔数。
- 商户表现：平台视角下按商户汇总成功金额、笔数、退款和净额。

口径：成功收款按 `paid_at` 落入区间；退款按成功退款的 `completed_at` 落入区间；创建单按 `created_at` 落入区间并按当前状态展示。金额单位整数分。

## 数据库迁移与配置

控制面新增 `ctl_qrcodes` 表，迁移文件为 `migrations/control/versions/2de2338002d9_add_qrcode_library.py`。部署或本地升级执行：

```powershell
.\bin\migrate.cmd
```

OCR 服务配置：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\ocr_service\requirements.txt
.\bin\ocr.cmd start
```

可选环境变量：`OCR_SERVICE_TOKEN`（OCR 服务端）与 `WM_OCR_SERVICE_TOKEN`（管理端）保持一致；管理端 `WM_OCR_SERVICE_URL` 默认 `http://127.0.0.1:8890`。OCR 故障不影响支付网关。

## 实际验证

- 拆分后的测试：商户后端 SQLite `25 passed, 2 skipped`、MySQL 5.7.36 `27 passed`；独立平台后台 `2 passed`。平台管理入口和两后台隔离的浏览器验证见 [平台后台拆分说明](platform-admin-split.md)。
- 真实 OCR 服务：旧样本图片识别出“航空母舰 / ¥9.01”；带说明文字的二维码同时解析出 URL 和图片文字。
- Playwright MCP 驱动 Chrome：在二维码管理页面选择图片、填写表单并点击“保存并识别”，上传返回 200，页面出现新二维码卡片，二维码内容解析为 `https://pay.example.test/ui-upload/8899`；随后打开数据统计页面点击“7 天”，页面和接口返回最近 7 天汇总（成功收款 ¥387.94、净额 ¥382.44、退款 ¥5.50、费用 ¥1.47）。
- 截图：`docs/preview/qrcode-management-with-upload.png`、`docs/preview/qrcode-upload-dialog.png`、`docs/preview/statistics-7days.png`。
