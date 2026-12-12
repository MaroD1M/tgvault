"""FastAPI 应用工厂。`app` 供 uvicorn 引用：tgvault.web.app:app。"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from tgvault.config import get_settings
from tgvault.logging import configure_logging, get_logger
from tgvault.web.csrf import CSRFMiddleware
from tgvault.web.routes import router

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level, json=True)
    try:
        from tgvault.db.migrate import upgrade

        await asyncio.to_thread(upgrade)
    except Exception as exc:  # noqa: BLE001
        log.warning("db_upgrade_failed_at_startup", error=str(exc))

    try:
        from tgvault.settings.service import get_settings_service

        svc = get_settings_service()
        should_start = svc.is_onboarded()
        if not should_start:
            try:
                from tgvault.settings.bootstrap import import_env_if_possible

                should_start = import_env_if_possible()
            except Exception as exc:  # noqa: BLE001 - 导入失败时回退 /setup
                log.warning("env_import_failed", error=str(exc))
                should_start = False
        if should_start:
            from tgvault.runtime import start_background
            from tgvault.settings.botapi_manager import get_manager

            await get_manager().start()
            await start_background()
        else:
            from tgvault.settings.bootstrap import ensure_setup_token

            ensure_setup_token()
    except Exception as exc:  # noqa: BLE001
        log.warning("startup_init_failed", error=str(exc))

    log.info("app_started")
    try:
        yield
    finally:
        try:
            from tgvault.runtime import stop_background

            await stop_background()
        except Exception:  # noqa: BLE001
            pass
        try:
            from tgvault.settings.botapi_manager import get_manager

            await get_manager().stop()
        except Exception:  # noqa: BLE001
            pass
        log.info("app_stopped")


def create_app() -> FastAPI:
    app = FastAPI(title="TGVault", version="0.2.2", lifespan=lifespan)
    app.add_middleware(CSRFMiddleware)
    app.include_router(router)
    return app


app = create_app()
