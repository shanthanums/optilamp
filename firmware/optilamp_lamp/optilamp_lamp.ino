/*
  OptiLamp: lamp ESP32
  ------------------------------------------------------------
  - Turns the lamp on/off and sets its brightness when OptiLamp asks.
  - Reads the desk light level from the BH1750 sensor.
  - Talks to the laptop by USB cable (Serial, 115200) and, if you fill in
    your Wi-Fi below, also over Wi-Fi (http://<this ESP32>/status).

  YOUR TEAM FILLS IN: the two lamp pins below (LAMP_POWER_PIN, LAMP_DIM_PIN)
  to match how the lamp circuit is wired. Until then they are -1 and the code
  just reports what it would do, so you can test the website safely.

  Libraries (Arduino IDE > Tools > Manage Libraries):
    - "BH1750" by Christopher Laws
  Board: "ESP32 Dev Module" (esp32 by Espressif, version 3.x)

  Messages are one line of JSON:
    ESP32 -> laptop   {"t":"status","on":1,"b":70,"lux":431.5,"fw":"1.0"}
    laptop -> ESP32   {"cmd":"lamp","on":1,"b":70}
*/
#include <Wire.h>
#include <WiFi.h>
#include <WebServer.h>
#include <BH1750.h>

// ---------- Wi-Fi (optional; without it the USB cable is used) ----------
// Put your Wi-Fi name and password in secrets.h (copy secrets.example.h).
// secrets.h is in .gitignore, so your password never goes to GitHub.
#if __has_include("secrets.h")
#include "secrets.h"
#else
const char* WIFI_SSID     = "";
const char* WIFI_PASSWORD = "";
#endif

// ---------- lamp pins: your team sets these ----------
const int LAMP_POWER_PIN = -1;       // on/off stage (5 V side). -1 = not wired yet
const int LAMP_DIM_PIN   = -1;       // brightness PWM (3.3 V side). -1 = not wired yet
const bool POWER_ACTIVE_HIGH = true; // set false if the on/off stage switches on with LOW
const bool DIM_INVERTED      = false;// set true if a higher PWM value makes the lamp dimmer
const int PWM_FREQ = 5000;           // Hz
const int PWM_BITS = 10;             // 0..1023

const char* FW = "1.0";
BH1750 lightMeter;
WebServer server(80);
bool sensorOk = false;
bool lampOn = false;
int brightness = 70;                 // 0..100 %
float lastLux = -1;
unsigned long lastReport = 0;
String line;

void applyLamp() {
  if (LAMP_POWER_PIN >= 0) {
    digitalWrite(LAMP_POWER_PIN, (lampOn == POWER_ACTIVE_HIGH) ? HIGH : LOW);
  }
  if (LAMP_DIM_PIN >= 0) {
    int maxDuty = (1 << PWM_BITS) - 1;
    int duty = lampOn ? map(brightness, 0, 100, 0, maxDuty) : 0;
    if (DIM_INVERTED) duty = maxDuty - duty;
    ledcWrite(LAMP_DIM_PIN, duty);
  }
}

void setLamp(bool on, int b) {
  lampOn = on;
  brightness = constrain(b, 0, 100);
  applyLamp();
}

float readLux() {
  if (!sensorOk) return -1;
  float lux = lightMeter.readLightLevel();
  if (lux >= 0) lastLux = lux;
  return lastLux;
}

String statusJson() {
  float lux = readLux();
  String s = "{\"t\":\"status\",\"on\":";
  s += lampOn ? "1" : "0";
  s += ",\"b\":" + String(brightness);
  s += ",\"lux\":" + (lux >= 0 ? String(lux, 1) : String("null"));
  s += ",\"fw\":\"" + String(FW) + "\"";
  if (WiFi.status() == WL_CONNECTED) s += ",\"ip\":\"" + WiFi.localIP().toString() + "\"";
  s += "}";
  return s;
}

// tiny reader for {"cmd":"lamp","on":1,"b":70}
int jsonInt(const String& msg, const char* key, int fallback) {
  int i = msg.indexOf(String("\"") + key + "\"");
  if (i < 0) return fallback;
  i = msg.indexOf(':', i);
  if (i < 0) return fallback;
  return msg.substring(i + 1).toInt();
}

void handleLine(const String& msg) {
  if (msg.indexOf("\"lamp\"") >= 0) {
    setLamp(jsonInt(msg, "on", lampOn) != 0, jsonInt(msg, "b", brightness));
    Serial.println(statusJson());     // confirm straight away
  } else if (msg.indexOf("\"status\"") >= 0) {
    Serial.println(statusJson());
  }
}

void setupWifi() {
  if (strlen(WIFI_SSID) == 0) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(300);
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("{\"t\":\"log\",\"msg\":\"Wi-Fi not connected, USB still works\"}");
    return;
  }
  Serial.print("{\"t\":\"log\",\"msg\":\"Wi-Fi OK. Put this address in OptiLamp Settings: ");
  Serial.print(WiFi.localIP());
  Serial.println("\"}");
  server.on("/status", []() {
    server.sendHeader("Access-Control-Allow-Origin", "*");
    server.send(200, "application/json", statusJson());
  });
  server.on("/lamp", []() {
    bool on = server.hasArg("on") ? server.arg("on").toInt() != 0 : lampOn;
    int b = server.hasArg("b") ? server.arg("b").toInt() : brightness;
    setLamp(on, b);
    server.send(200, "application/json", statusJson());
  });
  server.begin();
}

void setup() {
  Serial.begin(115200);
  delay(200);
  if (LAMP_POWER_PIN >= 0) pinMode(LAMP_POWER_PIN, OUTPUT);
  if (LAMP_DIM_PIN >= 0) ledcAttach(LAMP_DIM_PIN, PWM_FREQ, PWM_BITS);
  setLamp(false, brightness);         // start off; the website turns it on
  Wire.begin();                       // default I2C pins of your board
  sensorOk = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE);
  if (!sensorOk) Serial.println("{\"t\":\"log\",\"msg\":\"BH1750 not found, check its wiring\"}");
  setupWifi();
  Serial.println(statusJson());
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { line.trim(); if (line.length()) handleLine(line); line = ""; }
    else if (line.length() < 200) line += c;
  }
  if (WiFi.status() == WL_CONNECTED) server.handleClient();
  if (millis() - lastReport >= 1000) {   // one status line a second
    lastReport = millis();
    Serial.println(statusJson());
  }
}
