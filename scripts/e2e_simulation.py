r"""在独立数据库和独立端口上模拟一笔完整的商户支付。

验证链路：
    管理端登录并登记回调地址 -> 配置已发布
    -> 准备个人收款码渠道与二维码资产
    -> 关闭管理进程
    -> 商户调用 /pay/createOrder -> 打开托管收银台即显示商户码
    -> 按 reallyPrice 调 /appPush 确认到账 -> 收银台状态接口返回签名返回地址
    -> 未启动 worker 时付款已入账但通知未确认（state=2）
    -> 启动 worker -> 商户服务器验签并返回 success -> state=1
    -> 重启管理端 -> 查询到该支付与二维码归属 -> 个人码退款明确失败

仅允许使用名字以 `_e2e` 结尾的数据库或 backend/data/e2e*.db，防止误清开发/生产数据。

示例（PowerShell，从仓库根目录执行）：
    $env:WM_E2E_DATABASE_URL = 'sqlite:///./data/e2e_simulation.db'
    .\.venv\Scripts\python.exe .\scripts\e2e_simulation.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
DATA = BACKEND / "data"
DATA.mkdir(parents=True, exist_ok=True)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_http(url: str, timeout: float = 20.0, ok_status: int = 200) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with httpx.Client(timeout=1.5, trust_env=False) as client:
                response = client.get(url)
            if response.status_code == ok_status:
                return
            last = response.status_code
        except Exception as exc:  # noqa: BLE001
            last = type(exc).__name__
        time.sleep(0.2)
    raise RuntimeError(f"服务未就绪：{url} ({last})")


class CallbackServer(ThreadingHTTPServer):
    state: "CallbackState"


class CallbackState:
    def __init__(self, key: str, expected_mid: str):
        self.key = key
        self.expected_mid = expected_mid
        self.notifications: list[dict] = []
        self.returns: list[dict] = []
        self.lock = threading.Lock()
        self.notify_event = threading.Event()
        self.return_event = threading.Event()


class CallbackHandler(BaseHTTPRequestHandler):
    server: CallbackServer

    def do_GET(self):  # noqa: N802
        parsed = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        if parsed.path == "/callback":
            raw = (
                query.get("mid", "")
                + query.get("payId", "")
                + query.get("param", "")
                + query.get("type", "")
                + query.get("price", "")
                + query.get("reallyPrice", "")
                + self.server.state.key
            )
            expected = hashlib.md5(raw.encode("utf-8")).hexdigest()
            if query.get("mid") != self.server.state.expected_mid or query.get("sign") != expected:
                body = b"error_sign"
            else:
                body = b"success"
                with self.server.state.lock:
                    self.server.state.notifications.append(query)
                self.server.state.notify_event.set()
            self._respond(200, body, "text/plain; charset=utf-8")
            return
        if parsed.path == "/return":
            with self.server.state.lock:
                self.server.state.returns.append(query)
            self.server.state.return_event.set()
            self._respond(
                200,
                "<!doctype html><html><body><h1>商户返回页</h1><p>仅用于展示，不代表支付结果。</p></body></html>".encode(
                    "utf-8"
                ),
                "text/html; charset=utf-8",
            )
            return
        self._respond(404, b"not found", "text/plain")

    def _respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):  # noqa: D401
        return


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(database_url: str) -> dict:
    from sqlalchemy.engine import make_url

    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        db_path = Path(url.database or "")
        if not db_path.is_absolute():
            db_path = (BACKEND / db_path).resolve()
        if not (DATA.resolve() in db_path.parents or db_path.parent == DATA.resolve()) or not db_path.name.startswith("e2e"):
            raise SystemExit("SQLite 模拟库必须位于 backend/data 且文件名以 e2e 开头")
        if db_path.exists():
            db_path.unlink()
        for suffix in ("-wal", "-shm"):
            extra = Path(str(db_path) + suffix)
            if extra.exists():
                extra.unlink()
        database_url_for_child = "sqlite:///" + str(db_path).replace("\\", "/")
        if not database_url_for_child.startswith("sqlite:////"):
            # 绝对 Windows 路径使用四个斜杠在 SQLAlchemy 中更明确
            database_url_for_child = "sqlite:///" + db_path.as_posix().lstrip("/")
    else:
        if not (url.database or "").endswith("_e2e"):
            raise SystemExit("模拟库名称必须以 _e2e 结尾")
        database_url_for_child = database_url

    gateway_port, management_port, callback_port = free_port(), free_port(), free_port()
    gateway_url = f"http://127.0.0.1:{gateway_port}"
    management_url = f"http://127.0.0.1:{management_port}"
    callback_url = f"http://127.0.0.1:{callback_port}"

    env = os.environ.copy()
    env.update(
        {
            "WM_ENV": "development",
            "WM_DATABASE_URL": database_url_for_child,
            "WM_SECRET_KEY": "e2e-only-session-secret-do-not-use-outside-simulation",
            "WM_MASTER_KEY": "e2e-only-master-key-do-not-use-outside-simulation",
            "WM_SERVICE_TOKEN": "e2e-only-service-token-do-not-use-outside-simulation",
            "WM_ALLOW_PRIVATE_CALLBACKS": "true",
            "WM_COOKIE_SECURE": "false",
            "WM_PASSWORD_ROUNDS": "4",
            "WM_GATEWAY_PUBLIC_URL": gateway_url,
            "WM_GATEWAY_INTERNAL_URL": gateway_url,
            "WM_MANAGEMENT_PUBLIC_URL": management_url,
            "WM_NOTIFICATION_MAX_ATTEMPTS": "3",
        }
    )
    os.environ.update(env)
    os.chdir(BACKEND)
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))

    # 导入必须在环境变量准备好以后发生。
    from app.core.crypto import new_token
    from app.core.db import SessionLocal, engine
    from app.models import (
        ChannelAccount,
        ControlBase,
        GatewayBase,
        MerchantApp,
        QrCode,
        create_all_models,
    )
    from app.services.control import publish_app
    from app.seed import (
        DEV_KEY,
        DEV_MID,
        DEV_MERCHANT_EMAIL,
        DEV_MERCHANT_PASSWORD,
        seed_dev,
    )

    ControlBase.metadata.drop_all(engine)
    GatewayBase.metadata.drop_all(engine)
    create_all_models(engine)
    seed_dev()

    # E2E 使用真实个人收款码路径：把默认测试渠道切到 personal_qr，并准备一个可展示的码。
    e2e_qr_content = "wxp://weimapay-e2e-demo-qr"
    with SessionLocal() as db:
        for channel in db.query(ChannelAccount).filter(
            ChannelAccount.code.in_(["wechat_qr", "alipay_qr"])
        ):
            channel.provider = "personal_qr"
        for app in db.query(MerchantApp):
            db.add(
                QrCode(
                    public_id=new_token("qr_", 12),
                    merchant_id=app.merchant_id,
                    app_id=app.id,
                    name="E2E收款码",
                    channel="wechat_qr",
                    amount_mode="any",
                    fixed_amount=None,
                    content=e2e_qr_content,
                    decoded_text=e2e_qr_content,
                    ocr_text="",
                    image_data=b"\x89PNG\r\n\x1a\n",
                    image_mime="image/png",
                    image_size=8,
                    image_sha256=hashlib.sha256(e2e_qr_content.encode()).hexdigest(),
                    status="active",
                )
            )
            db.flush()
            publish_app(db, app)
        db.commit()

    state = CallbackState(DEV_KEY, DEV_MID)
    callback_server = CallbackServer(("127.0.0.1", callback_port), CallbackHandler)
    callback_server.state = state
    callback_thread = threading.Thread(target=callback_server.serve_forever, daemon=True)
    callback_thread.start()

    processes: list[subprocess.Popen] = []
    log_files = []
    report: dict = {"started_at": _utc_now(), "steps": []}

    def start(name: str, args: list[str]) -> subprocess.Popen:
        log_path = DATA / f"e2e_{name}.log"
        log = open(log_path, "ab")
        log_files.append(log)
        proc = subprocess.Popen(
            [sys.executable, *args],
            cwd=str(BACKEND),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        processes.append(proc)
        return proc

    def record(step: str, detail: str, **extra) -> None:
        report["steps"].append({"at": _utc_now(), "step": step, "detail": detail, **extra})
        print(f"[E2E] {step}: {detail}")

    gateway_process = None
    management_process = None
    worker_process = None
    try:
        gateway_process = start(
            "gateway",
            ["-m", "uvicorn", "app.gateway.main:app", "--host", "127.0.0.1", "--port", str(gateway_port)],
        )
        management_process = start(
            "management",
            ["-m", "uvicorn", "app.management.main:app", "--host", "127.0.0.1", "--port", str(management_port)],
        )
        wait_http(gateway_url + "/readyz")
        wait_http(management_url + "/readyz")
        record("服务启动", "网关和管理服务分别监听独立端口")

        # 1. 商户所有者登录统一控制台，登记成功/返回地址。
        with httpx.Client(base_url=management_url, timeout=10, trust_env=False) as mgmt:
            login = mgmt.post(
                "/api/auth/login",
                json={"email": DEV_MERCHANT_EMAIL, "password": DEV_MERCHANT_PASSWORD},
            )
            assert login.status_code == 200, login.text
            me = login.json()
            headers = {"X-CSRF-Token": me["csrf_token"]}
            apps = mgmt.get("/api/console/apps").json()["items"]
            assert len(apps) == 1, apps
            app_id = apps[0]["id"]
            patched = mgmt.patch(
                f"/api/console/apps/{app_id}",
                headers=headers,
                json={
                    "default_notify_url": callback_url + "/callback",
                    "default_return_url": callback_url + "/return",
                    "allowed_domains": "127.0.0.1",
                },
            )
            assert patched.status_code == 200, patched.text
            record("登记回调", "商户在控制台登记本地模拟商户服务器的回调与返回地址，配置已发布")

        # 2. 关闭管理服务。后续创建和付款不依赖它。
        management_process.terminate()
        try:
            management_process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            management_process.kill()
            management_process.wait(timeout=5)
        management_down = False
        try:
            urllib.request.urlopen(management_url + "/readyz", timeout=1)
        except Exception:
            management_down = True
        assert management_down
        record("停止管理服务", "管理端口已不可访问，网关继续运行")

        # 3. 模拟旧商户服务器签名并创建支付。
        pay_id = "E2E-" + str(int(time.time()))
        param = "商户透传参数-中文"
        price = "10.00"
        typ = "1"
        sign_raw = (
            DEV_MID + pay_id + param + typ + price + DEV_KEY
        )
        sign = hashlib.md5(sign_raw.encode("utf-8")).hexdigest()
        with httpx.Client(base_url=gateway_url, timeout=10, trust_env=False, follow_redirects=False) as customer:
            created = customer.get(
                "/pay/createOrder",
                params={
                    "mid": DEV_MID,
                    "payId": pay_id,
                    "param": param,
                    "type": typ,
                    "price": price,
                    "sign": sign,
                },
            )
            assert created.status_code == 200, created.text
            created_json = created.json()
            assert created_json["code"] == 1, created_json
            order = created_json["data"]
            order_id = order["orderId"]
            pay_url = order["payUrl"]
            assert order["state"] == 0 and order["price"] == "10.00"
            assert order["reallyPrice"] == "10.00" and order["isAuto"] == 1
            record(
                "接口创建支付",
                f"orderId={order_id}, payUrl 指向托管收银台，state=0",
                orderId=order_id,
                order_no=order["payId"],
            )

            # 4. 顾客打开托管收银台（没有管理进程参与），首屏直接显示商户收款码。
            checkout_path = urlsplit(pay_url).path
            page = customer.get(checkout_path)
            assert page.status_code == 200
            assert "等待选择支付方式" not in page.text
            assert "扫码后需支付" in page.text and "扫码后输入金额支付" in page.text
            assert 'src="data:image/png;base64,' in page.text
            assert "/static/checkout.js" in page.text
            assert management_url not in page.text and f":{management_port}" not in page.text
            record("收银台首屏出码", "收银台由网关自己渲染商户二维码，不引用管理服务")

            # 5. 监控端按 reallyPrice 上报到账。worker 尚未运行，入账成功但通知尚未送达。
            push_ts = str(int(time.time()))
            push_sign = hashlib.md5(
                (typ + order["reallyPrice"] + push_ts + DEV_KEY).encode("utf-8")
            ).hexdigest()
            pushed = customer.post(
                "/appPush",
                data={
                    "id": DEV_MID,
                    "t": push_ts,
                    "type": typ,
                    "price": order["reallyPrice"],
                    "sign": push_sign,
                },
            )
            assert pushed.status_code == 200 and pushed.json()["code"] == 1, pushed.text
            assert not state.notify_event.is_set()
            pending = customer.get("/pay/getOrder", params={"orderId": order_id}).json()
            assert pending["data"]["state"] == 2
            status = customer.get(checkout_path + "/status").json()
            assert status["status"] == "succeeded" and status["redirect_url"]
            assert status["redirect_url"].startswith(callback_url + "/return")
            check = customer.get("/pay/getOrder", params={"orderId": order_id}).json()
            assert check["code"] == 1 and callback_url + "/return" in check["data"]["returnUrl"]
            return_page = customer.get(status["redirect_url"])
            assert return_page.status_code == 200 and "商户返回页" in return_page.text
            assert state.return_event.is_set()
            record(
                "AppPush 确认个人码收款",
                "按实付金额上报后确认收款；未启动 worker 时 state=2；收银台状态接口返回签名地址",
            )

        # 6. 启动独立 worker，商户服务器验签并返回 success，确认状态变为 1。
        worker_process = start("worker", ["-m", "app.cli", "worker"])
        assert state.notify_event.wait(timeout=12), "worker 未在预期时间内投递回调"
        deadline = time.time() + 12
        final_state = None
        with httpx.Client(base_url=gateway_url, timeout=10, trust_env=False) as gateway_client:
            while time.time() < deadline:
                result = gateway_client.get("/pay/getOrder", params={"orderId": order_id}).json()
                final_state = result["data"]["state"]
                if final_state == 1:
                    break
                time.sleep(0.25)
        assert final_state == 1, final_state
        with state.lock:
            callback = state.notifications[-1]
        assert callback["payId"] == pay_id and callback["price"] == "10.00"
        assert callback["sign"] == hashlib.md5(
            (
                DEV_MID
                + pay_id
                + param
                + typ
                + "10.00"
                + "10.00"
                + DEV_KEY
            ).encode("utf-8")
        ).hexdigest()
        record(
            "异步回调并确认",
            "worker 向本地商户服务器发送GET 回调，商户验签后返回 success；查询 state 从 2 变为 1",
            callback=callback,
        )

        # 7. 重启管理服务，用统一控制台看到支付并调用网关退款。
        management_process = start(
            "management",
            ["-m", "uvicorn", "app.management.main:app", "--host", "127.0.0.1", "--port", str(management_port)],
        )
        wait_http(management_url + "/readyz")
        with httpx.Client(base_url=management_url, timeout=15, trust_env=False) as mgmt:
            login = mgmt.post(
                "/api/auth/login",
                json={"email": DEV_MERCHANT_EMAIL, "password": DEV_MERCHANT_PASSWORD},
            )
            assert login.status_code == 200, login.text
            csrf = login.json()["csrf_token"]
            found = mgmt.get("/api/console/payments", params={"q": pay_id}).json()
            assert found["total"] == 1, found
            item = found["items"][0]
            assert item["status"] == "succeeded"
            payment_id = item["id"]
            detail = mgmt.get(f"/api/console/payments/{payment_id}").json()["payment"]
            assert detail["amount"] == 1000 and detail["commission_amount"] == 20
            assert detail["order_amount"] == 1000
            assert detail["qrcode_public_id"] and detail["qrcode_name"] == "E2E收款码"
            assert detail["qr_mode"] == "any"
            assert detail["notifications"][0]["status"] == "delivered"
            record(
                "管理端查询",
                f"控制台看到已支付订单 {item['order_no']}，金额 ¥10.00，平台佣金 ¥0.20，通知已送达",
            )
            refund_response = mgmt.post(
                f"/api/console/payments/{payment_id}/refunds",
                headers={"X-CSRF-Token": csrf},
                json={"amount": 300, "reason": "E2E 部分退款"},
            )
            assert refund_response.status_code == 200, refund_response.text
            refund = refund_response.json()["refund"]
            assert refund["status"] == "failed" and refund["amount"] == 300
            assert "不支持在线退款" in refund["failure_reason"]
            detail_after = mgmt.get(f"/api/console/payments/{payment_id}").json()["payment"]
            assert detail_after["refunded_amount"] == 0
            assert len(detail_after["refunds"]) == 1
            record(
                "个人码退款明确失败",
                "管理端发起退款后返回 failed，未伪造线上退款成功，已退金额仍为 0",
            )

            with httpx.Client(base_url=gateway_url, timeout=15, trust_env=False) as gateway_client:
                # 8. AppPush 确认订单，并验证商户端 AppPush 监控可查询到自己的记录。
                app_push_order_no = "E2E-APPPUSH-" + str(int(time.time()))
                app_push_price = "6.60"
                app_push_param = "apppush"
                app_push_type = "1"
                app_push_sign = hashlib.md5(
                    (
                        DEV_MID
                        + app_push_order_no
                        + app_push_param
                        + app_push_type
                        + app_push_price
                        + DEV_KEY
                    ).encode("utf-8")
                ).hexdigest()
                app_push_created = gateway_client.get(
                    "/pay/createOrder",
                    params={
                        "mid": DEV_MID,
                        "payId": app_push_order_no,
                        "param": app_push_param,
                        "type": app_push_type,
                        "price": app_push_price,
                        "sign": app_push_sign,
                    },
                )
                assert app_push_created.status_code == 200, app_push_created.text
                app_push_created_json = app_push_created.json()
                assert app_push_created_json["code"] == 1, app_push_created_json
                app_push_order_id = app_push_created_json["data"]["orderId"]

                push_ts = str(int(time.time()))
                push_sign = hashlib.md5(
                    (
                        app_push_type
                        + app_push_price
                        + push_ts
                        + DEV_KEY
                    ).encode("utf-8")
                ).hexdigest()
                pushed = gateway_client.post(
                    "/appPush",
                    data={
                        "id": DEV_MID,
                        "t": push_ts,
                        "type": app_push_type,
                        "price": app_push_price,
                        "sign": push_sign,
                    },
                )
                assert pushed.status_code == 200, pushed.text
                assert pushed.json()["code"] == 1, pushed.text

                deadline = time.time() + 20
                app_push_item = None
                while time.time() < deadline:
                    listing = mgmt.get(
                        "/api/console/app-push",
                        params={"keyword": app_push_order_no},
                    ).json()
                    app_push_item = next(
                        (
                            item
                            for item in listing.get("items", [])
                            if item["merchant_order_no"] == app_push_order_no
                        ),
                        None,
                    )
                    with state.lock:
                        callback_seen = any(
                            item.get("payId") == app_push_order_no
                            for item in state.notifications
                        )
                    if (
                        app_push_item
                        and app_push_item["notification_status"] == "delivered"
                        and callback_seen
                    ):
                        break
                    time.sleep(0.25)
                assert app_push_item is not None, "商户 AppPush 监控未查到本商户记录"
                assert app_push_item["outcome"] == "accepted"
                assert app_push_item["notification_status"] == "delivered"
                app_push_detail = mgmt.get(
                    f"/api/console/app-push/{app_push_item['id']}"
                ).json()
                assert app_push_detail["request"]["params"]["sign"] == push_sign
                assert app_push_detail["payment"]["merchant_order_no"] == app_push_order_no
                assert app_push_detail["payment"]["status"] == "succeeded"
                assert app_push_detail["notification"]["status"] == "delivered"
                assert app_push_detail["notification_attempts"][0]["success"] is True
                app_push_summary = mgmt.get("/api/console/app-push/summary").json()
                assert app_push_summary["total"] == 2
                assert app_push_summary["accepted"] == 2

                deadline = time.time() + 15
                final_order_state = None
                while time.time() < deadline:
                    result = gateway_client.get(
                        "/pay/getOrder", params={"orderId": app_push_order_id}
                    ).json()
                    final_order_state = result["data"]["state"]
                    if final_order_state == 1:
                        break
                    time.sleep(0.25)
                assert final_order_state == 1, final_order_state
                record(
                    "AppPush 确认与商户监控",
                    f"接口创建 ¥{app_push_price} 订单并由 /appPush 确认收款；worker 投递回调后 state=1；商户控制台 AppPush 监控查到 accepted 记录、数据包和已送达通知",
                    app_push_order_id=app_push_order_id,
                    app_push_log_id=app_push_item["id"],
                )

        report.update(
            {
                "ok": True,
                "finished_at": _utc_now(),
                "gateway_url": gateway_url,
                "management_url": management_url,
                "callback_url": callback_url,
                "order": {
                    "order_id": order_id,
                    "merchant_order_no": pay_id,
                    "amount": 1000,
                    "refunded_amount": 0,
                    "commission_amount": 20,
                    "state_before_worker": 2,
                    "state_after_callback": 1,
                },
                "callback": callback,
                "management_down_during_payment": True,
                "app_push": {
                    "merchant_order_no": app_push_order_no,
                    "order_id": app_push_order_id,
                    "app_push_log_id": app_push_item["id"],
                    "notification_status": app_push_item["notification_status"],
                },
            }
        )
    except Exception as exc:
        report.update({"ok": False, "error": f"{type(exc).__name__}: {exc}", "finished_at": _utc_now()})
        raise
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
        for proc in processes:
            try:
                proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=4)
        for log in log_files:
            log.close()
        callback_server.shutdown()
        callback_server.server_close()
        report_path = DATA / "e2e_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[E2E] 报告已写入 {report_path}")
    return report


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("WM_E2E_DATABASE_URL", "sqlite:///./data/e2e_simulation.db"),
        help="隔离的 _e2e 数据库连接串；默认使用 backend/data/e2e_simulation.db",
    )
    args = parser.parse_args()
    run(args.database_url)
