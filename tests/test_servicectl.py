from __future__ import annotations

import importlib.util
import json
import os
import socket
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "bin" / "_servicectl.py"
_module_spec = importlib.util.spec_from_file_location("weimapay_servicectl_test", MODULE_PATH)
assert _module_spec and _module_spec.loader
servicectl = importlib.util.module_from_spec(_module_spec)
sys.modules[_module_spec.name] = servicectl
_module_spec.loader.exec_module(servicectl)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _http_service(tmp_path: Path, name: str, port: int | None = None):
    port = port or _free_port()
    script = tmp_path / f"{name}_server.py"
    script.write_text(
        "\n".join(
            [
                "import sys",
                "from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer",
                "print('dummy-ready', flush=True)",
                "class Handler(BaseHTTPRequestHandler):",
                "    def do_GET(self):",
                "        self.send_response(200)",
                "        self.end_headers()",
                "        self.wfile.write(b'ok')",
                "    def log_message(self, *args):",
                "        pass",
                "class Server(ThreadingHTTPServer):",
                "    allow_reuse_address = True",
                "Server(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return servicectl.ServiceSpec(
        name=name,
        argv=(sys.executable, "-u", str(script), str(port)),
        cwd=tmp_path,
        port=port,
        health_path="/",
    )


def test_service_lifecycle_status_restart_and_logs(tmp_path, capsys):
    runtime = tmp_path / "runtime"
    spec = _http_service(tmp_path, "dummy")
    env = os.environ.copy()

    assert servicectl.start_service(spec, runtime, env, timeout=8) == 0
    code, status = servicectl.service_status(spec, runtime, env)
    assert code == 0, status
    assert status["status"] == "running" and status["healthy"] is True
    first_pid = status["pid"]

    assert servicectl.start_service(spec, runtime, env, timeout=8) == 0
    assert servicectl.service_status(spec, runtime, env)[1]["pid"] == first_pid
    capsys.readouterr()
    assert servicectl.show_logs(spec, runtime, lines=50, follow=False) == 0
    assert "dummy-ready" in capsys.readouterr().out

    assert servicectl.restart_service(spec, runtime, env, timeout=5) == 0
    code, status = servicectl.service_status(spec, runtime, env)
    assert code == 0 and status["pid"] != first_pid

    assert servicectl.stop_service(spec, runtime, env, timeout=3) == 0
    code, status = servicectl.service_status(spec, runtime, env)
    assert code == 1 and status["status"] == "stopped"
    assert status["port_in_use"] is False
    assert servicectl.stop_service(spec, runtime, env, timeout=3) == 0


def test_failed_start_cleans_state_and_shows_log(tmp_path, capsys):
    runtime = tmp_path / "runtime"
    spec = servicectl.ServiceSpec(
        name="broken",
        argv=(sys.executable, "-u", "-c", "print('startup-boom', flush=True); raise SystemExit(3)"),
        cwd=tmp_path,
    )
    assert servicectl.start_service(spec, runtime, os.environ.copy(), timeout=3) == 1
    assert not (runtime / "run" / "broken.json").exists()
    capsys.readouterr()
    assert servicectl.show_logs(spec, runtime, lines=20, follow=False) == 0
    assert "startup-boom" in capsys.readouterr().out


def test_stale_pid_is_not_trusted_or_killed(tmp_path):
    runtime = tmp_path / "runtime"
    run_dir = runtime / "run"
    run_dir.mkdir(parents=True)
    state_path = run_dir / "stale.json"
    state = {
        "service": "stale",
        "pid": os.getpid(),
        "create_time": 0.0,
        "started_at": "2000-01-01T00:00:00+00:00",
    }
    spec = servicectl.ServiceSpec(
        name="stale",
        argv=(sys.executable, "-c", "pass"),
        cwd=tmp_path,
    )
    state_path.write_text(json.dumps(state), encoding="utf-8")
    code, status = servicectl.service_status(spec, runtime, os.environ.copy())
    assert code == 1 and status["status"] == "stopped"
    assert not state_path.exists()

    state_path.write_text(json.dumps(state), encoding="utf-8")
    assert servicectl.stop_service(spec, runtime, os.environ.copy(), timeout=1) == 0
    assert not state_path.exists()


def test_port_conflict_fails_without_touching_listener(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        spec = _http_service(tmp_path, "busy", port=port)
        runtime = tmp_path / "runtime"

        assert servicectl.start_service(spec, runtime, os.environ.copy(), timeout=1) == 1
        assert not (runtime / "run" / "busy.json").exists()
        assert servicectl._port_in_use(port) is True


def test_start_rejects_missing_frontend_build(tmp_path):
    runtime = tmp_path / "runtime"
    spec = servicectl.ServiceSpec(
        name="web",
        argv=(sys.executable, "-c", "pass"),
        cwd=tmp_path,
        port=_free_port(),
        health_path="/",
        frontend_dir=tmp_path / "frontend",
    )
    assert servicectl.start_service(spec, runtime, os.environ.copy(), timeout=1) == 1
    assert not (runtime / "run" / "web.json").exists()


def test_lock_rejects_concurrent_owner_and_env_file_does_not_override_os(tmp_path, monkeypatch):
    monkeypatch.setattr(servicectl, "LOCK_TIMEOUT", 0.2)
    lock_path = tmp_path / "service.lock"
    with servicectl._service_lock(lock_path):
        with pytest.raises(servicectl.ServiceControlError):
            with servicectl._service_lock(lock_path):
                pass

    env_file = tmp_path / "service.env"
    env_file.write_text("WM_ENV=production\nFROM_FILE=yes\n", encoding="utf-8")
    monkeypatch.setenv("WM_ENV", "development")
    monkeypatch.delenv("FROM_FILE", raising=False)
    env = servicectl._load_env_file(str(env_file))
    assert env["WM_ENV"] == "development"
    assert env["FROM_FILE"] == "yes"


def test_gateway_listen_host_is_configurable(monkeypatch):
    monkeypatch.setenv("WM_GATEWAY_BIND_HOST", "0.0.0.0")
    argv = list(servicectl.build_service_specs()["gateway"].argv)
    assert argv[argv.index("--host") + 1] == "0.0.0.0"


def test_management_and_platform_admin_listen_hosts_are_configurable(monkeypatch):
    monkeypatch.setenv("WM_MANAGEMENT_BIND_HOST", "0.0.0.0")
    monkeypatch.setenv("WM_PLATFORM_ADMIN_BIND_HOST", "0.0.0.0")
    specs = servicectl.build_service_specs()
    for name in ("management", "platform-admin"):
        argv = list(specs[name].argv)
        assert argv[argv.index("--host") + 1] == "0.0.0.0"


def test_configured_bind_host_prefers_explicit_env_and_falls_back_to_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("WM_MANAGEMENT_BIND_HOST=0.0.0.0\n", encoding="utf-8")
    monkeypatch.delenv("WM_MANAGEMENT_BIND_HOST", raising=False)
    assert (
        servicectl._configured_bind_host(
            {}, "WM_MANAGEMENT_BIND_HOST", env_file=env_file
        )
        == "0.0.0.0"
    )
    assert (
        servicectl._configured_bind_host(
            {"WM_MANAGEMENT_BIND_HOST": "127.0.0.1"},
            "WM_MANAGEMENT_BIND_HOST",
            env_file=env_file,
        )
        == "127.0.0.1"
    )


def test_windows_entry_scripts_are_ascii_only():
    """cmd.exe parses .cmd files in the console code page (CP936 on zh-CN).

    Non-ASCII UTF-8 comments get misread as stray commands and can even make
    cmd loop forever printing parse errors. Keep the Windows entry scripts
    pure ASCII; Chinese usage notes live in README and `--help` output.
    """
    scripts = sorted((ROOT / "bin").glob("*.cmd"))
    assert [script.name for script in scripts] == [
        "all.cmd",
        "gateway.cmd",
        "management.cmd",
        "migrate.cmd",
        "ocr.cmd",
        "platform-admin.cmd",
        "worker.cmd",
    ]
    for script in scripts:
        data = script.read_bytes()
        assert data.startswith(b"@echo off"), script.name
        assert data.isascii(), f"{script.name} must stay ASCII-only for cmd.exe"
        assert data.count(b"\n") == data.count(b"\r\n"), script.name
