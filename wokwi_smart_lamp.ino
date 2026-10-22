/*
 * =====================================================================
 * SMART STUDY MONITOR & ADAPTIVE DESK LAMP - WOKWI INTEGRATION SKETCH
 * =====================================================================
 * This sketch runs on ESP32 in Wokwi and sends real-time sensor data
 * (Ultrasonic HC-SR04, LDR Photoresistor, Drowsiness Button, Buzzer, Lamp)
 * to your Flask Dashboard so all dashboard metrics update dynamically!
 *
 * WiFi in Wokwi: "Wokwi-GUEST" (built-in virtual WiFi, no password needed)
 * =====================================================================
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// ── PIN DEFINITIONS (Matching your original circuit) ───────────────────
#define TRIG_PIN 5
#define ECHO_PIN 18
#define LDR_PIN 34
#define BUZZER_PIN 25
#define LAMP_PIN 26
#define BUTTON_PIN 27

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);

// ── SERVER & NETWORK CONFIGURATION ─────────────────────────────────────
const char* ssid = "Wokwi-GUEST";
const char* password = "";

// REPLACE with your dashboard URL:
// Option 1 (Public Tunnel - Recommended): "https://YOUR_TUNNEL_URL/api/sensor-data"
// Option 2 (Wokwi IoT Gateway / Local):   "http://10.12.154.24:8085/api/sensor-data"
const char* serverUrl = "http://10.12.154.24:8085/api/sensor-data";

// ── STATE VARIABLES ────────────────────────────────────────────────────
long duration;
float distanceCm;
int lightValue;
int brightness;
bool drowsy;
bool poorPosture;
unsigned long lastSendTime = 0;
const unsigned long sendInterval = 400; // Send telemetry every 400ms

void setup() {
  Serial.begin(115200);

  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(LAMP_PIN, OUTPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP);

  Wire.begin(21, 22);

  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println("SSD1306 allocation failed");
    while (true);
  }

  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.println("SMART STUDY LAMP");
  display.println("Connecting WiFi...");
  display.display();

  // Connect to Wokwi virtual WiFi
  WiFi.begin(ssid, password);
  Serial.print("Connecting to Wokwi-GUEST WiFi");
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 20) {
    delay(250);
    Serial.print(".");
    attempts++;
  }

  display.clearDisplay();
  display.setCursor(0, 0);
  display.println("SMART STUDY LAMP");
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nWiFi Connected! IP: " + WiFi.localIP().toString());
    display.println("WiFi: Connected");
  } else {
    Serial.println("\nWiFi Offline - Running in Local Mode");
    display.println("WiFi: Offline");
  }
  display.println("Ready!");
  display.display();
  delay(1200);
}

void loop() {
  // ── 1. Read Distance from HC-SR04 ─────────────────────────────────────
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  duration = pulseIn(ECHO_PIN, HIGH, 30000);
  if (duration > 0) {
    distanceCm = duration * 0.0343 / 2.0;
  } else {
    distanceCm = 0.0;
  }

  // ── 2. Read Ambient Light & Calculate Auto-PWM Brightness ────────────
  lightValue = analogRead(LDR_PIN);
  brightness = map(lightValue, 0, 4095, 255, 30);
  brightness = constrain(brightness, 30, 255);
  analogWrite(LAMP_PIN, brightness);

  // ── 3. Read Button (Drowsiness) & Poor Posture (< 25 cm) ──────────────
  drowsy = (digitalRead(BUTTON_PIN) == LOW);
  poorPosture = (distanceCm > 0.0 && distanceCm < 25.0);

  // ── 4. Buzzer Alert ──────────────────────────────────────────────────
  if (drowsy || poorPosture) {
    digitalWrite(BUZZER_PIN, HIGH);
  } else {
    digitalWrite(BUZZER_PIN, LOW);
  }

  // ── 5. OLED Display Output ───────────────────────────────────────────
  display.clearDisplay();
  display.setCursor(0, 0);
  display.println("SMART STUDY LAMP");

  display.setCursor(0, 14);
  display.print("Distance: ");
  display.print(distanceCm, 1);
  display.println(" cm");

  display.setCursor(0, 26);
  display.print("Light: ");
  display.println(lightValue);

  display.setCursor(0, 38);
  display.print("Posture: ");
  if (poorPosture)
    display.println("POOR");
  else
    display.println("NORMAL");

  display.setCursor(0, 50);
  display.print("Alert: ");
  if (drowsy)
    display.println("DROWSY");
  else if (poorPosture)
    display.println("LEANING");
  else
    display.println("NORMAL");

  display.display();

  // ── 6. Serial Output ─────────────────────────────────────────────────
  Serial.print("Distance: ");
  Serial.print(distanceCm, 1);
  Serial.print(" cm | Light: ");
  Serial.print(lightValue);
  Serial.print(" | Button: ");
  Serial.print(drowsy ? 0 : 1);
  Serial.print(" | Posture: ");
  Serial.print(poorPosture ? "POOR" : "NORMAL");
  Serial.print(" | Drowsiness: ");
  Serial.println(drowsy ? "DROWSY" : "NORMAL");

  // ── 7. Send Telemetry to Flask Web Dashboard via HTTP POST ───────────
  if (WiFi.status() == WL_CONNECTED && millis() - lastSendTime >= sendInterval) {
    lastSendTime = millis();
    HTTPClient http;
    http.begin(serverUrl);
    http.addHeader("Content-Type", "application/json");

    String jsonPayload = "{";
    jsonPayload += "\"distance\":" + String(distanceCm, 1) + ",";
    jsonPayload += "\"ldr\":" + String(lightValue) + ",";
    jsonPayload += "\"button\":" + String(drowsy ? 1 : 0) + ",";
    jsonPayload += "\"poorPosture\":" + String(poorPosture ? "true" : "false") + ",";
    jsonPayload += "\"buzzer\":" + String((drowsy || poorPosture) ? "true" : "false");
    jsonPayload += "}";

    int httpCode = http.POST(jsonPayload);
    if (httpCode > 0) {
      // 200 OK
      // Serial.printf("[HTTP] POST ok, code: %d\n", httpCode);
    } else {
      // Serial.printf("[HTTP] POST failed, error: %s\n", http.errorToString(httpCode).c_str());
    }
    http.end();
  }

  delay(100);
}
