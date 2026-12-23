from __future__ import annotations

import hmac
import io
import os
import tempfile
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
# 旧服务运行环境常常无法直连 HuggingFace；官方代码支持切换到其国内 OSS 镜像。
os.environ.setdefault("CNOCR_DOWNLOAD_SOURCE", "CN")
os.environ.setdefault("CNSTD_DOWNLOAD_SOURCE", "CN")

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_PATH_ROOT = Path(os.environ.get("OCR_ALLOWED_DIR", str(BASE_DIR / "images"))).resolve()
MODEL_ROOT = Path(os.environ.get("OCR_MODEL_DIR", str(BASE_DIR / "models"))).resolve()
LEGACY_REC_MODEL = BASE_DIR / "models" / "legacy" / "cnocr_densenet_lite_136_fc.onnx"
LEGACY_DET_MODEL = BASE_DIR / "models" / "legacy" / "cnstd_ch_PP-OCRv3_det.onnx"
LEGACY_VOCAB = BASE_DIR / "models" / "legacy" / "label_cn.txt"
ACCESS_TOKEN = os.environ.get("OCR_SERVICE_TOKEN", "")

app = FastAPI(title="Weimapay OCR Helper", version="2.0.0")

_model = None
_model_lock = threading.Lock()


def get_ocr_model():
    """Only load models on the first request; health checks stay lightweight."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from cnocr import CnOcr

                if LEGACY_REC_MODEL.is_file() and LEGACY_DET_MODEL.is_file():
                    # 旧平台已下载的 densenet_lite_136-fc / PP-OCRv3 模型，随服务一起保存，
                    # 运行时不依赖 HuggingFace 下载，也不再写用户 AppData 目录。
                    _model = CnOcr(
                        rec_model_name="densenet_lite_136-fc",
                        rec_model_fp=str(LEGACY_REC_MODEL),
                        rec_vocab_fp=str(LEGACY_VOCAB),
                        det_model_name="ch_PP-OCRv3_det",
                        det_model_fp=str(LEGACY_DET_MODEL),
                    )
                else:
                    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
                    (MODEL_ROOT / "cnocr").mkdir(parents=True, exist_ok=True)
                    (MODEL_ROOT / "cnstd").mkdir(parents=True, exist_ok=True)
                    _model = CnOcr(
                        rec_root=MODEL_ROOT / "cnocr",
                        det_root=MODEL_ROOT / "cnstd",
                    )
    return _model


def verify_token(x_ocr_token: str = Header(default="", alias="X-OCR-Token")) -> None:
    if ACCESS_TOKEN and not hmac.compare_digest(x_ocr_token, ACCESS_TOKEN):
        raise HTTPException(status_code=401, detail="OCR service token invalid")


def _safe_path(raw: str) -> Path:
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate
    resolved = candidate.resolve()
    if resolved != ALLOWED_PATH_ROOT and ALLOWED_PATH_ROOT not in resolved.parents:
        raise HTTPException(status_code=400, detail="图片路径不在 OCR 服务允许的目录内")
    return resolved


def _serialize_line(item: dict) -> dict:
    position = item.get("position")
    if hasattr(position, "tolist"):
        position = position.tolist()
    score = item.get("score")
    try:
        score = float(score) if score is not None else None
    except (TypeError, ValueError):
        score = None
    return {"text": item.get("text") or "", "score": score, "position": position}


def _recognize_image(path: str) -> dict:
    from PIL import Image

    image = Image.open(path)
    image.load()
    decoded = ""
    try:
        import cv2
        import numpy as np

        array = np.array(image.convert("RGB"))[:, :, ::-1]
        detector = cv2.QRCodeDetector()
        values = detector.detectAndDecodeMulti(array)
        if len(values) >= 1:
            decoded_items = values[1] or ()
            decoded = next((item for item in decoded_items if item), "")
        if not decoded:
            value, _points, _straight = detector.detectAndDecode(array)
            decoded = value or ""
    except Exception:
        decoded = ""
    result = get_ocr_model().ocr(path)
    lines = [_serialize_line(item) for item in (result or [])]
    return {
        "decoded_text": decoded,
        "lines": lines,
        "text": "\n".join(item["text"] for item in lines if item["text"]),
    }


@app.get("/")
def root():
    return {"code": 200, "msg": "weimapay cnocr helper", "data": "api docs url: /docs"}


@app.get("/health")
def health():
    return {"status": "ok", "model_loaded": _model is not None}


@app.post("/ocr/recognize", dependencies=[Depends(verify_token)])
async def ocr_recognize(file: UploadFile = File(...)):
    raw = await file.read()
    if not raw or len(raw) > 4 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片为空或超过 4MB")
    temp_path: str | None = None
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(raw))
        image.verify()
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp:
            temp_path = temp.name
        Image.open(io.BytesIO(raw)).convert("RGB").save(temp_path, format="PNG")
        data = _recognize_image(temp_path)
        return {"code": 200, "msg": "success", "data": data}
    except HTTPException:
        raise
    except Exception as exc:  # OCR 模型/图像异常返回结构化错误，避免泄露服务端路径
        return {"code": 500, "msg": f"识别失败：{type(exc).__name__}", "data": None}
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


class PathModel(BaseModel):
    path: str = Field(default="images/test.png", title="图片文件路径，仅允许 OCR 服务 images 目录内")


@app.post("/cnocr/path", dependencies=[Depends(verify_token)])
async def cnocr_path(mo: PathModel):
    """兼容旧平台的按路径识别入口，但限制在 OCR 服务工作目录的 images 下。"""
    try:
        path = _safe_path(mo.path)
        if not path.is_file():
            return {"code": 500, "msg": "file not exists", "data": None}
        result = get_ocr_model().ocr(str(path))
        if not result:
            return {"code": 500, "msg": "result is None", "data": None}
        return {"code": 200, "msg": "success", "data": [_serialize_line(item) for item in result]}
    except HTTPException:
        raise
    except Exception as exc:
        return {"code": 500, "msg": f"exception: {type(exc).__name__}", "data": None}


@app.post("/cnocr/path/single_line", dependencies=[Depends(verify_token)])
async def cnocr_path_single_line(mo: PathModel):
    try:
        path = _safe_path(mo.path)
        if not path.is_file():
            return {"code": 500, "msg": "file not exists", "data": None}
        result = get_ocr_model().ocr_for_single_line(str(path))
        if not result:
            return {"code": 500, "msg": "result is None", "data": None}
        text = result.get("text", "") if isinstance(result, dict) else str(result)
        score = result.get("score") if isinstance(result, dict) else None
        return {"code": 200, "msg": "success", "data": {"text": text, "score": score}}
    except HTTPException:
        raise
    except Exception as exc:
        return {"code": 500, "msg": f"exception: {type(exc).__name__}", "data": None}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("OCR_PORT", "8890")))
