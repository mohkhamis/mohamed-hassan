"""فحص هل البوت شغال ولا واقف.

الأنواع المدعومة (status.type في الإعدادات):
  process  - يدور على عملية شغالة فيها نص معين في أمر التشغيل (match)
  systemd  - خدمة systemd (service)
  docker   - كونتينر Docker (container)
  pm2      - عملية مدارة بـ pm2 (name)
  http     - رابط لازم يرد بـ 200 (url)
"""
from __future__ import annotations

import json
import subprocess
import time
from typing import Any

import psutil
import requests


def _result(running: bool, detail: str = "", uptime: float | None = None) -> dict[str, Any]:
    return {"running": running, "detail": detail, "uptime_seconds": uptime}


def _run(cmd: list[str], timeout: float = 5) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


SHELLS = {"sh", "bash", "dash", "zsh", "fish"}


def _ignored_pids() -> set[int]:
    """البرنامج نفسه واللي شغّله، علشان ميتحسبوش على إنهم البوت."""
    me = psutil.Process()
    return {me.pid, *(p.pid for p in me.parents())}


def check_process(match: str) -> dict[str, Any]:
    ignored = _ignored_pids()
    for proc in psutil.process_iter(["pid", "cmdline", "create_time"]):
        if proc.pid in ignored:
            continue
        try:
            argv = proc.info["cmdline"] or []
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        # shell شغال بأمر "-c" ممكن يكون فيه أي نص (زي grep أو سكربت) فمنعتبروش البوت نفسه
        if argv and argv[0].rsplit("/", 1)[-1] in SHELLS and "-c" in argv[1:2]:
            continue
        cmdline = " ".join(argv)
        if match in cmdline:
            uptime = time.time() - proc.info["create_time"]
            return _result(True, f"PID {proc.pid}", uptime)
    return _result(False, "مفيش عملية شغالة بالاسم ده")


def check_systemd(service: str) -> dict[str, Any]:
    out = _run(["systemctl", "show", service, "--property=ActiveState,ActiveEnterTimestampMonotonic"])
    props = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    state = props.get("ActiveState", "unknown")
    uptime = None
    mono = props.get("ActiveEnterTimestampMonotonic", "0")
    if state == "active" and mono.isdigit() and int(mono) > 0:
        uptime = time.monotonic() - int(mono) / 1e6
    return _result(state == "active", state, uptime)


def check_docker(container: str) -> dict[str, Any]:
    out = _run(["docker", "inspect", "-f", "{{.State.Status}}|{{.State.StartedAt}}", container])
    if out.returncode != 0:
        return _result(False, out.stderr.strip() or "الكونتينر مش موجود")
    status, _, started = out.stdout.strip().partition("|")
    uptime = None
    if status == "running":
        from datetime import datetime

        try:
            start = datetime.fromisoformat(started[:26].rstrip("Z") + "+00:00")
            uptime = time.time() - start.timestamp()
        except ValueError:
            pass
    return _result(status == "running", status, uptime)


def check_pm2(name: str) -> dict[str, Any]:
    out = _run(["pm2", "jlist"])
    if out.returncode != 0:
        return _result(False, "pm2 مش متاح")
    for app in json.loads(out.stdout or "[]"):
        if app.get("name") == name:
            env = app.get("pm2_env", {})
            status = env.get("status", "unknown")
            uptime = None
            if status == "online" and env.get("pm_uptime"):
                uptime = time.time() - env["pm_uptime"] / 1000
            return _result(status == "online", status, uptime)
    return _result(False, "مش موجود في pm2")


def check_http(url: str, auth: list[str] | None = None) -> dict[str, Any]:
    resp = requests.get(url, timeout=5, auth=tuple(auth) if auth else None)
    return _result(resp.status_code == 200, f"HTTP {resp.status_code}")


def check_status(cfg: dict[str, Any]) -> dict[str, Any]:
    kind = cfg.get("type")
    if not kind:
        return _result(False, "مفيش طريقة فحص متحددة")
    try:
        if kind == "process":
            return check_process(cfg["match"])
        if kind == "systemd":
            return check_systemd(cfg["service"])
        if kind == "docker":
            return check_docker(cfg["container"])
        if kind == "pm2":
            return check_pm2(cfg["name"])
        if kind == "http":
            return check_http(cfg["url"], cfg.get("auth"))
        return _result(False, f"نوع فحص غير معروف: {kind}")
    except KeyError as e:
        return _result(False, f"ناقص إعداد: {e.args[0]}")
    except Exception as e:  # noqa: BLE001 - أي خطأ يعني إن الفحص فشل
        return _result(False, f"خطأ: {e}")
