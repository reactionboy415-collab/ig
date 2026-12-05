import os
import re
import time
import threading
from datetime import datetime, timezone, timedelta
import httpx
from flask import Flask, render_template_string, redirect, url_for

app = Flask(__name__)

# --- CONFIGURATION ---
TARGET_REEL = os.environ.get(
    "TARGET_REEL", 
    "https://www.instagram.com/reel/Df3tisCRjKU/?dmpr=MTR5c2QxaGxieXM1Mw=="
)
INTERVAL_SECONDS = 24 * 60 * 60  # 24 Hours
IST = timezone(timedelta(hours=5, minutes=30))

# --- IN-MEMORY STATS STORAGE ---
stats = {
    "started_at": datetime.now(IST).strftime("%Y-%m-%d %I:%M:%S %p IST"),
    "next_run": "Waiting to trigger...",
    "total_cycles": 0,
    "views": {"success": 0, "failed": 0},
    "shares": {"success": 0, "failed": 0},
    "logs": []
}

worker_started = False
worker_lock = threading.Lock()

def add_log(service_name, status, http_code, raw_response):
    timestamp = datetime.now(IST).strftime("%Y-%m-%d %I:%M:%S %p")
    entry = {
        "time": timestamp,
        "service": service_name,
        "status": status,
        "code": http_code,
        "response": raw_response
    }
    stats["logs"].insert(0, entry)
    if len(stats["logs"]) > 50:
        stats["logs"].pop()

def run_views_task(reel_link):
    match = re.search(r'reel/([^/?]+)', reel_link)
    reel_id = match.group(1) if match else None
    if not reel_id:
        stats["views"]["failed"] += 1
        add_log("Views", "FAILED", "N/A", "Invalid Reel Link")
        return

    target_url = f"https://www.instagram.com/reel/{reel_id}/"
    api_endpoint = "https://leofame.com/free-instagram-views?api=1"

    headers = {
        "host": "leofame.com",
        "sec-ch-ua-platform": '"Android"',
        "user-agent": "Mozilla/5.0 (Linux; Android 12; LAVA Blaze Build/SP1A.210812.016) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.7499.116 Mobile Safari/537.36",
        "sec-ch-ua": '"Android WebView";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
        "content-type": "application/x-www-form-urlencoded",
        "x-requested-with": "mark.via.gp",
        "origin": "https://leofame.com",
        "referer": "https://leofame.com/free-instagram-views",
        "accept-language": "en-IN,en-US;q=0.9,en;q=0.8",
        "accept": "*/*"
    }

    timeout_cfg = httpx.Timeout(20.0, connect=10.0)

    try:
        with httpx.Client(http2=True, timeout=timeout_cfg, follow_redirects=True) as client:
            client.get("https://leofame.com/free-instagram-views", headers={"User-Agent": headers["user-agent"]})
            server_token = client.cookies.get("token")

            if not server_token:
                stats["views"]["failed"] += 1
                add_log("Views", "FAILED", "No Cookie", "Could not grab token (Render IP likely blocked by Cloudflare/Leofame)")
                return

            payload = {
                "token": server_token,
                "timezone_offset": "Asia/Calcutta",
                "free_link": target_url,
                "quantity": "400"
            }

            response = client.post(api_endpoint, data=payload, headers=headers)
            raw_text = response.text.strip()

            if '"success":"Success"' in raw_text or '"success":true' in raw_text.lower():
                stats["views"]["success"] += 1
                add_log("Views", "SUCCESS", response.status_code, raw_text)
            else:
                stats["views"]["failed"] += 1
                add_log("Views", "FAILED", response.status_code, raw_text[:300])

    except Exception as e:
        stats["views"]["failed"] += 1
        add_log("Views", "ERROR", "Exception", str(e))

def run_shares_task(reel_link):
    match = re.search(r'reel/([^/?]+)', reel_link)
    reel_id = match.group(1) if match else None
    if not reel_id and "instagram.com/reel/" not in reel_link:
        stats["shares"]["failed"] += 1
        add_log("Shares", "FAILED", "N/A", "Invalid Reel Link")
        return

    page_url = "https://leofame.com/free-instagram-shares"
    api_endpoint = "https://leofame.com/free-instagram-shares?api=1"

    headers = {
        "host": "leofame.com",
        "sec-ch-ua-platform": '"Android"',
        "user-agent": "Mozilla/5.0 (Linux; Android 12; LAVA Blaze Build/SP1A.210812.016) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.8078.47 Mobile Safari/537.36",
        "sec-ch-ua": '"Not:A-Brand";v="8", "Chromium";v="156", "Android WebView";v="156"',
        "sec-ch-ua-mobile": "?1",
        "content-type": "application/x-www-form-urlencoded",
        "x-requested-with": "mark.via.gp",
        "origin": "https://leofame.com",
        "referer": "https://leofame.com/free-instagram-shares",
        "accept-language": "en-IN,en-US;q=0.9,en;q=0.8",
        "accept": "*/*"
    }

    timeout_cfg = httpx.Timeout(20.0, connect=10.0)

    try:
        with httpx.Client(http2=True, timeout=timeout_cfg, follow_redirects=True) as client:
            client.get(page_url, headers={"User-Agent": headers["user-agent"]})
            server_token = client.cookies.get("token")

            if not server_token:
                stats["shares"]["failed"] += 1
                add_log("Shares", "FAILED", "No Cookie", "Could not grab token (Render IP likely blocked by Cloudflare/Leofame)")
                return

            payload = {
                "token": server_token,
                "timezone_offset": "Asia/Calcutta",
                "timezone_offset_2": "1234",
                "free_link": reel_link,
                "quantity": "100"
            }

            response = client.post(api_endpoint, data=payload, headers=headers)
            raw_text = response.text.strip()

            if '"success":"Success"' in raw_text or 'success' in raw_text.lower():
                stats["shares"]["success"] += 1
                add_log("Shares", "SUCCESS", response.status_code, raw_text)
            else:
                stats["shares"]["failed"] += 1
                add_log("Shares", "FAILED", response.status_code, raw_text[:300])

    except Exception as e:
        stats["shares"]["failed"] += 1
        add_log("Shares", "ERROR", "Exception", str(e))

def execute_both_tasks():
    stats["total_cycles"] += 1
    stats["next_run"] = "Executing tasks right now..."
    run_views_task(TARGET_REEL)
    time.sleep(5)
    run_shares_task(TARGET_REEL)
    next_time = datetime.now(IST) + timedelta(seconds=INTERVAL_SECONDS)
    stats["next_run"] = next_time.strftime("%Y-%m-%d %I:%M:%S %p IST")

def scheduler_loop():
    while True:
        execute_both_tasks()
        time.sleep(INTERVAL_SECONDS)

@app.before_request
def ensure_worker_running():
    global worker_started
    if not worker_started:
        with worker_lock:
            if not worker_started:
                worker_started = True
                threading.Thread(target=scheduler_loop, daemon=True).start()

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta http-equiv="refresh" content="10">
    <title>Leofame 24H Automation Monitor</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 20px; }
        .container { max-width: 900px; margin: auto; }
        .header-row { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
        h1 { color: #38bdf8; font-size: 22px; margin: 0; }
        .btn { background: #38bdf8; color: #0f172a; text-decoration: none; padding: 8px 14px; border-radius: 6px; font-weight: bold; font-size: 13px; }
        .meta { color: #94a3b8; font-size: 13px; margin: 10px 0 20px 0; line-height: 1.6; }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 25px; }
        .card { background: #1e293b; padding: 15px; border-radius: 10px; border: 1px solid #334155; }
        .card h3 { margin: 0 0 10px 0; font-size: 14px; color: #94a3b8; text-transform: uppercase; }
        .stat-row { display: flex; justify-content: space-between; font-size: 16px; font-weight: bold; margin: 5px 0; }
        .green { color: #4ade80; }
        .red { color: #f87171; }
        table { width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 10px; overflow: hidden; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #334155; font-size: 13px; }
        th { background: #020617; color: #38bdf8; }
        .badge { padding: 3px 8px; border-radius: 5px; font-weight: bold; font-size: 11px; }
        .badge-success { background: #064e3b; color: #34d399; }
        .badge-failed { background: #7f1d1d; color: #fca5a5; }
        .resp-box { font-family: monospace; background: #0f172a; padding: 6px; border-radius: 4px; word-break: break-all; max-width: 400px; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header-row">
            <h1>🚀 Automation Status Dashboard</h1>
            <a href="/run-now" class="btn">⚡ Trigger Now</a>
        </div>
        <div class="meta">
            <strong>Target Reel:</strong> {{ reel }}<br>
            <strong>Server Started:</strong> {{ stats.started_at }} | 
            <strong>Next Scheduled Call:</strong> {{ stats.next_run }} | 
            <strong>Total Cycles:</strong> {{ stats.total_cycles }} (Auto-refreshes every 10s)
        </div>

        <div class="grid">
            <div class="card">
                <h3>👁️ Views API</h3>
                <div class="stat-row"><span>Successful:</span> <span class="green">{{ stats.views.success }}</span></div>
                <div class="stat-row"><span>Failed:</span> <span class="red">{{ stats.views.failed }}</span></div>
            </div>
            <div class="card">
                <h3>🔁 Shares API</h3>
                <div class="stat-row"><span>Successful:</span> <span class="green">{{ stats.shares.success }}</span></div>
                <div class="stat-row"><span>Failed:</span> <span class="red">{{ stats.shares.failed }}</span></div>
            </div>
        </div>

        <table>
            <thead>
                <tr>
                    <th>Time (IST)</th>
                    <th>Task</th>
                    <th>Status</th>
                    <th>HTTP</th>
                    <th>Exact Server Response</th>
                </tr>
            </thead>
            <tbody>
                {% for log in stats.logs %}
                <tr>
                    <td>{{ log.time }}</td>
                    <td><strong>{{ log.service }}</strong></td>
                    <td>
                        <span class="badge {{ 'badge-success' if log.status == 'SUCCESS' else 'badge-failed' }}">
                            {{ log.status }}
                        </span>
                    </td>
                    <td>{{ log.code }}</td>
                    <td><div class="resp-box">{{ log.response }}</div></td>
                </tr>
                {% else %}
                <tr><td colspan="5" style="text-align:center;">Initializing worker... refreshing in 10s.</td></tr>
                {% endfor %}
            </tbody>
        </table>
    </div>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE, stats=stats, reel=TARGET_REEL)

@app.route("/ping")
def ping():
    return {"status": "alive", "cycles": stats["total_cycles"]}, 200

@app.route("/run-now")
def run_now():
    threading.Thread(target=execute_both_tasks, daemon=True).start()
    return redirect(url_for("index"))

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
