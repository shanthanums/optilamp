# 💡 Smart Study Desk Lamp with Posture, Eye Strain Monitor, and Drowsiness Detection

An IoT-enabled adaptive desk environment system powered by **ESP32**, **ESP32-CAM**, ambient optical sensors, ultrasonic distance measurement, and an interactive Flask telemetry dashboard.

---

## 📖 Project Overview

This project provides an intelligent, closed-loop study environment to promote ergonomic study posture, prevent asthenopia (digital eye strain), and detect user drowsiness while studying:

1. **Ergonomic Posture & Proximity Monitoring**: Measures working distance using HC-SR04 ultrasonic clearance with baseline calibration according to OSHA / ISO 9241-5 ergonomic guidelines (40–70 cm safe boundary).
2. **Eye Strain Monitoring & Adaptive Task Lighting**: Senses ambient illuminance with an LDR photocell and regulates LED lamp brightness via closed-loop PWM to maintain ISO 8995-1 recommended task lighting (300–500 Lux), combined with the 20-20-20 rule timer and blink rate tracking.
3. **Drowsiness Detection**: Offloads 12 FPS video streams from the ESP32-CAM (OV2640) to analyze Eye Aspect Ratio (EAR) using facial landmark geometry, triggering when EAR falls below 0.20 for $\ge 2.0$ seconds.
4. **Progressive Non-Disruptive Alerts**: Uses multi-tier alert escalation (gentle visual LED pulse → soft chime → automatic snooze) to prevent disturbance in quiet dorm or library environments.

---

## 🏛️ System Architecture

```
[ ESP32 Microcontroller ]                  [ Flask Web Dashboard & Edge Server ]
  ├── Ultrasonic (HC-SR04) ──────(HTTP)───>   Distance, Slouch & Proximity Metrics
  ├── Ambient LDR Photocell ─────(HTTP)───>   Illuminance (Lux) & Eye Strain Index
  ├── Lamp PWM Circuit ──────────(Auto)───>   Closed-Loop Adaptive Brightness (30-255)
  ├── OLED Display & Buzzer ─────(GPIO)───>   Local Real-time Feedback & Alerts
  └── ESP32-CAM (OV2640) ────────(MJPEG)──>   Eye Aspect Ratio (EAR) Drowsiness AI
```

---

## 🚀 Quick Start

### 1. Requirements
Ensure **Python 3.9+** is installed on your system.

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the Dashboard
```bash
python app.py
```
Open your browser at:
```
http://localhost:8085/
```

---

## 🔑 Login Credentials

| User ID | Password  | Role    | Access Level |
|---------|-----------|---------|--------------|
| `user1` | `user123` | Student | Personal Study Telemetry & Lamp Controls |
| `user2` | `user123` | Student | Personal Study Telemetry & Lamp Controls |
| `user3` | `user123` | Student | Personal Study Telemetry & Lamp Controls |
| `admin` | `admin123`| Admin   | Multi-Desk Fleet Management & System Logs |

---

## 📁 Repository Structure

```
smart_lamp_ppt/
├── app.py                  # Flask application entry point
├── models.py               # Data models, state tracking & thresholds
├── requirements.txt        # Python package dependencies
├── wokwi_smart_lamp.ino    # ESP32 Arduino firmware for Wokwi simulation
├── routes/
│   ├── views.py            # Authentication & dashboard page views
│   ├── auth.py             # User authentication routes
│   └── api.py              # Sensor telemetry, Wokwi bridge & lamp control APIs
├── templates/
│   ├── login.html          # Authentication UI
│   └── dashboard.html      # Responsive study monitor dashboard
└── static/
    ├── css/
    │   └── styles.css      # Custom styling & animations
    └── js/
        ├── login.js        # Client authentication script
        └── dashboard.js    # Real-time WebSocket/Polling telemetry logic
```

---

## ⚡ Wokwi Simulation & Live Hardware Bridge

The project includes ready-to-run ESP32 firmware in `wokwi_smart_lamp.ino`.
When running on Wokwi ([Simulation link](https://wokwi.com/projects/475215725596451841)):
* HC-SR04 Distance slider updates posture and distance metrics live.
* LDR Light level dynamically drives PWM auto-brightness and ambient lux status.
* Button press simulates drowsiness detection state.
* Built-in HTTP telemetry syncs directly to the Flask dashboard at `/api/sensor-data`.

---

## 🔬 Academic Justification & Standards Compliance

* **Illuminance Standard**: Complies with **ISO 8995-1 / CIBSE Code for Lighting** for desktop task reading.
* **Ergonomic Distance**: Aligns with **OSHA Computer Workstation guidelines** (50–70 cm display clearance).
* **Drowsiness Metric**: Based on Soukupová and Čech's **Eye Aspect Ratio (EAR)** with temporal rolling window validation to eliminate false positives from normal blinks.
