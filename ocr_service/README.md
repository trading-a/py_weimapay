# 支付二维码 OCR 辅助服务

本目录把旧项目 `py_cnocr_server` 的通用 CnOCR 能力复制并改造为独立服务：

- 保留旧入口 `POST /cnocr/path`、`POST /cnocr/path/single_line`，但路径只能位于服务的 `images` 目录（或 `OCR_ALLOWED_DIR`）内，不能读取服务器任意文件。
- 新增 `POST /ocr/recognize`，接收 multipart 图片并返回：
  - `decoded_text`：通过 OpenCV QRCodeDetector 解出的二维码内容（如支付链接）；
  - `lines`：CnOCR 文本行、置信度和坐标；
  - `text`：识别文本的换行拼接结果。
- OCR 模型在第一次调用时懒加载；启动和健康检查不需要下载/加载模型。
- 仓库内 `models/legacy/` 保存了旧平台已下载的 `densenet_lite_136-fc` 识别模型和 `PP-OCRv3` 检测模型；运行时优先加载本地模型，不依赖 HuggingFace，也不会写入用户 AppData 目录。只有删除这些模型时才走 CnOCR 下载逻辑。
- 设置环境变量 `OCR_SERVICE_TOKEN` 后，所有识别接口必须携带 `X-OCR-Token`。服务默认只监听本机。

## 启动

OCR 是可选独立进程，主管理服务不安装、不加载 OCR 依赖。首次运行可能需要下载 CnOCR 模型。

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\ocr_service\requirements.txt
$env:OCR_SERVICE_TOKEN = 'please-change'
$env:OCR_ALLOWED_DIR = 'D:\workspace_gitee\py_weimapay\ocr_service\images'
.\.venv\Scripts\python.exe -m uvicorn ocr_service.app:app --host 127.0.0.1 --port 8890
```

在主管理服务配置相同的 `WM_OCR_SERVICE_TOKEN` 和 `WM_OCR_SERVICE_URL=http://127.0.0.1:8890`。未启动 OCR 时，二维码仍可上传和管理，只是自动识别结果为空，可以手动填写二维码内容或稍后重试。

**用途边界**：识别结果是二维码管理中的文本辅助信息，平台不会根据 OCR 的“付款成功截图”或该文本自动确认订单。支付确认仍只来自正式渠道的验签结果或查询。
