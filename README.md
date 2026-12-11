# Trekking Management Application (V2)

A role-based Trekking Management Application built with **Flask**, **Vue 3 (CDN)**, **Bootstrap 5**, **Chart.js**, **SQLite**, **Redis**, and **Celery**.

## Setup & Running Locally

1. **Create and activate virtual environment** (already created in `.venv`):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Start Redis** (must be running on `localhost:6379` for caching and Celery):
   - Via WSL: `wsl sudo service redis-server start` (or `redis-server`)
   - Or Memurai / Docker: `docker run -p 6379:6379 redis`

3. **Start Flask API & UI**:
   ```powershell
   .\.venv\Scripts\python.exe app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.
   The SQLite database (`trekking.db`) and the single Admin account are created programmatically on startup:
   - **Admin Email:** `admin@trekking.local`
   - **Admin Password:** `admin123`

4. **Start Celery Worker** (in a second terminal):
   ```powershell
   .\.venv\Scripts\celery.exe -A tasks.celery_app worker --pool=solo --loglevel=info
   ```

5. **Start Celery Beat** (in a third terminal, for daily reminders & monthly reports):
   ```powershell
   .\.venv\Scripts\celery.exe -A tasks.celery_app beat --loglevel=info
   ```

## Optional Environment Variables
- `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` (SMTP settings for reminders & monthly HTML report)
- `GOOGLE_CHAT_WEBHOOK_URL` (Google Chat webhook URL for daily trek reminders)
- `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
