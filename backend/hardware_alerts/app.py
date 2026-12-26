from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.hardware_alerts.api import router
from backend.hardware_alerts.channels import EmailSender, TelegramSender
from backend.hardware_alerts.config import AlertSettings
from backend.hardware_alerts.dispatcher import AlertDispatcher
from backend.hardware_alerts.lora import LoraSerialManager
from backend.hardware_alerts.recipients import RecipientStore
from backend.hardware_alerts.routing import IncidentRouter

logger = logging.getLogger(__name__)
WEB_ROOT = Path(__file__).resolve().parent / "web"


@dataclass
class AlertServices:
    settings: AlertSettings
    recipients: RecipientStore
    telegram: Any
    email: Any
    lora: LoraSerialManager
    dispatcher: AlertDispatcher


def create_app(
    settings: AlertSettings | None = None,
    *,
    telegram_sender: Any | None = None,
    email_sender: Any | None = None,
    lora_manager: LoraSerialManager | None = None,
    serial_factory: Any | None = None,
) -> FastAPI:
    active_settings = settings or AlertSettings()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    recipients = RecipientStore(active_settings.resolved_recipients_file)
    telegram = telegram_sender if telegram_sender is not None else TelegramSender(active_settings)
    email = email_sender if email_sender is not None else EmailSender(active_settings, recipients)
    lora = (
        lora_manager
        if lora_manager is not None
        else LoraSerialManager(
            port=active_settings.lora_serial_port,
            baud_rate=9600,
            serial_factory=serial_factory,
        )
    )
    dispatcher = AlertDispatcher(IncidentRouter(), telegram, email, lora)
    services = AlertServices(active_settings, recipients, telegram, email, lora, dispatcher)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        lora.start()
        logger.info("Sajag alert service started in %s mode.", lora.status()["mode"])
        try:
            yield
        finally:
            lora.stop()
            logger.info("Sajag alert service stopped.")

    application = FastAPI(
        title="Sajag Hardware and Alerts API",
        description="Smart incident routing, notification channels, and LoRa hardware controls.",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.alert_services = services
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.mount(
        "/alerts/assets",
        StaticFiles(directory=str(WEB_ROOT / "assets")),
        name="alert-assets",
    )
    application.include_router(router)

    @application.get("/alerts/email", include_in_schema=False)
    def email_page() -> FileResponse:
        return FileResponse(WEB_ROOT / "email.html")

    @application.get("/alerts/lora", include_in_schema=False)
    def lora_page() -> FileResponse:
        return FileResponse(WEB_ROOT / "lora.html")

    return application


app = create_app()
