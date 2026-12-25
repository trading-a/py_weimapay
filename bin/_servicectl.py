#!/usr/bin/env python3
"""微码支付跨平台进程控制器（Windows / Linux 共用实现）。

作用：为 bin 下各进程脚本提供启停、重启、状态、日志、构建和初始化操作。

用法（正常使用请调用 bin 下的进程入口）：
    Windows:  bin\\gateway.cmd start
    Linux:    ./bin/gateway.sh start

直接调用格式：
    python bin/_servicectl.py <service> <action> [options]

service: gateway | management | platform-admin | worker | ocr | all | migrate
action:  start | stop | restart | status | logs | build | init
         （build 适用于 management/platform-admin，init 适用于 platform-admin）
         （all 支持 start/stop/restart/status/logs，用于一键操作全部进程）
options: --env-file FILE、--timeout SECONDS、--json、
         -n/--lines N、-f/--follow

环境变量：
    WM_RUNTIME_DIR  运行状态和日志目录，默认 <repo>/runtime
    WM_PYTHON       仅由 .cmd/.sh 入口读取，用于选择部署 Python

状态文件和锁存放在 runtime/run，日志存放在 runtime/logs。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psutil


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNTIME_DIR = REPO_ROOT / "runtime"
DEFAULT_READY_TIMEOUT = 30.0
DEFAULT_STOP_TIMEOUT = 10.0
LOCK_TIMEOUT = 10.0
WORKER_STABILITY_SECONDS = 0.8
LOG_KEEP = 20
HEALTH_TIMEOUT = 1.5

_WINDOWS_GRACEFUL_SIGNAL_HELPER = r"""
import ctypes
import sys
import time

kernel32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
kernel32.FreeConsole()
if not kernel32.AttachConsole(pid):
    raise SystemExit(2)
kernel32.SetConsoleCtrlHandler(None, 1)
if not kernel32.GenerateConsoleCtrlEvent(1, pid):
    raise SystemExit(3)
time.sleep(0.2)
"""
# Windows 服务在独立隐藏控制台运行。停止时由这个短时辅助进程附加到
# 目标控制台并发送 CTRL_BREAK，让 Uvicorn 等进程有机会正常收尾。


class ServiceControlError(RuntimeError):
    """An expected operational error that should be shown without a traceback."""


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    argv: tuple[str, ...]
    cwd: Path
    port: int | None = None
    health_path: str | None = None
    frontend_dir: Path | None = None

    @property
    def health_url(self) -> str | None:
        if not self.port or not self.health_path:
            return None
        return f"http://127.0.0.1:{self.port}{self.health_path}"


def _gateway_bind_host(env: dict[str, str] | None = None) -> str:
    return _configured_bind_host(
        env,
        "WM_GATEWAY_BIND_HOST",
        env_file=REPO_ROOT / "backend" / ".env",
    )


def _configured_bind_host(
    env: dict[str, str] | None,
    variable: str,
    default: str = "127.0.0.1",
    env_file: Path | None = None,
) -> str:
    value = (env or {}).get(variable, "").strip()
    if value:
        return value
    configured = os.environ.get(variable, "").strip()
    if configured:
        return configured
    if env_file is None:
        return default
    try:
        from dotenv import dotenv_values

        if env_file.is_file():
            value = (dotenv_values(env_file).get(variable) or "").strip()
            if value:
                return value
    except (ImportError, OSError):
        pass
    return default


def build_service_specs(
    python: str | None = None, env: dict[str, str] | None = None
) -> dict[str, ServiceSpec]:
    executable = python or sys.executable
    backend = REPO_ROOT / "backend"
    platform_backend = REPO_ROOT / "platform_admin" / "backend"
    return {
        "gateway": ServiceSpec(
            name="gateway",
            argv=(
                executable,
                "-m",
                "uvicorn",
                "app.gateway.main:app",
                "--host",
                _gateway_bind_host(env),
                "--port",
                "8001",
                "--proxy-headers",
                "--forwarded-allow-ips",
                "127.0.0.1",
            ),
            cwd=backend,
            port=8001,
            health_path="/readyz",
        ),
        "management": ServiceSpec(
            name="management",
            argv=(
                executable,
                "-m",
                "uvicorn",
                "app.management.main:app",
                "--host",
                _configured_bind_host(
                    env,
                    "WM_MANAGEMENT_BIND_HOST",
                    env_file=backend / ".env",
                ),
                "--port",
                "8000",
                "--proxy-headers",
                "--forwarded-allow-ips",
                "127.0.0.1",
            ),
            cwd=backend,
            port=8000,
            health_path="/readyz",
            frontend_dir=REPO_ROOT / "frontend",
        ),
        "platform-admin": ServiceSpec(
            name="platform-admin",
            argv=(
                executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                _configured_bind_host(
                    env,
                    "WM_PLATFORM_ADMIN_BIND_HOST",
                    env_file=platform_backend / ".env",
                ),
                "--port",
                "8100",
            ),
            cwd=platform_backend,
            port=8100,
            health_path="/ready",
            frontend_dir=REPO_ROOT / "platform_admin" / "frontend",
        ),
        "worker": ServiceSpec(
            name="worker",
            argv=(executable, "-m", "app.cli", "worker"),
            cwd=backend,
        ),
        "ocr": ServiceSpec(
            name="ocr",
            argv=(
                executable,
                "-m",
                "uvicorn",
                "ocr_service.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8890",
            ),
            cwd=REPO_ROOT,
            port=8890,
            health_path="/health",
        ),
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _runtime_dir(env: dict[str, str]) -> Path:
    raw = env.get("WM_RUNTIME_DIR", "").strip()
    return Path(raw).expanduser().resolve() if raw else DEFAULT_RUNTIME_DIR


def _state_path(runtime: Path, name: str) -> Path:
    return runtime / "run" / f"{name}.json"


def _lock_path(runtime: Path, name: str) -> Path:
    return runtime / "run" / f"{name}.lock"


def _log_dir(runtime: Path, name: str) -> Path:
    return runtime / "logs" / name


def _read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _remove_state(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _process_alive(process: psutil.Process) -> bool:
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _owned_process(state: dict | None) -> psutil.Process | None:
    if not state:
        return None
    try:
        pid = int(state["pid"])
        recorded_start = float(state["create_time"])
        process = psutil.Process(pid)
        if abs(process.create_time() - recorded_start) > 1.0:
            return None
        return process if _process_alive(process) else None
    except (KeyError, TypeError, ValueError, psutil.Error):
        return None


def _load_env_file(path_text: str | None) -> dict[str, str]:
    env = os.environ.copy()
    if not path_text:
        return env
    path = Path(path_text).expanduser().resolve()
    if not path.is_file():
        raise ServiceControlError(f"环境文件不存在：{path}")
    try:
        from dotenv import dotenv_values
    except ImportError as exc:
        raise ServiceControlError("缺少 python-dotenv，请先安装项目依赖") from exc
    for key, value in dotenv_values(path).items():
        if value is not None:
            env.setdefault(key, value)
    return env


def _configured_environment(spec: ServiceSpec, env: dict[str, str]) -> str:
    value = env.get("WM_ENV")
    if value:
        return value
    try:
        from dotenv import dotenv_values

        for path in (spec.cwd / ".env", spec.cwd.parent / ".env"):
            if path.is_file():
                file_value = dotenv_values(path).get("WM_ENV")
                if file_value:
                    return file_value
    except ImportError:
        pass
    return "standalone" if spec.name == "ocr" else "development"


@contextmanager
def _service_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
    deadline = time.monotonic() + LOCK_TIMEOUT
    locked = False
    try:
        while True:
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise ServiceControlError("另一个服务运维操作正在进行，请稍后重试") from exc
                time.sleep(0.1)
        yield
    finally:
        if locked:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def _port_in_use(port: int) -> bool:
    try:
        for connection in psutil.net_connections(kind="tcp"):
            if (
                connection.status == psutil.CONN_LISTEN
                and connection.laddr
                and connection.laddr.port == port
            ):
                return True
    except (psutil.Error, OSError):
        pass
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def _wait_port_free(port: int | None, timeout: float = 3.0) -> bool:
    if port is None:
        return True
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _port_in_use(port):
            return True
        time.sleep(0.1)
    return not _port_in_use(port)


def _http_probe(url: str, timeout: float = HEALTH_TIMEOUT) -> tuple[bool | None, int | None]:
    request = Request(url, headers={"User-Agent": "weimapay-servicectl/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
    except HTTPError as exc:
        status = exc.code
    except (URLError, TimeoutError, OSError):
        return None, None
    return 200 <= status < 300, status


def _ensure_frontend(spec: ServiceSpec) -> None:
    if not spec.frontend_dir:
        return
    if not (spec.frontend_dir / "dist" / "index.html").is_file():
        script = f"{spec.name}{'.cmd' if os.name == 'nt' else '.sh'}"
        raise ServiceControlError(
            f"前端尚未构建：{spec.frontend_dir / 'dist'}；请先执行 bin/{script} build"
        )


def _log_files(directory: Path) -> list[Path]:
    return sorted(directory.glob("*.log"), key=lambda path: path.name)


def _new_log_file(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return directory / f"{stamp}.log"


def _prune_logs(directory: Path) -> None:
    files = _log_files(directory)
    for path in files[:-LOG_KEEP]:
        try:
            path.unlink()
        except OSError:
            pass


def _tail_bytes(path: Path, lines: int, block_size: int = 8192) -> bytes:
    lines = max(lines, 1)
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        position = handle.tell()
        data = b""
        while position > 0:
            step = min(block_size, position)
            position -= step
            handle.seek(position)
            data = handle.read(step) + data
            if data.count(b"\n") > lines:
                break
    return b"".join(data.splitlines(keepends=True)[-lines:])


def _print_log_tail(path: Path | None, lines: int = 40) -> None:
    if path is None or not path.is_file():
        return
    text = _tail_bytes(path, lines).decode("utf-8", errors="replace")
    if text:
        print("---- 最近日志 ----", file=sys.stderr)
        print(text, file=sys.stderr, end="" if text.endswith("\n") else "\n")


def _wait_until_dead(process: psutil.Process, timeout: float) -> bool:
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        if not _process_alive(process):
            return True
        time.sleep(0.1)
    return not _process_alive(process)


def _signal_graceful(process: psutil.Process) -> bool:
    if not _process_alive(process):
        return True
    try:
        if os.name == "nt":
            completed = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    _WINDOWS_GRACEFUL_SIGNAL_HELPER,
                    str(process.pid),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            return completed.returncode == 0
        else:
            process_group = os.getpgid(process.pid)
            if process_group == process.pid:
                os.killpg(process_group, signal.SIGTERM)
            else:
                os.kill(process.pid, signal.SIGTERM)
        return True
    except (OSError, psutil.Error, subprocess.SubprocessError):
        return False


def _force_terminate(process: psutil.Process) -> None:
    try:
        children = process.children(recursive=True)
    except psutil.Error:
        children = []
    if os.name != "nt":
        try:
            if os.getpgid(process.pid) == process.pid:
                os.killpg(process.pid, signal.SIGKILL)
                return
        except OSError:
            pass
    for child in children:
        try:
            child.kill()
        except psutil.Error:
            pass
    try:
        process.kill()
    except psutil.Error:
        pass


def _stop_process(process: psutil.Process, timeout: float) -> bool:
    graceful = _signal_graceful(process)
    if graceful and _wait_until_dead(process, timeout):
        return True
    _force_terminate(process)
    return _wait_until_dead(process, max(2.0, min(timeout, 5.0)))


def _child_environment(env: dict[str, str]) -> dict[str, str]:
    child = env.copy()
    child["PYTHONUNBUFFERED"] = "1"
    child["PYTHONUTF8"] = "1"
    return child


def _wait_ready(
    spec: ServiceSpec, process: psutil.Process, timeout: float
) -> tuple[bool, str]:
    started = time.monotonic()
    deadline = started + max(0.1, timeout)
    while True:
        if not _process_alive(process):
            return False, "进程已退出"
        if spec.health_url:
            healthy, status = _http_probe(spec.health_url)
            if healthy is True:
                return True, f"健康检查通过（HTTP {status}）"
        elif time.monotonic() - started >= WORKER_STABILITY_SECONDS:
            return True, "进程存活"
        if time.monotonic() >= deadline:
            return False, "等待就绪超时"
        time.sleep(0.25)


def start_service(
    spec: ServiceSpec,
    runtime: Path,
    env: dict[str, str],
    timeout: float | None = None,
) -> int:
    timeout = DEFAULT_READY_TIMEOUT if timeout is None else timeout
    lock_file = _lock_path(runtime, spec.name)
    state_path = _state_path(runtime, spec.name)
    log_dir = _log_dir(runtime, spec.name)
    with _service_lock(lock_file):
        state = _read_json(state_path)
        existing = _owned_process(state)
        if existing is not None:
            if spec.health_url:
                healthy = _http_probe(spec.health_url)[0]
                if healthy is not True:
                    print(
                        f"{spec.name}: 进程已存在但健康检查未通过（pid={existing.pid}）；"
                        "请查看日志或 restart",
                        file=sys.stderr,
                    )
                    return 1
            print(f"{spec.name}: 已在运行（pid={existing.pid}）")
            return 0
        if state_path.exists():
            _remove_state(state_path)

        if not spec.cwd.is_dir():
            print(f"{spec.name}: 工作目录不存在：{spec.cwd}", file=sys.stderr)
            return 1
        try:
            _ensure_frontend(spec)
        except ServiceControlError as exc:
            print(f"{spec.name}: {exc}", file=sys.stderr)
            return 1
        if spec.port is not None and _port_in_use(spec.port):
            print(
                f"{spec.name}: 端口 {spec.port} 已被其他进程占用，未启动",
                file=sys.stderr,
            )
            return 1

        log_path = _new_log_file(log_dir)
        child_env = _child_environment(env)
        creationflags = 0
        popen_kwargs: dict = {
            "cwd": str(spec.cwd),
            "env": child_env,
            "stdin": subprocess.DEVNULL,
            "start_new_session": os.name != "nt",
        }
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NEW_CONSOLE
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            popen_kwargs["startupinfo"] = startupinfo
        try:
            with log_path.open("ab") as log_handle:
                log_handle.write(
                    f"=== {_now_iso()} start {spec.name} ===\n".encode("utf-8")
                )
                log_handle.flush()
                popen_kwargs["stdout"] = log_handle
                popen_kwargs["stderr"] = subprocess.STDOUT
                if os.name == "nt":
                    popen_kwargs["creationflags"] = creationflags
                child = subprocess.Popen(list(spec.argv), **popen_kwargs)
        except OSError as exc:
            print(f"{spec.name}: 启动失败：{exc}", file=sys.stderr)
            return 1

        try:
            process = psutil.Process(child.pid)
            create_time = process.create_time()
        except psutil.Error:
            child.poll()
            print(f"{spec.name}: 启动后进程立即退出", file=sys.stderr)
            _print_log_tail(log_path)
            return 1

        state_data = {
            "service": spec.name,
            "pid": child.pid,
            "create_time": create_time,
            "started_at": _now_iso(),
            "environment": _configured_environment(spec, env),
            "port": spec.port,
            "health_url": spec.health_url,
            "cwd": str(spec.cwd),
            "argv": list(spec.argv),
            "log_file": str(log_path),
        }
        _write_json(state_path, state_data)
        ready, detail = _wait_ready(spec, process, timeout)
        if not ready:
            print(f"{spec.name}: {detail}；启动失败", file=sys.stderr)
            stopped = _stop_process(process, min(timeout, 5.0))
            if stopped:
                _wait_port_free(spec.port)
                _remove_state(state_path)
            _print_log_tail(log_path)
            return 1 if stopped else 2

        state_data["ready_at"] = _now_iso()
        _write_json(state_path, state_data)
        _prune_logs(log_dir)
        print(f"{spec.name}: 已启动（pid={child.pid}，{detail}）")
        return 0


def stop_service(
    spec: ServiceSpec,
    runtime: Path,
    env: dict[str, str],
    timeout: float | None = None,
) -> int:
    del env
    timeout = DEFAULT_STOP_TIMEOUT if timeout is None else timeout
    lock_file = _lock_path(runtime, spec.name)
    state_path = _state_path(runtime, spec.name)
    with _service_lock(lock_file):
        state = _read_json(state_path)
        process = _owned_process(state)
        if process is None:
            if state_path.exists():
                _remove_state(state_path)
            print(f"{spec.name}: 未运行")
            return 0
        pid = process.pid
        if not _stop_process(process, timeout):
            print(f"{spec.name}: 停止失败，进程仍在运行（pid={pid}）", file=sys.stderr)
            return 1
        _remove_state(state_path)
        if not _wait_port_free(spec.port):
            print(f"{spec.name}: 进程已停止，但端口 {spec.port} 仍被占用", file=sys.stderr)
            return 1
        print(f"{spec.name}: 已停止（pid={pid}）")
        return 0


def restart_service(
    spec: ServiceSpec,
    runtime: Path,
    env: dict[str, str],
    timeout: float | None = None,
) -> int:
    stop_timeout = DEFAULT_STOP_TIMEOUT if timeout is None else timeout
    if stop_service(spec, runtime, env, timeout=stop_timeout) != 0:
        return 1
    return start_service(spec, runtime, env, timeout=timeout)


def service_status(
    spec: ServiceSpec, runtime: Path, env: dict[str, str]
) -> tuple[int, dict]:
    state_path = _state_path(runtime, spec.name)
    state = _read_json(state_path)
    process = _owned_process(state)
    if state_path.exists() and process is None:
        _remove_state(state_path)

    if process is None:
        port_in_use = bool(spec.port and _port_in_use(spec.port))
        result = {
            "service": spec.name,
            "status": "stopped",
            "healthy": False,
            "pid": None,
            "port": spec.port,
            "health_url": spec.health_url,
            "http_status": None,
            "environment": _configured_environment(spec, env),
            "started_at": None,
            "uptime_seconds": None,
            "log_file": None,
            "port_in_use": port_in_use,
        }
        return 1, result

    healthy = True
    http_status: int | None = None
    if spec.health_url:
        healthy_value, http_status = _http_probe(spec.health_url)
        healthy = healthy_value is True
    result = {
        "service": spec.name,
        "status": "running",
        "healthy": healthy,
        "pid": process.pid,
        "port": spec.port,
        "health_url": spec.health_url,
        "http_status": http_status,
        "environment": (state or {}).get("environment")
        or _configured_environment(spec, env),
        "started_at": (state or {}).get("started_at"),
        "uptime_seconds": max(0, int(time.time() - process.create_time())),
        "log_file": (state or {}).get("log_file"),
        "port_in_use": bool(spec.port),
    }
    return (0 if healthy else 2), result


def all_service_status(
    specs: dict[str, ServiceSpec], runtime: Path, env: dict[str, str]
) -> tuple[int, list[dict]]:
    """Collect every service status; 0=all healthy, 2=unhealthy beats 1=stopped."""
    statuses: list[dict] = []
    exit_code = 0
    for spec in specs.values():
        code, status = service_status(spec, runtime, env)
        statuses.append(status)
        if code == 2:
            exit_code = 2
        elif code == 1 and exit_code == 0:
            exit_code = 1
    return exit_code, statuses


def _status_line(status: dict) -> str:
    service = status["service"]
    if status["status"] == "stopped":
        suffix = "，但端口仍被占用" if status.get("port_in_use") else ""
        return f"{service}: STOPPED{suffix}"
    health = "healthy" if status["healthy"] else "UNHEALTHY"
    parts = [
        service,
        "RUNNING",
        health,
        f"pid={status['pid']}",
        f"env={status.get('environment') or 'unknown'}",
    ]
    if status.get("port"):
        parts.append(f"port={status['port']}")
    if status.get("http_status") is not None:
        parts.append(f"http={status['http_status']}")
    if status.get("uptime_seconds") is not None:
        parts.append(f"uptime={status['uptime_seconds']}s")
    return " ".join(parts)


def _latest_log(spec: ServiceSpec, runtime: Path) -> Path | None:
    state = _read_json(_state_path(runtime, spec.name))
    if _owned_process(state) is not None:
        recorded = (state or {}).get("log_file")
        if recorded and Path(recorded).is_file():
            return Path(recorded)
    files = _log_files(_log_dir(runtime, spec.name))
    return files[-1] if files else None


def show_logs(
    spec: ServiceSpec,
    runtime: Path,
    *,
    lines: int,
    follow: bool,
) -> int:
    if lines < 1:
        print("日志行数必须大于 0", file=sys.stderr)
        return 1
    path = _latest_log(spec, runtime)
    if path is None:
        print(f"{spec.name}: 暂无日志", file=sys.stderr)
        return 1
    data = _tail_bytes(path, lines)
    sys.stdout.write(data.decode("utf-8", errors="replace"))
    sys.stdout.flush()
    if not follow:
        return 0
    print(f"follow {path}", file=sys.stderr, flush=True)
    offset = path.stat().st_size
    try:
        while True:
            time.sleep(0.4)
            latest = _latest_log(spec, runtime) or path
            if latest != path:
                path = latest
                offset = 0
            size = path.stat().st_size
            if size < offset:
                offset = 0
            if size > offset:
                with path.open("rb") as handle:
                    handle.seek(offset)
                    chunk = handle.read()
                    offset = handle.tell()
                sys.stdout.write(chunk.decode("utf-8", errors="replace"))
                sys.stdout.flush()
    except KeyboardInterrupt:
        return 0


def _print_prefixed_log(name: str, data: bytes) -> None:
    if not data:
        return
    for line in data.decode("utf-8", errors="replace").splitlines():
        print(f"[{name}] {line}")
    sys.stdout.flush()


def show_all_logs(
    specs: dict[str, ServiceSpec],
    runtime: Path,
    *,
    lines: int,
    follow: bool,
) -> int:
    if lines < 1:
        print("日志行数必须大于 0", file=sys.stderr)
        return 1
    paths: dict[str, Path | None] = {}
    offsets: dict[str, int] = {}
    for spec in specs.values():
        path = _latest_log(spec, runtime)
        paths[spec.name] = path
        if path is None:
            print(f"[{spec.name}] （暂无日志）")
            offsets[spec.name] = 0
            continue
        _print_prefixed_log(spec.name, _tail_bytes(path, lines))
        offsets[spec.name] = path.stat().st_size
    if not follow:
        return 0
    print("正在跟随全部服务日志，按 Ctrl+C 退出...", file=sys.stderr, flush=True)
    try:
        while True:
            time.sleep(0.4)
            for spec in specs.values():
                path = _latest_log(spec, runtime)
                if path is None:
                    continue
                if path != paths.get(spec.name):
                    paths[spec.name] = path
                    offsets[spec.name] = 0
                offset = offsets.get(spec.name, 0)
                try:
                    size = path.stat().st_size
                    if size < offset:
                        offset = 0
                    if size > offset:
                        with path.open("rb") as handle:
                            handle.seek(offset)
                            chunk = handle.read()
                            offset = handle.tell()
                        _print_prefixed_log(spec.name, chunk)
                except OSError:
                    continue
                offsets[spec.name] = offset
    except KeyboardInterrupt:
        return 0


def run_all_command(
    action: str,
    specs: dict[str, ServiceSpec],
    runtime: Path,
    env: dict[str, str],
    *,
    timeout: float | None = None,
    json_output: bool = False,
    lines: int = 100,
    follow: bool = False,
) -> int:
    """Run a lifecycle action over the complete service set."""
    order = list(specs)
    if action == "status":
        exit_code, statuses = all_service_status(specs, runtime, env)
        if json_output:
            print(
                json.dumps(
                    {
                        "status": "healthy" if exit_code == 0 else "attention",
                        "exit_code": exit_code,
                        "services": statuses,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            for status in statuses:
                print(_status_line(status))
            healthy = sum(
                1
                for status in statuses
                if status["status"] == "running" and status["healthy"]
            )
            print(f"---- 服务状态：{healthy}/{len(statuses)} 运行且健康 ----")
        return exit_code

    if action == "logs":
        return show_all_logs(specs, runtime, lines=lines, follow=follow)

    if action not in {"start", "stop", "restart"}:
        raise ServiceControlError(f"all 不支持动作 {action}")
    if json_output:
        raise ServiceControlError("--json 仅用于 status")

    codes: list[int] = []
    if action == "start":
        for name in order:
            codes.append(start_service(specs[name], runtime, env, timeout=timeout))
    elif action == "stop":
        for name in reversed(order):
            codes.append(stop_service(specs[name], runtime, env, timeout=timeout))
    else:
        for name in reversed(order):
            codes.append(stop_service(specs[name], runtime, env, timeout=timeout))
        for name in order:
            codes.append(start_service(specs[name], runtime, env, timeout=timeout))

    failed = any(code != 0 for code in codes)
    if action == "stop":
        stopped = sum(1 for name in order if service_status(specs[name], runtime, env)[1]["status"] == "stopped")
        print(f"---- 已停止 {stopped}/{len(order)} 个服务 ----")
    else:
        statuses = []
        for name in order:
            _code, status = service_status(specs[name], runtime, env)
            statuses.append(status)
            print(_status_line(status))
        healthy = sum(1 for status in statuses if status["healthy"])
        print(f"---- 服务状态：{healthy}/{len(order)} 运行且健康 ----")
    return 1 if failed else 0


def build_frontend(spec: ServiceSpec, runtime: Path, env: dict[str, str]) -> int:
    if not spec.frontend_dir:
        print(f"{spec.name}: 没有前端构建任务", file=sys.stderr)
        return 1
    npm_name = "npm.cmd" if os.name == "nt" else "npm"
    npm = shutil.which(npm_name)
    if not npm:
        print(f"{spec.name}: 找不到 {npm_name}", file=sys.stderr)
        return 1
    temp_dir = runtime / "tmp" / f"build-{spec.name}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    child_env = _child_environment(env)
    child_env["TEMP"] = str(temp_dir)
    child_env["TMP"] = str(temp_dir)
    child_env["TMPDIR"] = str(temp_dir)
    try:
        completed = subprocess.run(
            [npm, "run", "build"],
            cwd=str(spec.frontend_dir),
            env=child_env,
            check=False,
        )
    except OSError as exc:
        print(f"{spec.name}: 前端构建无法启动：{exc}", file=sys.stderr)
        return 1
    if completed.returncode != 0:
        print(f"{spec.name}: 前端构建失败（退出码 {completed.returncode}）", file=sys.stderr)
        return completed.returncode or 1
    print(f"{spec.name}: 前端构建完成")
    return 0


def initialize_platform_admin(env: dict[str, str]) -> int:
    scripts = [
        ("scripts/init_db.py",),
        ("scripts/seed_payment_menus.py",),
        ("scripts/seed_system_configs.py",),
        ("scripts/bootstrap_platform_admin.py",),
    ]
    cwd = REPO_ROOT / "platform_admin" / "backend"
    child_env = _child_environment(env)
    for arguments in scripts:
        completed = subprocess.run(
            [sys.executable, *arguments],
            cwd=str(cwd),
            env=child_env,
            check=False,
        )
        if completed.returncode != 0:
            print(
                f"platform-admin: 初始化失败（{arguments[0]}，退出码 {completed.returncode}）",
                file=sys.stderr,
            )
            return completed.returncode or 1
    print("platform-admin: 初始化完成")
    return 0


def migrate_database(env: dict[str, str]) -> int:
    cwd = REPO_ROOT / "backend"
    child_env = _child_environment(env)
    for config in ("alembic-control.ini", "alembic-gateway.ini"):
        completed = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", config, "upgrade", "head"],
            cwd=str(cwd),
            env=child_env,
            check=False,
        )
        if completed.returncode != 0:
            print(f"数据库迁移失败：{config}", file=sys.stderr)
            return completed.returncode or 1
    print("数据库迁移完成")
    return 0


def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="weimapay-service",
        description="Weimapay 跨平台进程管理入口（由 bin 下各进程脚本调用）",
    )
    parser.add_argument("service", choices=[*build_service_specs(), "all", "migrate"])
    parser.add_argument(
        "action",
        nargs="?",
        choices=("start", "stop", "restart", "status", "logs", "build", "init"),
    )
    parser.add_argument("--env-file", help="将指定 dotenv 文件注入子进程环境")
    parser.add_argument("--timeout", type=float, help="启动就绪或停止等待秒数")
    parser.add_argument("--json", action="store_true", help="status 输出 JSON")
    parser.add_argument("-n", "--lines", type=int, default=100, help="logs 显示的行数")
    parser.add_argument("-f", "--follow", action="store_true", help="持续跟随日志")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    args = _make_parser().parse_args(argv)
    try:
        env = _load_env_file(args.env_file)
        if args.service == "migrate":
            if args.action is not None:
                raise ServiceControlError("migrate 命令不接受动作参数")
            return migrate_database(env)

        specs = build_service_specs(env=env)
        runtime = _runtime_dir(env)
        if args.service == "all":
            action = args.action or "status"
            return run_all_command(
                action,
                specs,
                runtime,
                env,
                timeout=args.timeout,
                json_output=args.json,
                lines=args.lines,
                follow=args.follow,
            )

        spec = specs[args.service]
        action = args.action or "status"
        if action == "build":
            if not spec.frontend_dir:
                raise ServiceControlError(f"{spec.name} 没有前端构建任务")
            if args.timeout is not None:
                raise ServiceControlError("build 不接受 --timeout")
            return build_frontend(spec, _runtime_dir(env), env)
        if action == "init":
            if spec.name != "platform-admin":
                raise ServiceControlError(f"{spec.name} 不支持 init")
            return initialize_platform_admin(env)

        if action == "start":
            return start_service(spec, runtime, env, timeout=args.timeout)
        if action == "stop":
            return stop_service(spec, runtime, env, timeout=args.timeout)
        if action == "restart":
            return restart_service(spec, runtime, env, timeout=args.timeout)
        if action == "status":
            code, result = service_status(spec, runtime, env)
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _status_line(result))
            return code
        if action == "logs":
            return show_logs(spec, runtime, lines=args.lines, follow=args.follow)
        raise ServiceControlError(f"{spec.name} 不支持动作 {action}")
    except ServiceControlError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
