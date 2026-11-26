"""إعادة تشغيل البوت لما يقع."""
from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Any


def restart_command(status_cfg: dict[str, Any], custom: str | None) -> list[str] | None:
    """أمر إعادة التشغيل: المتحدد في الإعدادات، أو المناسب لطريقة تشغيل البوت."""
    if custom:
        return shlex.split(custom)
    kind = status_cfg.get("type")
    if kind == "systemd" and status_cfg.get("service"):
        return ["systemctl", "restart", status_cfg["service"]]
    if kind == "docker" and status_cfg.get("container"):
        return ["docker", "restart", status_cfg["container"]]
    if kind == "pm2" and status_cfg.get("name"):
        return ["pm2", "restart", status_cfg["name"]]
    return None


def run_restart(cmd: list[str], log_path: Path, timeout: float = 30) -> tuple[bool, str]:
    """يشغّل أمر إعادة التشغيل، والمخرجات بتتكتب في ملف (مش pipe) علشان
    لو الأمر هو البوت نفسه (زي python bot.py) يفضل شغال من غير ما يتعطل."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    start = log_path.stat().st_size if log_path.exists() else 0
    try:
        with open(log_path, "ab") as log:
            # start_new_session علشان البوت ميتقفلش لو مراقب البوتات نفسه اتقفل
            proc = subprocess.Popen(
                cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return True, "الأمر اشتغل وفاضل شغال في الخلفية"
    except (OSError, ValueError) as e:
        return False, str(e)

    with open(log_path, "rb") as f:
        f.seek(start)
        out = f.read().decode("utf-8", "replace").strip()[-300:]
    if code == 0:
        return True, out
    return False, f"كود الخروج {code}: {out}"
