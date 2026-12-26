from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from fastapi import BackgroundTasks

from backend.hardware_alerts.channels import ChannelUnavailable
from backend.hardware_alerts.routing import IncidentRouter
from backend.hardware_alerts.schemas import AlertEvent

logger = logging.getLogger(__name__)


class AlertDispatcher:
    def __init__(self, router: IncidentRouter, telegram: Any, email: Any, lora: Any) -> None:
        self.router = router
        self.telegram = telegram
        self.email = email
        self.lora = lora

    def schedule(self, background_tasks: BackgroundTasks, event: AlertEvent) -> dict[str, Any]:
        routed_event, result = self.router.prepare_event(event)
        background_tasks.add_task(self.dispatch, routed_event)
        ambulance_range = result.ambulances_needed
        return {
            "status": "queued",
            "incident_type": result.incident_type,
            "routed_to": list(result.authorities),
            "ambulances_needed": (
                {"minimum": ambulance_range[0], "maximum": ambulance_range[1]}
                if ambulance_range
                else None
            ),
        }

    def dispatch(self, event: AlertEvent) -> None:
        futures: list[Future[Any]] = []
        with ThreadPoolExecutor(max_workers=10, thread_name_prefix="sajag-alert") as executor:
            for authority in event.routed_to:
                futures.append(
                    executor.submit(
                        self._guarded,
                        "Telegram",
                        authority,
                        self.telegram.send_to_authority,
                        authority,
                        event,
                    )
                )
                futures.append(
                    executor.submit(
                        self._guarded,
                        "email",
                        authority,
                        self.email.send_to_authority,
                        authority,
                        event,
                    )
                )
            futures.append(
                executor.submit(
                    self._guarded,
                    "LoRa",
                    "broadcast",
                    self.lora.broadcast_incident,
                    event,
                )
            )
            for future in futures:
                future.result()

    @staticmethod
    def _guarded(channel: str, target: str, callback: Any, *args: Any) -> None:
        try:
            callback(*args)
        except ChannelUnavailable as error:
            logger.warning("%s alert for %s was skipped: %s", channel, target, error)
        except Exception:
            logger.exception("%s alert delivery failed for %s.", channel, target)
