# NovaDoor robot: what is in this zip and what comes next

## In this zip
- config/robot.yaml: laptop test settings (Windows voice, typed answers, screen on, spoken name "Akash")
- data/test_events.jsonl: one IN (9:00) and one OUT (17:30) for E001, India time, 22 Oct 2026
- robot/smalltalk.py, robot/screen.py, robot/config.py, robot/greeter.py, scripts/run_greeter.py: varied greetings, hours worked, robot screen
- scripts/send_demo_event.py: fake a door event happening now, for live demos
- tests/test_smalltalk.py, tests/test_screen.py

## Install (PowerShell, in the novadoor folder)
    Expand-Archive -Path "$HOME\Downloads\robot_pack.zip" -DestinationPath . -Force
    .\.venv\Scripts\python.exe -m pytest tests\test_smalltalk.py tests\test_screen.py -q

## Test 1: hours (replay, Ctrl+C to stop when it has spoken)
    .\.venv\Scripts\python.exe scripts\run_greeter.py --replay data\test_events.jsonl
Expect: a morning greeting, then "... 8 hours 30 minutes ... today, Akash ...".

## Test 2: live demo with the screen
Window 1:
    .\.venv\Scripts\python.exe scripts\run_greeter.py
Open http://127.0.0.1:8765 in a browser (F11 for full screen).
Window 2:
    .\.venv\Scripts\python.exe scripts\send_demo_event.py E001 IN
    .\.venv\Scripts\python.exe scripts\send_demo_event.py E001 OUT --ago-hours 8
    .\.venv\Scripts\python.exe scripts\send_demo_event.py UNKNOWN IN
The last one makes the robot ask for a name: type the answer in window 1.
Each event shows on the screen for 12 seconds, then the screen goes back to the clock.

## Still not done (in this order)
1. Test on the real robot computer (needs: what computer, how mic/speaker/screen connect). Pi needs espeak-ng and vosk.
2. Typed-name fallback on the robot screen (touch screen) when the microphone fails.
3. Tell the host when a visitor says who they came to meet.
4. Natural voice (Piper).
5. Hardening: HTTPS, encrypted face data, scheduled backups, retention job (visitors: 90 days chosen, not scheduled yet).
6. Employee consent forms and a privacy notice (DPDP Act 2023): the robot stores face data and visitor names.
