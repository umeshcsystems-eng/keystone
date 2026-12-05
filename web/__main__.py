"""
Run Keystone's web chat on your own machine.

    python -m web                 # http://127.0.0.1:8000, opens your browser
    python -m web --port 8080 --no-browser

It listens on 127.0.0.1 only, so nothing outside this computer can reach it.
Needs Postgres running (docker compose up -d) and ANTHROPIC_API_KEY for answers.
"""
import argparse
import threading
import webbrowser

import uvicorn

ap = argparse.ArgumentParser(prog="python -m web")
ap.add_argument("--port", type=int, default=8000)
ap.add_argument("--no-browser", action="store_true")
args = ap.parse_args()

url = f"http://127.0.0.1:{args.port}"
print(f"\n  Keystone web chat: {url}   (Ctrl+C to stop)\n")
if not args.no_browser:
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
uvicorn.run("web.app:app", host="127.0.0.1", port=args.port, log_level="warning")
