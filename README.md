# OptiLamp: An AI-Driven Adaptive Lighting and Camera Tracking System

OptiLamp watches how you work and adapts the desk light to your task. Two cameras track
what you're doing (reading, writing, phone, drowsy, away). The lamp's ESP32 sets
the brightness and reads the desk light level. A website and a free phone app show it
all live, and Lumi (the bulb with eyes) guides new users.

```
 Lamp ESP32 (BH1750 light sensor, on/off + dimming)
      │  USB-C cable (or Wi-Fi)
      ▼
 Laptop ── python app.py ─────────────► http://localhost:8085   (full site, keeps the history)
      │    optilamp.db + clips/
      │    camera/optilamp_monitor.py  ◄── bottom camera (main) + top camera (backup)
      │
      └── syncs every second ─────────► Live site on Render ◄── phones and other computers
```

## Run it on the laptop

Needs Python 3.9 to 3.12 (the camera monitor's mediapipe does not support 3.13 yet).

```bash
pip install -r requirements.txt
python app.py
```

Open http://localhost:8085. The first run creates `optilamp.db` (accounts, readings, events)
and `clips/` (evidence pictures for major events) next to `app.py`.

1. Open http://localhost:8085/admin and create the **owner** account (scan the QR code with an
   authenticator app). This only works on the laptop itself.
2. Open http://localhost:8085 and create your user account. New accounts wait for approval:
   approve it under **Admin > Users** (or switch approval off under **Admin > Security**).
3. Plug in the lamp ESP32 (see `firmware/`). **Settings** finds it on USB by itself.
4. Start the camera monitor in a second terminal:

```bash
pip install -r requirements-camera.txt
python camera/optilamp_monitor.py
```

The monitor reads the camera addresses from **Settings** (bottom camera = main, top camera =
backup). For a quick test with the laptop webcam: `python camera/optilamp_monitor.py --source 0`.

## The live site (Render)

See `docs/DEPLOY.md`. In short: Render runs the same code with `OPTILAMP_MODE=cloud`
(`render.yaml`). The laptop sends accounts, live readings and pictures to it about once a second,
and the live site sends lamp commands and new sign-ups back. History stays on the laptop.
Sign-in on the live site works while the laptop is running OptiLamp.

## Folders

```
app.py                  start here (python app.py)
optilamp/               the server: accounts, admin, live data, ESP32 link, sync with the live site
templates/              login (lamp animation), dashboard, phone app, admin console
static/                 Lumi (lumi.js, lumi.css), app icons, service worker for the phone app
camera/                 optilamp_monitor.py + best.pt + yolo11n.pt
firmware/optilamp_lamp/ ESP32 lamp code (Arduino)
render.yaml             live site settings for Render
.env.example            copy to .env on the laptop to link it to the live site
```

## Admin console

`/admin` is separate from user sign-in and isn't linked from any page. Only makers the owner
invites can get in, with password + 6-digit authenticator code. From there you approve users,
control Lumi (tour, tips, "what's new" announcements), security rules, devices and site settings.
To announce a release, use **Admin > Lumi > Announce a new update**; every user sees it once.

## Privacy

`optilamp.db`, `clips/`, `.env` and `instance/` are in `.gitignore` and never go to GitHub.
Wi-Fi passwords belong only in the ESP32 sketches on your own computer; don't commit them.
