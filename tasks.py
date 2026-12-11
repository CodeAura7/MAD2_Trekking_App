import csv
import json
import os
import smtplib
import urllib.request
from datetime import date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from celery import Celery
from celery.schedules import crontab
from sqlalchemy import func
from config import Config

celery_app = Celery(
    "trekking_tasks",
    broker=Config.CELERY_BROKER_URL,
    backend=Config.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    timezone="Asia/Kolkata",
    enable_utc=True,
    beat_schedule={
        "daily-trek-reminders": {
            "task": "tasks.send_daily_reminders",
            "schedule": crontab(hour=8, minute=0),
        },
        "monthly-activity-report": {
            "task": "tasks.send_monthly_activity_report",
            "schedule": crontab(day_of_month=1, hour=8, minute=0),
        },
    },
)

_flask_app = None


def _get_flask_app():
    global _flask_app
    if _flask_app is None:
        from app import app as flask_app

        _flask_app = flask_app
    return _flask_app


def _send_email(to_email, subject, body_text, body_html=None):
    """Send an email using configured SMTP settings; return True if sent."""
    if not to_email:
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = Config.MAIL_FROM
    msg["To"] = to_email
    msg.attach(MIMEText(body_text, "plain"))
    if body_html:
        msg.attach(MIMEText(body_html, "html"))

    try:
        with smtplib.SMTP(Config.MAIL_SERVER, Config.MAIL_PORT, timeout=5) as server:
            if Config.MAIL_USE_TLS:
                server.starttls()
            if Config.MAIL_USERNAME and Config.MAIL_PASSWORD:
                server.login(Config.MAIL_USERNAME, Config.MAIL_PASSWORD)
            server.sendmail(Config.MAIL_FROM, [to_email], msg.as_string())
        return True
    except Exception as exc:
        print(f"[Email fallback log] To: {to_email} | Subject: {subject} | Error: {exc}")
        return False


def _send_google_chat_webhook(message_text):
    """Send reminder text to Google Chat Webhook if configured."""
    webhook_url = Config.GOOGLE_CHAT_WEBHOOK_URL
    if not webhook_url:
        return False
    try:
        payload = json.dumps({"text": message_text}).encode("utf-8")
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={"Content-Type": "application/json; charset=UTF-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return 200 <= resp.status < 300
    except Exception as exc:
        print(f"[GChat webhook fallback log] {message_text} | Error: {exc}")
        return False


def _csv_safe(value):
    """Neutralize spreadsheet formula prefixes to prevent CSV injection."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@celery_app.task(name="tasks.send_daily_reminders")
def send_daily_reminders():
    """Daily scheduled reminder for users booked on upcoming treks."""
    app = _get_flask_app()
    with app.app_context():
        from models import Trek, Booking

        today = date.today()
        horizon = today + timedelta(days=3)

        upcoming_treks = Trek.query.filter(
            Trek.status.in_(["Open", "Approved"]),
            Trek.start_date >= today,
            Trek.start_date <= horizon,
        ).all()

        reminders_sent = 0
        for trek in upcoming_treks:
            bookings = Booking.query.filter_by(trek_id=trek.id, status="Booked").all()
            for booking in bookings:
                user = booking.user
                if not user or not user.is_active or user.is_blacklisted:
                    continue

                instructions = trek.instructions or "Carry water, ID proof, and sturdy trekking shoes."
                message = (
                    f"Trek Reminder for {user.name}: '{trek.name}' at {trek.location} "
                    f"starts on {trek.start_date.isoformat()} (ends {trek.end_date.isoformat()}). "
                    f"Instructions: {instructions}"
                )

                email_ok = _send_email(
                    user.email,
                    f"Upcoming Trek Reminder: {trek.name}",
                    message,
                )
                gchat_ok = _send_google_chat_webhook(message)
                if not email_ok and not gchat_ok:
                    print(f"[Daily Reminder] {message}")
                reminders_sent += 1

        return {"reminders_processed": reminders_sent}


@celery_app.task(name="tasks.send_monthly_activity_report")
def send_monthly_activity_report():
    """Monthly scheduled HTML activity report emailed to Admin on the 1st."""
    app = _get_flask_app()
    with app.app_context():
        from flask import render_template
        from extensions import db
        from models import User, Trek, Booking

        today = date.today()
        first_of_this_month = today.replace(day=1)
        last_month_end = first_of_this_month - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        period_label = last_month_start.strftime("%B %Y")

        treks_conducted = Trek.query.filter(
            Trek.start_date >= last_month_start,
            Trek.start_date <= last_month_end,
            Trek.status.in_(["Open", "Closed", "Completed"]),
        ).count()

        period_bookings_q = (
            Booking.query.join(Trek)
            .filter(
                Trek.start_date >= last_month_start,
                Trek.start_date <= last_month_end,
                Booking.status != "Cancelled",
            )
        )
        total_bookings = period_bookings_q.count()
        users_participated = (
            db.session.query(func.count(func.distinct(Booking.user_id)))
            .join(Trek)
            .filter(
                Trek.start_date >= last_month_start,
                Trek.start_date <= last_month_end,
                Booking.status != "Cancelled",
            )
            .scalar()
            or 0
        )

        popular_rows = (
            db.session.query(
                Trek.name,
                Trek.location,
                Trek.status,
                func.count(Booking.id).label("booking_count"),
            )
            .join(Booking, Booking.trek_id == Trek.id)
            .filter(
                Trek.start_date >= last_month_start,
                Trek.start_date <= last_month_end,
                Booking.status != "Cancelled",
            )
            .group_by(Trek.id)
            .order_by(func.count(Booking.id).desc())
            .limit(10)
            .all()
        )
        popular_treks = [
            {
                "name": r.name,
                "location": r.location,
                "status": r.status,
                "bookings": int(r.booking_count),
            }
            for r in popular_rows
        ]

        admin = User.query.filter_by(role="admin").first()
        admin_name = admin.name if admin else "Admin"
        admin_email = admin.email if admin else Config.ADMIN_EMAIL

        html_body = render_template(
            "monthly_report.html",
            period_label=period_label,
            admin_name=admin_name,
            treks_conducted=treks_conducted,
            users_participated=users_participated,
            total_bookings=total_bookings,
            popular_treks=popular_treks,
        )
        plain_body = (
            f"Monthly Trekking Activity Report ({period_label})\n"
            f"Treks Conducted: {treks_conducted}\n"
            f"Users Participated: {users_participated}\n"
            f"Total Active Bookings: {total_bookings}\n"
        )

        os.makedirs(app.config["EXPORT_DIR"], exist_ok=True)
        report_filename = f"monthly_report_{last_month_start.strftime('%Y_%m')}.html"
        report_path = os.path.join(app.config["EXPORT_DIR"], report_filename)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(html_body)

        sent = _send_email(
            admin_email,
            f"Monthly Trekking Activity Report - {period_label}",
            plain_body,
            body_html=html_body,
        )
        return {
            "period": period_label,
            "email_sent": sent,
            "report_file": report_filename,
        }


@celery_app.task(bind=True, name="tasks.export_user_bookings_csv")
def export_user_bookings_csv(self, user_id):
    """Export a user's complete trekking booking history as CSV."""
    app = _get_flask_app()
    with app.app_context():
        from models import Booking

        os.makedirs(app.config["EXPORT_DIR"], exist_ok=True)
        task_id = self.request.id or "sync"
        filename = f"bookings_user_{int(user_id)}_{task_id}.csv"
        file_path = os.path.join(app.config["EXPORT_DIR"], filename)

        bookings = (
            Booking.query.filter_by(user_id=user_id)
            .order_by(Booking.booking_date.desc(), Booking.id.desc())
            .all()
        )

        with open(file_path, "w", newline="", encoding="utf-8") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(
                ["User ID", "Trek Name", "Location", "Booking Status", "Dates"]
            )
            for b in bookings:
                trek_name = b.trek.name if b.trek else "N/A"
                location = b.trek.location if b.trek else "N/A"
                booked_on = b.booking_date.strftime("%Y-%m-%d") if b.booking_date else "N/A"
                start_d = b.trek.start_date.isoformat() if b.trek and b.trek.start_date else "N/A"
                end_d = b.trek.end_date.isoformat() if b.trek and b.trek.end_date else "N/A"
                dates_str = f"Booked: {booked_on} | Trek: {start_d} to {end_d}"

                writer.writerow(
                    [
                        b.user_id,
                        _csv_safe(trek_name),
                        _csv_safe(location),
                        _csv_safe(b.status),
                        _csv_safe(dates_str),
                    ]
                )

        return {
            "user_id": user_id,
            "filename": filename,
            "row_count": len(bookings),
        }
