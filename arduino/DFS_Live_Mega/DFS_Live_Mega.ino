/*
 Nextech DFS series: Arduino Mega 2560, read-only gauge stream.
 38400 baud, 8N1. Arduino example is NOT physically verified.

 ELECTRICAL SAFETY: Serial1 is a TTL UART. Do not directly connect
 USB D+/D- or genuine RS-232 voltages to the Arduino pins.
 To use gauge's RS-232 option, install a properly wired level shifter
 (e.g. MAX3232) and first verify the gauge connector pinout.
 If using gauge USB output instead, a separate USB HOST is required.

 Mega TX1 (pin 18) -> suitable interface -> gauge RX
 Mega RX1 (pin 19) <- suitable interface <- gauge TX
 Grounds must be compatible and referenced as specified by interface.
*/
const unsigned long GAUGE_BAUD = 38400;
const unsigned long GAP_MS = 100;
char reply[256];

size_t requestGauge(char command, unsigned long timeoutMs) {
  // Drop old UART bytes, do not send any command that changes gauge state.
  while (Serial1.available()) Serial1.read();
  Serial1.write(command);
  unsigned long start = millis();
  unsigned long last = start;
  bool received = false;
  size_t n = 0;
  while (millis() - start < timeoutMs) {
    while (Serial1.available()) {
      char byteValue = (char)Serial1.read();
      if (n < sizeof(reply) - 1) reply[n++] = byteValue;
      received = true;
      last = millis();
    }
    if (received && millis() - last >= 160) break;
  }
  reply[n] = '\0';
  return n;
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(GAUGE_BAUD, SERIAL_8N1);
  Serial.println(F("DFS force gauge: 38400 8N1 / read-only"));
  size_t count = requestGauge('!', 1800);
  if (!count || strstr(reply, "DFS") == NULL) {
    Serial.println(F("Gauge identity NOT VERIFIED. Check interface and output mode."));
    while (true) delay(1000);
  }
  Serial.print(F("Identity reply: "));
  Serial.println(reply);
  Serial.println(F("elapsed_ms,raw_gauge_response"));
}

void loop() {
  size_t n = requestGauge('l', 1800);
  Serial.print(millis());
  Serial.print(',');
  if (!n) {
    Serial.println(F("TIMEOUT"));
  } else {
    for (size_t i = 0; i < n; i++)
      if (reply[i] == '\n' || reply[i] == '\r') reply[i] = ' ';
    Serial.println(reply);
  }
  delay(GAP_MS);
}
