#include <LoRa.h>
#include <SPI.h>
#include "BoardPins.h"

static const unsigned long SERIAL_BAUD = 9600;
static const long LORA_FREQUENCY = 433E6;
static const size_t MAX_LORA_BYTES = 240;
static bool loraReady = false;

void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(SAJAG_SPEAKER_PIN, OUTPUT);
  pinMode(SAJAG_FLASH_PIN, OUTPUT);
  digitalWrite(SAJAG_FLASH_PIN, LOW);

#if defined(SAJAG_BOARD_ESP32) || defined(ARDUINO_ARCH_ESP32)
  SPI.begin(SAJAG_LORA_SCK, SAJAG_LORA_MISO, SAJAG_LORA_MOSI, SAJAG_LORA_SS);
#else
  SPI.begin();
#endif
  LoRa.setPins(SAJAG_LORA_SS, SAJAG_LORA_RST, SAJAG_LORA_DIO0);
  loraReady = LoRa.begin(LORA_FREQUENCY);
  Serial.println(loraReady ? "READY|RECEIVER|433MHz|9600" : "ERROR|LORA_INIT");
}

void loop() {
  if (!loraReady) {
    delay(500);
    return;
  }

  const int packetSize = LoRa.parsePacket();
  if (packetSize <= 0) {
    return;
  }

  String message;
  bool overflow = packetSize > MAX_LORA_BYTES;
  while (LoRa.available()) {
    const char incoming = static_cast<char>(LoRa.read());
    if (message.length() < MAX_LORA_BYTES) {
      message += incoming;
    } else {
      overflow = true;
    }
  }
  if (overflow || !message.startsWith("[Sajag-LORA]") ||
      message.indexOf('\r') >= 0 || message.indexOf('\n') >= 0) {
    Serial.println("ERROR|INVALID_LORA_PACKET");
    return;
  }

  const int rssi = LoRa.packetRssi();
  const float snr = LoRa.packetSnr();
  digitalWrite(SAJAG_FLASH_PIN, HIGH);
  tone(SAJAG_SPEAKER_PIN, 1200, 350);
  Serial.print("RECEIVER|");
  Serial.print(rssi);
  Serial.print("|");
  Serial.print(snr, 1);
  Serial.print("|");
  Serial.println(message);
  delay(350);
  digitalWrite(SAJAG_FLASH_PIN, LOW);
}
