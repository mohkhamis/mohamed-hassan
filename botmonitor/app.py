"""السيرفر: لوحة تحكم على / وبيانات JSON على /api/bots."""
from __future__ import annotations

import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .config import AppConfig, BotConfig, load_config
from .metrics import compute_metrics
from .sources import load_trades
from .status import check_status

STATIC = Path(__file__).parent / "static"


def collect_bot(bot: BotConfig, tz: str) -> dict:
    result = {"name": bot.name, "currency": bot.currency, "status": check_status(bot.status)}
    if bot.profit:
        try:
            result["metrics"] = compute_metrics(load_trades(bot.profit), tz)
            result["error"] = None
        except Exception as e:  # noqa: BLE001 - نعرض الخطأ في اللوحة بدل ما السيرفر يقع
            result["metrics"] = None
            result["error"] = f"مقدرتش أقرا الأرباح: {e}"
    else:
        result["metrics"] = None
        result["error"] = "مفيش مصدر أرباح متحدد للبوت ده"
    return result


def create_app(config: AppConfig | None = None) -> FastAPI:
    cfg = config or load_config()
    app = FastAPI(title="مراقب البوتات", docs_url=None, redoc_url=None)
    security = HTTPBasic(auto_error=False)
    cache: dict = {"at": 0.0, "data": None}

    def require_auth(creds: HTTPBasicCredentials | None = Depends(security)) -> None:
        if not cfg.password:
            return
        ok = creds is not None and secrets.compare_digest(
            creds.username.encode(), cfg.username.encode()
        ) and secrets.compare_digest(creds.password.encode(), cfg.password.encode())
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": "Basic"},
            )

    @app.get("/", dependencies=[Depends(require_auth)])
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/bots", dependencies=[Depends(require_auth)])
    def bots() -> dict:
        if cache["data"] is None or time.time() - cache["at"] > cfg.cache_seconds:
            with ThreadPoolExecutor(max_workers=8) as pool:
                items = list(pool.map(lambda b: collect_bot(b, cfg.timezone), cfg.bots))
            items.sort(key=lambda b: (b["metrics"] or {}).get("total_profit", float("-inf")), reverse=True)
            cache["data"] = {
                "bots": items,
                "timezone": cfg.timezone,
                "refresh_seconds": cfg.refresh_seconds,
                "generated_at": time.time(),
            }
            cache["at"] = time.time()
        return cache["data"]

    return app


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="مراقب البوتات")
    parser.add_argument("--config", default=None, help="مسار ملف الإعدادات (افتراضي config.yaml)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8800)
    args = parser.parse_args()

    cfg = load_config(args.config)
    if not cfg.password and args.host not in ("127.0.0.1", "localhost"):
        print("تحذير: مفيش باسورد! أي حد يعرف عنوان السيرفر يقدر يشوف اللوحة. حط auth.password في الإعدادات.")
    uvicorn.run(create_app(cfg), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
