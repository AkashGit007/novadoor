# NovaDoor on a Raspberry Pi 5 (step by step)

Status: written and checked on paper and in a Linux test environment, NOT yet run on a real Pi.
Do the steps in order. If a step fails, stop and send the exact error. Do not skip the benchmark (step 8).
(PC) = typed in PowerShell on your PC, in the novadoor folder. (Pi) = typed in the SSH window.

## What runs where

One Pi runs everything.

| Part | How it runs | Why |
|---|---|---|
| Database + backend + dashboard | Docker (`novadoor-db`, `novadoor-api`) | restarts by itself after a power cut |
| Door camera worker (`run_door.py`) | systemd service `novadoor-door` | needs the camera, restarts by itself |

If the Pi turns out too slow (the benchmark tells you), a second option is to run the Docker part on a PC/server and let the Pi run only the camera worker: put `BACKEND_URL=http://<server-address>:8000` in the Pi's `.env`.

## 1. What to buy
- Raspberry Pi 5 8 GB, official 27 W power supply, active cooler, a case.
- An SSD (USB 3 or NVMe) for the system and the database. A microSD card wears out under a database; use it only if you must, and make backups (`scripts/backup_db.py`).
- Ethernet cable (more reliable than Wi-Fi).
- Camera, one of:
  - IP camera with RTSP (1080p, wide angle, PoE if possible). Best for a door: mount it at 2 to 2.5 m, one network cable. Use `type: rtsp`.
  - USB webcam (1080p). Fine for testing; USB cables are limited to about 5 m.
  - The Pi Camera Module is not supported yet.

## 2. Put the operating system on the Pi
On your PC install Raspberry Pi Imager. Choose Raspberry Pi OS (64-bit), your SSD or card, then click the settings (gear) button and set: hostname `novadoor`, a username and password, enable SSH, your country, time zone `Asia/Kolkata`. Write it, plug it into the Pi, connect Ethernet, power on, wait 2 minutes.

## 3. Connect from your PC
(PC) Replace `pi` with the username you chose:
```powershell
ssh pi@novadoor.local
```
Type `yes` and the password. If `novadoor.local` is not found, use the Pi's IP address from your router.

## 4. Pack the project and copy it to the Pi
(PC) Leaves out `.venv`, secrets (`.env`), face data (`data/`), models, videos and zips:
```powershell
tar -czf "$HOME\novadoor_pi.tgz" --exclude=.venv --exclude=node_modules --exclude=.git --exclude=data --exclude=models --exclude=.env --exclude=__pycache__ --exclude=dist --exclude=.pytest_cache --exclude=*.egg-info --exclude=*.zip --exclude=*.mp4 .
scp "$HOME\novadoor_pi.tgz" pi@novadoor.local:~/
```
(Pi)
```bash
mkdir -p ~/novadoor && tar -xzf ~/novadoor_pi.tgz -C ~/novadoor
cd ~/novadoor
sed -i 's/\r$//' deploy/pi/setup_pi.sh deploy/pi/novadoor-door.service
```
(The `sed` line removes Windows line endings, which break shell scripts.)

## 5. Run the setup script (10 to 20 minutes)
(Pi)
```bash
bash deploy/pi/setup_pi.sh
```
It installs the Python packages (vision and backend tools), downloads the models, creates your secrets in `.env`, installs (but does not start) the door service, and shows whether the clock is correct. The clock matters: event times come from it. If it says the clock is not synchronized, connect the network, wait, and check `timedatectl`.

## 6. Install Docker (once)
(Pi) Only if step 5 said Docker is missing:
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
```
Then close the SSH window, connect again (step 3), and `cd ~/novadoor`.

## 7. Check the camera
(Pi) USB webcam: find its number.
```bash
v4l2-ctl --list-devices
```
Look for your webcam's `/dev/videoN` (use the first one listed under it). Put that number in the config:
```bash
nano config/camera_config.yaml
```
Change `type: webcam` / `source: N`. Save with Ctrl+O, Enter, exit with Ctrl+X.
For an RTSP camera set `type: rtsp` and `source: rtsp://user:password@192.168.x.x/stream1`, then `chmod 600 config/camera_config.yaml` (the file now contains a password; never share it).

Take a test picture (no screen needed):
```bash
.venv/bin/python scripts/pi_capture.py --snapshot data/door_snapshot.jpg
```
It prints the picture size and says whether the light is usable. Fix lighting or the camera position until it says LIGHT OK.

## 8. Benchmark (do not skip)
You need a video with people walking in it: either your own door footage (copy it to the Pi, see below) or record one from the camera (45 seconds, people walking in and out):
```bash
.venv/bin/python scripts/pi_capture.py --clip 45 --out data/door_test.mp4
.venv/bin/python scripts/benchmark.py --source data/door_test.mp4
```
Existing footage from your PC: (PC) `scp "C:\path\to\footage.mp4" pi@novadoor.local:~/novadoor/data/door_test.mp4`

It says whether the Pi is fast enough (target 8 frames per second). If it says TOO SLOW:
```bash
.venv/bin/python scripts/export_yolo.py --format ncnn
```
This exports at the same size as `detection.image_size` in the config (480). Set `detection.model_path` in `config/camera_config.yaml` to the path it prints, and benchmark again. If still too slow: set `image_size: 320` in the config, export again, benchmark again. (An exported model has a fixed size, so always export again after changing `image_size`.)

## 9. Start database, backend and dashboard
(Pi)
```bash
docker compose -f docker/docker-compose.yml --profile app up -d --build
```
The first build takes several minutes. Then check: `docker ps` shows `novadoor-db` and `novadoor-api` as healthy. Create your admin login (hidden password prompt, at least 10 characters):
```bash
.venv/bin/python scripts/create_user.py --username admin --role ADMIN
```
See the dashboard from your PC without opening the Pi to the network. (PC):
```powershell
ssh -L 8000:127.0.0.1:8000 pi@novadoor.local
```
Leave that window open and browse to http://127.0.0.1:8000 on your PC.

## 10. Calibrate the door line
The calibration needs a window, so it is done on your PC from a picture taken by the Pi's own camera, mounted where it will stay. Calibrate again if the camera moves.

(Pi) `.venv/bin/python scripts/pi_capture.py --snapshot data/door_snapshot.jpg` (someone standing at the door helps you see where the line should go).

(PC)
```powershell
scp pi@novadoor.local:~/novadoor/data/door_snapshot.jpg .
.\.venv\Scripts\python.exe scripts\calibrate_door.py --image door_snapshot.jpg
scp config\door.yaml pi@novadoor.local:~/novadoor/config/door.yaml
```
Delete `door_snapshot.jpg` afterwards (it may show people).

## 11. Enrol people with the Pi's own camera
Face data from another camera matches badly at the real door, so enrol with this camera, in this light, even for people already enrolled on the PC (E001 included). Only with each person's informed consent (what is stored, why, who can see it, how long). Record about 20 seconds of the person looking at the camera and slowly turning their head a little. Use each person's own code (E001, E002, ...):

(Pi)
```bash
.venv/bin/python scripts/pi_capture.py --clip 20 --out data/person_E001.mp4
.venv/bin/python scripts/enroll_cli.py --code E001 --name "Their Name" --from-video data/person_E001.mp4 --dry-run
```
Read the summary; if it looks right, run it again without `--dry-run`, then add them to the database and delete the clip:
```bash
.venv/bin/python scripts/enroll_cli.py --code E001 --name "Their Name" --from-video data/person_E001.mp4
.venv/bin/python scripts/seed_employees.py --from-enrollment
rm data/person_E001.mp4
```
Test with one volunteer who is deliberately not enrolled: they must show as unknown.

## 12. Start the door service
(Pi)
```bash
sudo systemctl enable --now novadoor-door
journalctl -u novadoor-door -f
```
Walk through the door. You should see `DOOR_EVENT` lines, and the dashboard's Live tab updates. Ctrl+C stops the log view (the service keeps running). It starts again by itself after a reboot or a crash.

## Daily checks and care
- `vcgencmd get_throttled` should print `throttled=0x0`. Anything else means a weak power supply or overheating.
- `docker ps` shows both containers healthy. `systemctl status novadoor-door` shows active (running).
- Backup the database: `.venv/bin/python scripts/backup_db.py` (copy the backup files to another machine).
- Never open port 8000 to the network without an HTTPS reverse proxy in front. Use the SSH tunnel from step 9.
- `data/enrollment/` is biometric data: restrict who can read it and never send it by chat or email.

## If something goes wrong
| Symptom | What to try |
|---|---|
| `ssh: could not resolve hostname` | Use the Pi's IP address instead of `novadoor.local` |
| `bash: set: pipefail: invalid option` | Windows line endings: run the `sed` line from step 4 again |
| `ModuleNotFoundError: sqlalchemy` | `.venv/bin/python -m pip install -r requirements-backend.txt` |
| `novadoor-api` keeps restarting | `docker logs novadoor-api` and send the last 20 lines |
| No picture received from the camera | Wrong source number or URL; `v4l2-ctl --list-devices`; stop the door service (`sudo systemctl stop novadoor-door`) if it is running |
| Events are late or have wrong times | Clock problem: `timedatectl`, fix network/time zone |
| `systemctl status novadoor-door` says failed | `journalctl -u novadoor-door -n 50` and send the lines; it needs `config/door.yaml` (step 10) |
| Very slow (frames per second low) | Redo step 8: `export_yolo.py --format ncnn`, smaller `image_size` |
