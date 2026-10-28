# NovaDoor robot on a Raspberry Pi 5: quick start

Status: written for the Pi 5, NOT yet tried on real hardware. If any step fails, stop and send the exact error text.
(Pi) = typed on the Pi (keyboard + screen, or SSH).

## 0. Hardware, decide these first
- **Camera:** USB webcam or an IP camera with RTSP. The Pi Camera Module (ribbon cable) is NOT supported by this software yet.
- **Speaker and microphone:** the Pi 5 has NO headphone jack. Easiest: ONE USB speakerphone (the conference kind), which is the mic and the speaker in one device and cancels most of the echo. Otherwise: a USB microphone + a USB speaker, or a speaker on the screen's HDMI audio. Avoid Bluetooth for a first test (it adds delay and drops).
- **Screen:** any HDMI screen. If it is a touch screen, that helps later (typed-name fallback is not built yet).
- **Power and network:** official 27 W supply, Ethernet if you can.
- **Disk:** an SSD is better than a microSD card (the database writes a lot).

## 1. System and project
1. Install Raspberry Pi OS 64-bit (steps 1 to 3 of `deploy/pi/README.md`). Time zone Asia/Kolkata.
2. Copy the whole `novadoor` folder to the Pi (USB stick is fine). Do NOT copy `.venv`, `.env`, `data` or `models`.
3. (Pi) In the novadoor folder:
```bash
bash deploy/pi/setup_pi.sh
```
This takes a while (it downloads PyTorch and the models). It is safe to run again.

## 2. Robot packages
```bash
sudo apt install -y espeak-ng alsa-utils curl chromium-browser
.venv/bin/python -m pip install -r requirements-robot.txt
.venv/bin/python scripts/download_vosk_model.py
cp config/robot.pi.yaml config/robot.yaml
```
If `chromium-browser` is not found, use `chromium`.

## 3. Test the speaker and microphone (before anything else)
```bash
aplay -l
arecord -l
.venv/bin/python scripts/run_greeter.py --test-speaker
.venv/bin/python scripts/run_greeter.py --test-mic
```
- No sound: open `alsamixer`, press F6 to pick your USB device, raise the volume, and make sure it is not muted (MM).
- It hears nothing or nonsense: `alsamixer` then F4 to raise the capture level. If it still fails, run `arecord -L`, pick a `plughw:CARD=...,DEV=0` line and put it in `config/robot.yaml` under `listener: mic_device:`.

## 3b. Optional: natural voice (Piper). Do this only AFTER step 3 works with espeak
```bash
.venv/bin/python -m pip install piper-tts==1.2.0
sudo ln -sf "$PWD/.venv/bin/piper" /usr/local/bin/piper
.venv/bin/python scripts/download_piper_voice.py
```
Then in `config/robot.yaml` under `speaker:` set `engine: piper` (the line `piper_model:` already points to the downloaded voice) and run `--test-speaker` again. The `ln` line lets the background service find `piper`. If the sound comes out of the wrong device, run `aplay -L`, pick a `plughw:CARD=...,DEV=0` line and put it as `audio_device:`. If Piper fails, the robot speaks with espeak-ng instead of staying silent (look for PIPER_FAILED in the log). NOT tried on a real Pi by the author.

## 4. Try the greetings and screen WITHOUT the door camera
Window or terminal 1:
```bash
.venv/bin/python scripts/run_greeter.py
```
Terminal 2:
```bash
bash deploy/pi/kiosk.sh &
.venv/bin/python scripts/send_demo_event.py E001 IN
.venv/bin/python scripts/send_demo_event.py E001 OUT --ago-hours 8
.venv/bin/python scripts/send_demo_event.py UNKNOWN IN
```
You should hear the greetings, see them full-screen, and be asked your name by voice for the unknown visitor. Say your name clearly, about 1 metre from the microphone. Press Alt+F4 (or Ctrl+W) to leave the kiosk screen.

## 5. Door camera and attendance
Do steps 6 to 12 of `deploy/pi/README.md` (Docker, check camera, benchmark, start the backend, calibrate the door, enrol people, start the door service). Re-do the door calibration on the Pi with the camera at its real position: the earlier calibration was on a laptop clip.

## 6. Start everything automatically at boot
The greeter (needs your login's audio, so it is a USER service):
```bash
mkdir -p ~/.config/systemd/user
sed -e "s|__DIR__|$PWD|g" deploy/pi/novadoor-greeter.service > ~/.config/systemd/user/novadoor-greeter.service
systemctl --user daemon-reload
systemctl --user enable --now novadoor-greeter
sudo loginctl enable-linger $USER
journalctl --user -u novadoor-greeter -f
```
The screen. Turn on automatic desktop login (`sudo raspi-config` > System Options > Boot / Auto Login > Desktop Autologin), then add the kiosk to the desktop start-up. The right file depends on your Raspberry Pi OS version:
- Newer (labwc desktop): `mkdir -p ~/.config/labwc && echo "bash $PWD/deploy/pi/kiosk.sh &" >> ~/.config/labwc/autostart`
- Older (X11 desktop): create `~/.config/autostart/novadoor-screen.desktop` containing:
```
[Desktop Entry]
Type=Application
Name=NovaDoor screen
Exec=bash /home/YOURUSER/novadoor/deploy/pi/kiosk.sh
```
Both are untested by the author. Reboot and check that the robot greets and the screen shows the clock.

## Common problems
- "SPEECH_FAILED ... is it installed?": `sudo apt install -y espeak-ng`.
- "No module named vosk": step 2, the pip line. Run it with `.venv/bin/python`, not plain `python`.
- Robot hears itself: lower the speaker volume or move the microphone away; a USB speakerphone helps most.
- Robot greets the wrong name: set `spoken_names` in `config/robot.yaml`.
- Screen is blank or "can't connect": the greeter is not running, or `screen.enabled` is false.
- Clock wrong on the Pi: events and hours use the Pi clock. Check with `timedatectl`.

## Privacy, before real staff use it
Put up an entrance notice (faces of enrolled staff are recognised; visitor names and purposes are written down), get written consent from each employee before enrolling them, and delete visitor records on a schedule (`scripts/purge_visitors.py --days 90`, dry run first).
