from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

from backend.hardware_alerts.schemas import AlertEvent

logger = logging.getLogger(__name__)
LORA_PREFIX = "[Sajag-LORA]"
LORA_MAX_BYTES = 240


def _truncate_utf8(value: str, maximum: int) -> str:
    return value.encode("utf-8")[:maximum].decode("utf-8", errors="ignore")


def format_incident_message(event: AlertEvent) -> str:
    incident_type = _truncate_utf8(event.incident_type.replace("\r", " ").replace("\n", " "), 40)
    location = _truncate_utf8(event.location.replace("\r", " ").replace("\n", " "), 75)
    occurred_at = _truncate_utf8(event.normalized_time.isoformat(), 32)
    confidence = "n/a" if event.confidence is None else f"{event.confidence:.0%}"
    message = f"{LORA_PREFIX} {incident_type} | {location} | {occurred_at} | confidence={confidence}"
    description = event.description.replace("\r", " ").replace("\n", " ").strip()
    if description:
        room = LORA_MAX_BYTES - len(message.encode("utf-8")) - 3
        if room > 0:
            message += " | " + _truncate_utf8(description, room)
    return _truncate_utf8(message, LORA_MAX_BYTES)


class LoraSerialManager:
    def __init__(
        self,
        port: str | None = None,
        baud_rate: int = 9600,
        serial_factory: Callable[..., Any] | None = None,
        reconnect_seconds: float = 2.0,
    ) -> None:
        self._port = port.strip() if port and port.strip() else None
        self._baud_rate = baud_rate
        self._serial_factory = serial_factory or self._open_serial
        self._reconnect_seconds = reconnect_seconds
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._serial: Any | None = None
        self._thread: threading.Thread | None = None
        self._last_error: str | None = None
        self._receiver_messages: deque[dict[str, Any]] = deque(maxlen=200)
        self._transmissions: deque[dict[str, Any]] = deque(maxlen=100)

    @staticmethod
    def _open_serial(port: str, baud_rate: int):
        import serial

        return serial.Serial(port=port, baudrate=baud_rate, timeout=0.2, write_timeout=1.0)

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run, name="sajag-lora-serial", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            connection = self._serial
            self._serial = None
            thread = self._thread
        self._close(connection)
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def status(self) -> dict[str, Any]:
        with self._lock:
            connected = bool(self._serial and getattr(self._serial, "is_open", True))
            return {
                "mode": "hardware" if connected else "simulation",
                "connected": connected,
                "port": self._port,
                "baud_rate": self._baud_rate,
                "last_error": self._last_error,
            }

    def port_settings(self) -> dict[str, Any]:
        with self._lock:
            return {"port": self._port, "baud_rate": self._baud_rate}

    def set_port_settings(self, port: str | None, baud_rate: int = 9600) -> dict[str, Any]:
        if baud_rate != 9600:
            raise ValueError("LoRa serial baud rate must be 9600.")
        normalized = port.strip() if port and port.strip() else None
        if normalized and any(ord(character) < 32 for character in normalized):
            raise ValueError("Serial port must not contain control characters.")
        with self._lock:
            connection = self._serial
            self._serial = None
            self._port = normalized
            self._baud_rate = baud_rate
            self._last_error = None
        self._close(connection)
        return self.port_settings()

    @staticmethod
    def available_ports() -> list[dict[str, str]]:
        try:
            from serial.tools import list_ports

            return [
                {"port": item.device, "description": item.description}
                for item in list_ports.comports()
            ]
        except ImportError:
            logger.warning("pyserial is not installed; LoRa hardware is unavailable.")
            return []

    def broadcast_custom(self, message: str) -> dict[str, Any]:
        if "\n" in message or "\r" in message:
            raise ValueError("LoRa messages must fit on one line.")
        payload = message.strip()
        if not payload.startswith(LORA_PREFIX):
            payload = f"{LORA_PREFIX} {payload}"
        if not payload or len(payload.encode("utf-8")) > LORA_MAX_BYTES:
            raise ValueError(f"LoRa messages must be at most {LORA_MAX_BYTES} UTF-8 bytes.")
        return self._send("ALERT|" + payload, payload)

    def broadcast_incident(self, event: AlertEvent) -> dict[str, Any]:
        payload = format_incident_message(event)
        return self._send("ALERT|" + payload, payload)

    def control(self, device: str, command: str) -> dict[str, Any]:
        if device not in {"SPEAKER", "FLASH"} or command not in {"ON", "OFF"}:
            raise ValueError("Unsupported hardware command.")
        return self._send(f"{device}|{command}", f"{device} {command}")

    def siren_test(self) -> dict[str, Any]:
        return self.broadcast_custom("SIREN_TEST")

    def receiver_messages(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(list(self._receiver_messages)[-limit:]))

    def clear_receiver_messages(self) -> int:
        with self._lock:
            count = len(self._receiver_messages)
            self._receiver_messages.clear()
            return count

    def transmissions(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(list(self._transmissions)[-limit:]))

    def _send(self, command: str, display_message: str) -> dict[str, Any]:
        encoded = (command + "\n").encode("utf-8")
        with self._lock:
            connection = self._serial
            connected = bool(connection and getattr(connection, "is_open", True))
            if connected:
                try:
                    connection.write(encoded)
                    if hasattr(connection, "flush"):
                        connection.flush()
                except Exception as error:
                    self._last_error = str(error)
                    self._serial = None
                    self._close(connection)
                    logger.exception("LoRa serial write failed; reconnecting in the background.")
                    connected = False
            result = {
                "mode": "hardware" if connected else "simulation",
                "sent": connected,
                "message": display_message,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self._transmissions.append(result)
        if not connected:
            logger.warning("LORA SIMULATION: no connected sender; message not transmitted: %s", display_message)
        return result

    def _run(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                port = self._port
                connection = self._serial
            if not port:
                self._stop_event.wait(self._reconnect_seconds)
                continue
            if connection is None:
                try:
                    new_connection = self._serial_factory(port, self._baud_rate)
                except Exception as error:
                    with self._lock:
                        self._last_error = str(error)
                    logger.warning("LoRa serial port %s is unavailable; retrying.", port)
                    self._stop_event.wait(self._reconnect_seconds)
                    continue
                with self._lock:
                    if self._port == port and not self._stop_event.is_set():
                        self._serial = new_connection
                        self._last_error = None
                        connection = new_connection
                    else:
                        connection = None
                if connection is None:
                    self._close(new_connection)
                    continue
            try:
                incoming = connection.readline()
                if incoming:
                    self._receive(incoming)
            except Exception as error:
                with self._lock:
                    if self._serial is connection:
                        self._serial = None
                    self._last_error = str(error)
                self._close(connection)
                logger.warning("LoRa serial connection was lost; attempting to reconnect.")

    def _receive(self, incoming: bytes | str) -> None:
        line = incoming.decode("utf-8", errors="replace").strip() if isinstance(incoming, bytes) else incoming.strip()
        fields = line.split("|", 3)
        if len(fields) != 4 or fields[0] != "RECEIVER":
            return
        try:
            rssi = int(fields[1])
            snr = float(fields[2])
        except ValueError:
            logger.warning("Ignoring invalid LoRa receiver telemetry: %s", line[:120])
            return
        with self._lock:
            self._receiver_messages.append(
                {
                    "received_at": datetime.now(timezone.utc).isoformat(),
                    "rssi": rssi,
                    "snr": snr,
                    "message": fields[3],
                    "mode": "hardware",
                }
            )

    @staticmethod
    def _close(connection: Any | None) -> None:
        if connection is None:
            return
        try:
            connection.close()
        except Exception:
            logger.exception("Could not close LoRa serial connection.")
