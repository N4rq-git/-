#include <SPI.h>
#include <MFRC522.h>
#include <string.h>

constexpr byte PIN_MISO = 16;
constexpr byte PIN_CS = 17;
constexpr byte PIN_SCK = 18;
constexpr byte PIN_MOSI = 19;
constexpr byte PIN_RST = 9;
constexpr unsigned long RELEASE_MS = 700;

MFRC522 reader(PIN_CS, PIN_RST);
char lastUid[30] = {};
unsigned long lastSeenAt = 0;
bool readerReady = false;

void setup() {
  Serial.begin(115200);
  SPI.setRX(PIN_MISO);
  SPI.setTX(PIN_MOSI);
  SPI.setSCK(PIN_SCK);
  SPI.begin();
  reader.PCD_Init();
  delay(10);
  const byte version = reader.PCD_ReadRegister(MFRC522::VersionReg);
  readerReady = version != 0x00 && version != 0xFF;
}

void loop() {
  if (!readerReady) {
    Serial.println("READER_ERROR");
    delay(2000);
    return;
  }

  // Wakeup also detects a card that is still present after PICC_HaltA().
  byte atqa[2];
  byte atqaSize = sizeof(atqa);
  const auto status = reader.PICC_WakeupA(atqa, &atqaSize);
  if ((status == MFRC522::STATUS_OK || status == MFRC522::STATUS_COLLISION) &&
      reader.PICC_ReadCardSerial()) {
    constexpr char HEX_DIGITS[] = "0123456789ABCDEF";
    char printedUid[30] = {};
    size_t index = 0;
    for (byte i = 0; i < reader.uid.size; ++i) {
      if (i > 0) printedUid[index++] = ':';
      const byte part = reader.uid.uidByte[i];
      printedUid[index++] = HEX_DIGITS[part >> 4];
      printedUid[index++] = HEX_DIGITS[part & 0x0F];
    }
    reader.PICC_HaltA();

    if (strcmp(printedUid, lastUid) != 0 || millis() - lastSeenAt >= RELEASE_MS) {
      char line[35];
      snprintf(line, sizeof(line), "UID:%s", printedUid);
      Serial.println(line);
      strcpy(lastUid, printedUid);
    }
    lastSeenAt = millis();
  }
  delay(50);
}
