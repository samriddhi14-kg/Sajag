# Sajag hardware and alerts

This FastAPI service routes camera detections and citizen reports to authority
groups, then independently attempts Telegram, Gmail SMTP, and LoRa delivery.
It does not use a database or detection model. Missing credentials and hardware
are supported; LoRa actions are labelled `simulation` and are not transmitted.

## Start

From the repository root:

```powershell
python -m pip install -r backend\requirements.txt
# Only if .env does not already exist:
Copy-Item .env.example .env
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

The alert pages are available at `http://localhost:8000/alerts/lora` and
`http://localhost:8000/alerts/email`. The browser receiver panel uses Web Serial
in a supported Chromium browser on localhost or HTTPS. Do not open the same USB
receiver port in the backend and browser at the same time.

## Alert routing

All incidents go to Ambulance and Rescue Force. Floods and landslides also go
to Road Authority; forest fires also go to Fire Brigade. Accident estimates
are 1-2 ambulances for bike accidents, 3-5 for car accidents, and 15-20 for bus
accidents. Notifications run after the API response and each channel is
isolated so one failure does not prevent the others.

Camera events can be sent as JSON to `POST /api/detect` with `object_class`,
`location`, `created_at`, `confidence` and optional `photo_base64`. Citizen
reports use multipart form data at `POST /api/reports/submit` with `type`,
`time`, `location`, `description` and optional repeated `evidence` image files.
Photos are limited to JPEG, PNG and WebP, validated by content, and held only
long enough for alert delivery.

Email recipients are stored in `backend/data/email_recipients.json`. Add Gmail
SMTP credentials, Telegram bot credentials and each authority's Telegram chat
ID to `.env`; no secret values belong in `.env.example`. Gmail requires an
account app password. Without credentials, status and recipient management
still work and no external alert is attempted.

## API

- `GET /api/health`
- `GET /api/email/status`, `POST /api/email/test`
- `GET /api/email/recipients`, `POST` and `DELETE /api/email/recipients`
- `POST /api/email/recipients/test`
- `GET /api/lora/status`, `GET` and `POST /api/lora/settings`
- `POST /api/lora/test`, `POST /api/lora/broadcast`, `GET /api/lora/messages`
- `GET` and `DELETE /api/lora/receiver/messages`
- `POST /api/lora/receiver/siren-test`
- `POST /api/hardware/speaker`, `POST /api/hardware/flashlight`

## LoRa wiring

Use an SX1278 433 MHz radio, a matching antenna, and the `LoRa` Arduino library
(Sandeep Mistry). `BoardPins.h` selects presets from the target board macro.
The sender and receiver must use the same frequency and pin mapping.

| Signal | ESP8266 NodeMCU | ESP32 | Arduino Uno |
| --- | ---: | ---: | ---: |
| SCK | GPIO14 | GPIO5 | D13 |
| MISO | GPIO12 | GPIO19 | D12 |
| MOSI | GPIO13 | GPIO27 | D11 |
| NSS / CS | GPIO15 | GPIO18 | D10 |
| RESET | GPIO16 | GPIO14 | D9 |
| DIO0 | GPIO2 | GPIO26 | D2 |
| Speaker / buzzer | GPIO4 | GPIO25 | D6 |
| Warning LED / light input | GPIO5 | GPIO33 | D7 |

Connect radio VCC to **3.3 V**, GND to GND, and each SPI/control signal to the
listed pin. Uno is a 5 V board: use appropriate 3.3 V level shifting on Uno
outputs to the SX1278. Connect a buzzer and LED through suitable driver/current
limiting components; do not power high-current sirens or lamps directly from a
GPIO. For ESP8266 or ESP32, select that board in the Arduino IDE; for other
build setups define `SAJAG_BOARD_ESP8266` or `SAJAG_BOARD_ESP32`.

`Sender.ino` reads newline-terminated USB serial commands at 9600 baud:
`ALERT|[Sajag-LORA] ...`, `SPEAKER|ON/OFF`, and `FLASH|ON/OFF`. Radio messages
are one line and at most 240 UTF-8 bytes. `Receiver.ino` reports
`RECEIVER|RSSI|SNR|message` over USB, flashes its LED, and sounds its buzzer
for each valid packet. Confirm local rules for 433 MHz operation and antenna
use before deployment.

## Tests

```powershell
python -m pytest backend\tests -q
```

Tests inject mocked email, Telegram and serial transports; no real alerts are
sent.
