# TeleHotspot 🌐

An open-source, peer-to-peer remote hotspot platform. It lets your 5G Android phone act as a remote internet gateway for your computers, no matter how far away they are.

---

## Architecture Overview

Mobile networks use Carrier-Grade NAT (CGNAT), which prevents computers outside your local Wi-Fi from reaching your phone directly. 

TeleHotspot uses a lightweight relay bridge:
1. **Host App (Android):** Runs on your phone, establishes an outbound tunnel, and forwards internet requests through your 5G connection.
2. **Relay Server:** A lightweight WebSocket multiplexer that coordinates data packets between the phone and authorized computers.
3. **Desktop Client (Windows):** A desktop app that connects to the relay and automatically updates your PC's proxy settings.

---

## Repository Structure

* `host_android/`: Native Flutter application with foreground service and battery management support.
* `client_pc/`: Windows desktop application with graphical UI and system proxy automation.
* `relay/`: Lightweight Python/Docker relay server.
* `.github/workflows/`: Automated CI pipeline to build Android APK and Windows executable binaries on push.

---

## Getting Started

### 1. Setting up the POCO M4 5G Phone
1. Build or download the Android APK from the Releases section.
2. Install the app on your POCO phone.
3. Open the app and enter a custom **Room Code** and **Password**.
4. Tap **Start Hotspot**.
5. Ensure background optimization is disabled in MIUI settings:
   - App Info -> Battery Saver -> *No restrictions*
   - App Info -> Autostart -> *Enabled*
   - Lock the application card in the Recent Apps screen.

### 2. Setting up the PC Client
1. Download and run `TeleHotspot.exe` (or run `python telehotspot_pc.py`).
2. Enter the same **Room Code** and **Password** configured on your phone.
3. Click **Connect to POCO 5G**.
4. The client will establish the tunnel and route web traffic through the phone.

### 3. Deploying the Relay Server
You can host your private relay using Docker or Python:
```bash
cd relay
python server.py
```
Or build using Docker:
```bash
docker build -t telehotspot-relay .
docker run -p 8765:8765 telehotspot-relay
```

---

## Technical Notes
- **Upload Speed Capping:** The effective download speed experienced on the PC is bounded by the phone's 5G upload bandwidth.
- **Data Encapsulation:** Traffic is tunneled through the relay using binary stream frames to reduce overhead.
