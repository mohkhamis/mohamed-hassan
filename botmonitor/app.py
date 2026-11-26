"""السيرفر: لوحة تحكم على /، وبيانات JSON على /api/bots، وفحص صحة على /api/health."""
from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .config import AppConfig, load_config
from .monitor import Monitor

STATIC = Path(__file__).parent / "static"


def create_app(config: AppConfig | None = None, monitor: Monitor | None = None,
               background: bool = True) -> FastAPI:
    cfg = config or load_config()
    mon = monitor or Monitor(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if background:
            mon.start()
        yield
        mon.stop()

    app = FastAPI(title="مراقب البوتات", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.monitor = mon
    security = HTTPBasic(auto_error=False)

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
        return mon.get_latest()

    @app.get("/api/health")
    def health() -> dict:
        # من غير باسورد ومن غير أي تفاصيل، علشان خدمات المراقبة الخارجية تقدر تفحصه
        data = mon.get_latest()
        running = sum(1 for b in data["bots"] if b["status"]["running"])
        return {"ok": True, "bots_running": running, "bots_total": len(data["bots"])}

    return app


def main() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="مراقب البوتات")
    parser.add_argument("--config", default=None, help="مسار ملف الإعدادات (افتراضي config.yaml)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--test-alert", action="store_true", help="ابعت رسالة تجربة على Telegram واخرج")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)

    if args.test_alert:
        from .alerts import make_notifier

        ok = make_notifier(cfg.telegram_token, cfg.telegram_chat_id).send("👋 تجربة: تنبيهات مراقب البوتات شغالة.")
        print("اتبعتت ✅" if ok else "مبعتتش ❌ اتأكد من bot_token و chat_id")
        raise SystemExit(0 if ok else 1)

    if not cfg.password and args.host not in ("127.0.0.1", "localhost"):
        print("تحذير: مفيش باسورد! أي حد يعرف عنوان السيرفر يقدر يشوف اللوحة. حط auth.password في الإعدادات.")
    if not (cfg.telegram_token and cfg.telegram_chat_id):
        print("تحذير: Telegram مش متظبط، فمش هتوصلك تنبيهات لو بوت وقف.")
    uvicorn.run(create_app(cfg), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
