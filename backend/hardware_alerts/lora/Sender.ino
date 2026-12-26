#include <LoRa.h>
#include <SPI.h>
#include "BoardPins.h"

static const unsigned long SERIAL_BAUD = 9600;
static const long LORA_FREQUENCY = 433E6;
static const size_t MAX_LORA_BYTES = 240;
static char inputLine[256];
static size_t inputLength = 0;
static bool inputOverflow = false;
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
  Serial.println(loraReady ? "READY|SENDER|433MHz|9600" : "ERROR|LORA_INIT");
}

void loop() {
  while (Serial.available() > 0) {
    const char incoming = static_cast<char>(Serial.read());
    if (incoming == '\r') {
      continue;
    }
    if (incoming == '\n') {
      if (!inputOverflow) {
        processCommand(String(inputLine).substring(0, inputLength));
      } else {
        Serial.println("ERROR|SERIAL_LINE_TOO_LONG");
      }
      inputLength = 0;
      inputOverflow = false;
      continue;
    }
    if (inputLength < sizeof(inputLine) - 1) {
      inputLine[inputLength++] = incoming;
      inputLine[inputLength] = '\0';
    } else {
      inputOverflow = true;
    }
  }
}

void processCommand(String command) {
  command.trim();
  if (command.startsWith("ALERT|")) {
    broadcastAlert(command.substring(6));
    return;
  }
  if (command == "SPEAKER|ON") {
    tone(SAJAG_SPEAKER_PIN, 1000);
    Serial.println("OK|SPEAKER|ON");
    return;
  }
  if (command == "SPEAKER|OFF") {
    noTone(SAJAG_SPEAKER_PIN);
    Serial.println("OK|SPEAKER|OFF");
    return;
  }
  if (command == "FLASH|ON") {
    digitalWrite(SAJAG_FLASH_PIN, HIGH);
    Serial.println("OK|FLASH|ON");
    return;
  }
  if (command == "FLASH|OFF") {
    digitalWrite(SAJAG_FLASH_PIN, LOW);
    Serial.println("OK|FLASH|OFF");
    return;
  }
  Serial.println("ERROR|UNKNOWN_COMMAND");
}

void broadcastAlert(const String &message) {
  if (!loraReady) {
    Serial.println("ERROR|LORA_NOT_READY");
    return;
  }
  if (!message.startsWith("[Sajag-LORA]") || message.length() > MAX_LORA_BYTES ||
      message.indexOf('\r') >= 0 || message.indexOf('\n') >= 0) {
    Serial.println("ERROR|INVALID_LORA_MESSAGE");
    return;
  }
  LoRa.beginPacket();
  LoRa.print(message);
  const int result = LoRa.endPacket();
  Serial.println(result == 1 ? "SENT|OK" : "ERROR|LORA_SEND");
}
