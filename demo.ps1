# NovaDoor one-command laptop demo.  In the novadoor folder:
#   .\demo.ps1            starts the database, backend (dashboard) and robot, and opens both screens
#   .\demo.ps1 -Events    then sends a demo day to the robot: arrival, leaving, and an unknown visitor
param([switch]$Events)
$py = ".\.venv\Scripts\python.exe"

if ($Events) {
    & $py scripts\send_demo_event.py E001 IN
    Start-Sleep 14
    & $py scripts\send_demo_event.py E001 OUT --ago-hours 8
    Start-Sleep 14
    & $py scripts\send_demo_event.py UNKNOWN IN
    Write-Host "Sent. Answer the robot's questions in its window (type them), then open the Visitors tab on the dashboard."
    return
}

docker compose -f docker/docker-compose.yml up -d
Start-Process powershell -ArgumentList "-NoExit", "-Command", "$py scripts\run_backend.py"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "$py scripts\run_greeter.py"
Start-Sleep 10
Start-Process "http://127.0.0.1:8000/"
Start-Process "http://127.0.0.1:8765/"
Write-Host "Running. When both pages are open, run:  .\demo.ps1 -Events"
