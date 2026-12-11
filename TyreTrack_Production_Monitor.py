Warning: truncated output (original token count: 83658)
Total output lines: 6858

# TYRETRACK_YELLOW_LINE_SMALL_MP4_NO_YARD_V2
# TYRECYCLE | TYRETRACK
# Windows 11 conveyor tyre counter
# OAK stream/count update 2026-10-08: independent MP4 writer; matched-frame
# AI view; confidence-gated track continuation; stable-side crossings.
# Reduced OAK stream: 640x360 at 20 FPS; MP4 and preview match 20 FPS.
# Requires on-site validation; does not change detector weights.

import configparser
import hashlib
import csv
import math
import numpy as np
# Load ORT before torch/Ultralytics and their Windows DLL search paths. Loading
# torch first can make ORT's native module fail initialization on Windows.
try:
    import onnxruntime as _overlap_ort
except ImportError:
    _overlap_ort = None  # Original counting stays available; V8 reports its fault.
import os
import shutil
import smtplib
import no_count_replies
import sqlite3
import sys
import threading
from conveyor_stop import load_config as load_stop_config, stop_request
import queue
import json
import random
import celebration_library
import tyre_weight
import uuid
from dataclasses import asdict
from classification_review import ReviewStore, comparison
from belt_width_assist import BeltSettings, BeltWidthAssist, confirmed_site_width
from three_class_size import ThreeClassSizer, LABELS as SIZE_LABELS
from PyQt5.QtCore import QLockFile
import time
import traceback
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.image import MIMEImage
from pathlib import Path

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
_PORTABLE_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
os.environ["YOLO_CONFIG_DIR"] = str(_PORTABLE_ROOT / "data" / "detector-settings")
(_PORTABLE_ROOT / "data" / "detector-settings").mkdir(parents=True, exist_ok=True)



# Keep DLL search-directory handles alive for the process lifetime.
_DLL_DIR_HANDLES = []
if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
    _site_libraries = Path(sys.executable).resolve().parent / "Lib" / "site-packages"
    if _site_libraries.is_dir():
        _DLL_DIR_HANDLES.append(os.add_dll_directory(str(_site_libraries)))


def bootstrap_frozen_dlls():
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return

    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    exe_dir = Path(sys.executable).parent
    candidates = (
        base,
        base / "torch" / "lib",
        base / "cv2",
        exe_dir / "_internal",
        exe_dir / "_internal" / "torch" / "lib",
    )

    seen = set()
    for directory in candidates:
        try:
            directory = directory.resolve()
            key = str(directory).lower()
            if directory.exists() and key not in seen:
                seen.add(key)
                os.environ["PATH"] = (
                    str(directory)
                    + os.pathsep
                    + os.environ.get("PATH", "")
                )
                if hasattr(os, "add_dll_directory"):
                    _DLL_DIR_HANDLES.append(
                        os.add_dll_directory(str(directory))
                    )
        except Exception:
            pass


bootstrap_frozen_dlls()

import cv2
from ultralytics import YOLO
from count_line import segment_bounds, crosses_segment, count_point
from three_line import ThreeLineCounter, simulation_checks, line_segments
from hourly_dashboard import hourly_snapshot, brisbane_now
from foreign_startup import foreign_enabled_at_startup
from foreign_alarm import CLASSES, OAK_CLASSES, ClearEvidence, ForeignPresence, in_region, read_json, write_json, set_password, verify_password, make_tone

from PyQt5.QtCore import Qt, QThread, QTimer, QEvent, QPoint, QPointF, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QBoxLayout,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QInputDialog,
    QLineEdit,
    QLayout,
    QHBoxLayout,
    QGridLayout,
    QProgressBar,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QVBoxLayout,
    QWidget,
)

try:
    import depthai as dai
    DEPTHAI_OK = True
except Exception:
    dai = None
    DEPTHAI_OK = False


APP_NAME = "TYRECYCLE | TYRETRACK"
MODEL_NAME = "tyre_detector.pt"
CELEBRATION_SOUNDS={
    'voicy_01': ('R4V3 B0Y', 'celebration_sounds/voicy_01.wav'),
    'voicy_02': ('The Claim Is On You, The Sights Are On Me', 'celebration_sounds/voicy_02.wav'),
    'voicy_03': ('Notice Me', 'celebration_sounds/voicy_03.wav'),
    'voicy_04': ('Shaking At The Knees', 'celebration_sounds/voicy_04.wav'),
    'voicy_05': ("Come On, Come On, Lovin' For The Money", 'celebration_sounds/voicy_05.wav'),
    'voicy_06': ('You Shook Me All Night Long', 'celebration_sounds/voicy_06.wav'),
    'voicy_07': ('Aussie POL Siren', 'celebration_sounds/voicy_07.wav'),
    'voicy_08': ("I'm Not Joking", 'celebration_sounds/voicy_08.wav'),
    'voicy_09': ('I See You Buddy', 'celebration_sounds/voicy_09.wav'),
    'voicy_10': ('Who Made Who, Who Made You', 'celebration_sounds/voicy_10.wav'),
    'voicy_11': ('Pretty amazing feeling', 'celebration_sounds/voicy_11.wav'),
    'voicy_12': ('Berserk', 'celebration_sounds/voicy_12.wav'),
    'voicy_13': ('goin for me floppa', 'celebration_sounds/voicy_13.wav'),
    'voicy_14': ("It's difficult after that result", 'celebration_sounds/voicy_14.wav'),
    'voicy_15': ('BANG TOOM TANG TOUTOLOUGEN', 'celebration_sounds/voicy_15.wav'),
    'voicy_16': ('Australian anthem pt 3', 'celebration_sounds/voicy_16.wav'),
    'voicy_17': ('Australian Anthem pt 4', 'celebration_sounds/voicy_17.wav'),
    'voicy_18': ('Hells Bells', 'celebration_sounds/voicy_18.wav'),
    'voicy_19': ('Aboriginal Sounds', 'celebration_sounds/voicy_19.wav'),
    'voicy_20': ('Stunning', 'celebration_sounds/voicy_20.wav'),
    'voicy_21': ('Gerrard You Beauty', 'celebration_sounds/voicy_21.wav'),
}

OAK_NAME = "OAK-D S2 PoE / CAT5"
OAK_TEST_NAME = "OAK-D S2 / MANUAL TEST"

IOU_DEFAULT = 0.50
INFERENCE_SIZE = 480

# V4.8 counting configuration
V48_HYSTERESIS_PX = 5
V48_MAX_TRACK_GAP = 20
V48_AGNOSTIC_NMS = True


# Match the 15 FPS camera; fewer redundant GUI callbacks.
OAK_PREVIEW_INTERVAL_MS = 67

# Draw the detector geometry faithfully; cosmetic shrinking does not improve detection.
VISUAL_BOX_INSET = 0.0

# Existing conservative conveyor-sized false-positive guard.
MAX_BOX_WIDTH_RATIO = 0.68
MAX_BOX_HEIGHT_RATIO = 0.70
MAX_BOX_AREA_RATIO = 0.32
MAX_BOX_ASPECT_RATIO = 3.60

RECORD_OAK_VIDEO = False
AUTO_TRAINING_RECORDING = False
_EMAIL_LOCK = threading.Lock()
_LAST_REPLY_CHECK = 0.0
_OAK_IDLE_LOCK = threading.Lock()
_OAK_IDLE_SECONDS = 10 * 60
_OAK_IDLE = {
    "last_frame": None,
    "since": None,
    "last_count_id": None,
    "sent": False,
    "retry_after": 0.0,
}


def app_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(name):
    bundled = Path(getattr(sys, "_MEIPASS", app_dir())) / name
    return bundled if bundled.exists() else app_dir() / name


DATA = app_dir() / "data"
REPORTS = app_dir() / "reports"
OAK_RECORDINGS = DATA / "oak_recordings"
PRIVATE_CONFIG_DIR = DATA / "private_config"

for directory in (
    DATA,
    REPORTS,
    OAK_RECORDINGS,
    PRIVATE_CONFIG_DIR,
):
    directory.mkdir(parents=True, exist_ok=True)

DB = DATA / "tyretrack.db"
LOG = DATA / "tyretrack.log"
EMAIL_INI = PRIVATE_CONFIG_DIR / "email_config.ini"


def log(message):
    try:
        with LOG.open("a", encoding="utf-8") as file:
            file.write(
                f"{datetime.now().isoformat(timespec='seconds')} "
                f"{message}\n"
            )
    except Exception:
        pass


def init_db():
    with sqlite3.connect(DB, timeout=15) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS counts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                source TEXT,
                track_id INTEGER,
                confidence REAL
            )
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS state (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )

        columns = {
            row[1] for row in con.execute("PRAGMA table_info(counts)")
        }
        if "metric_utc" not in columns:
            con.execute("ALTER TABLE counts ADD COLUMN metric_utc REAL")
        if "tyre_type" not in columns:
            con.execute(
                "ALTER TABLE counts "
                "ADD COLUMN tyre_type TEXT DEFAULT 'unknown'"
            )
        con.execute("CREATE INDEX IF NOT EXISTS counts_source_metric ON counts(source,metric_utc)")
        con.execute("CREATE INDEX IF NOT EXISTS counts_source_ts ON counts(source,ts)")
        if "class_confidence" not in columns:
            con.execute(
                "ALTER TABLE counts "
                "ADD COLUMN class_confidence REAL DEFAULT 0"
            )


def get_state(key, default=""):
    with sqlite3.connect(DB, timeout=15) as con:
        row = con.execute(
            "SELECT value FROM state WHERE key=?",
            (key,),
        ).fetchone()
    return row[0] if row else default


def set_state(key, value):
    with sqlite3.connect(DB, timeout=15) as con:
        con.execute(
            """
            INSERT INTO state(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (key, str(value)),
        )


def db_count_since(start):
    with sqlite3.connect(DB, timeout=15) as con:
        return con.execute(
            "SELECT COUNT(*) FROM counts WHERE ts>=?",
            (start.isoformat(),),
        ).fetchone()[0]


def db_count_between(start, end):
    """Count persisted events in the clock hour, without clearing history."""
    with sqlite3.connect(DB, timeout=15) as con:
        return con.execute(
            "SELECT COUNT(*) FROM counts WHERE ts>=? AND ts<?",
            (start.isoformat(), end.isoformat()),
        ).fetchone()[0]


def db_total():
    with sqlite3.connect(DB, timeout=15) as con:
        return con.execute(
            "SELECT COUNT(*) FROM counts"
        ).fetchone()[0]



from collections import defaultdict

def tyre_class_name(name):
    name = str(name).strip().lower()

    if name in ("standard_suv","heavy_4x4","truck"):return name
    if name == "passenger":
        return "passenger"

    if name in ("4x4", "suv", "suv/4x4", "suv / 4x4"):
        return "4x4"

    return "unknown"


def tyre_class_vote(votes):
    if not votes:
        return "unknown", 0.0

    passenger = float(votes.get("passenger", 0))
    suv = float(votes.get("4x4", 0))

    total = passenger + suv

    if total <= 0:
        return "unknown", 0.0

    if passenger >= suv:
        return "passenger", passenger / total

    return "4x4", suv / total


def classification_counts(start=None, end=None, source=None):
    conditions = []
    params = []

    if start is not None:
        conditions.append("ts >= ?")
        params.append(start.isoformat())

    if end is not None:
        conditions.append("ts < ?")
        params.append(end.isoformat())

    if source is not None:
        conditions.append("source = ?")
        params.append(source)

    where = (
        " WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with sqlite3.connect(DB, timeout=15) as con:
        rows = con.execute(
            "SELECT tyre_type, COUNT(*) FROM counts"
            + where
            + " GROUP BY tyre_type",
            params
        ).fetchall()

    result = {
        "passenger": 0,
        "4x4": 0, "standard_suv": 0, "heavy_4x4": 0, "truck": 0,
        "unknown": 0
    }

    for name, count in rows:
        result[tyre_class_name(name)] += count

    return result


def log_oak_test_count(source, track_id, confidence, tyre_type, class_confidence):
    # Use an independent DB, so legacy CSV exports cannot absorb manual tests.
    with sqlite3.connect(DATA / "oak_manual_tests.db", timeout=15) as con:
        con.execute("CREATE TABLE IF NOT EXISTS counts (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, source TEXT, track_id INTEGER, confidence REAL, tyre_type TEXT, class_confidence REAL, metric_utc REAL)")
        con.execute("INSERT INTO counts(ts,source,track_id,confidence,tyre_type,class_confidence,metric_utc) VALUES(?,?,?,?,?,?,?)",
                    (brisbane_now().isoformat(),source,int(track_id),float(confidence),
                     tyre_class_name(tyre_type),float(class_confidence),time.time()))


def log_count(
    source,
    track_id,
    confidence,
    tyre_type="unknown",
    class_confidence=0.0,
    counted_at=None
):
    if source == OAK_TEST_NAME:
        log_oak_test_count(source,track_id,confidence,tyre_type,class_confidence)
        return
    tyre_type = tyre_class_name(tyre_type)

    with sqlite3.connect(DB, timeout=15) as con:
        con.execute(
            """
            INSERT INTO counts(
                ts,source,track_id,confidence,
                tyre_type,class_confidence,metric_utc
            )
            VALUES(?,?,?,?,?,?,?)
            """,
            (
                counted_at.isoformat() if counted_at is not None else datetime.now().isoformat(),
                source,
                int(track_id),
                float(confidence),
                tyre_type,
                float(class_confidence),
                counted_at.timestamp() if counted_at is not None else time.time()
            )
        )



def export_classification_csv(day=None):
    """Export hourly Passenger / SUV / Unknown totals."""

    if day is None:
        day = datetime.now().date()

    start = datetime.combine(
        day,
        datetime.min.time()
    )

    end = start + timedelta(days=1)

    output = REPORTS / (
        f"TyreTrack_Classification_{day:%Y%m%d}.csv"
    )

    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with sqlite3.connect(DB, timeout=15) as con:
        rows = con.execute(
            """
            SELECT
                substr(ts, 12, 2) AS hour,
                tyre_type,
                COUNT(*)
            FROM counts
            WHERE ts >= ? AND ts < ?
            GROUP BY hour, tyre_type
            ORDER BY hour, tyre_type
            """,
            (
                start.isoformat(),
                end.isoformat()
            )
        ).fetchall()

    hours = {}

    for hour, tyre_type, count in rows:
        if hour not in hours:
            hours[hour] = {
                "passenger": 0,
                "4x4": 0, "standard_suv": 0, "heavy_4x4": 0, "truck": 0,
                "unknown": 0
            }

        category = tyre_class_name(tyre_type)
        hours[hour][category] += count

    with open(
        output,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "Date",
            "Hour",
            "Passenger",
            "Legacy SUV / 4x4",
            "Standard SUV",
            "Heavy 4x4 / light truck",
            "Full-size truck (legacy)",
            "Unknown",
            "Total"
        ])

        for hour, totals in sorted(hours.items()):
            passenger = totals["passenger"]
            suv = totals["4x4"]
            unknown = totals["unknown"]

            writer.writerow([
                str(day),
                hour,
                passenger,
                suv,
                totals["standard_suv"],totals["heavy_4x4"],totals["truck"],
                unknown,
                sum(totals.values())
            ])

    return output


def export_daily_csv(day=None):
    """Total-only daily report; retain all stored count records."""
    if day is None:
        day = datetime.now().date()
    elif isinstance(day, str):
        day = datetime.fromisoformat(day).date()

    start = datetime.combine(day, datetime.min.time())
    end = start + timedelta(days=1)

    with sqlite3.connect(DB, timeout=15) as con:
        rows = con.execute(
            "SELECT ts FROM counts WHERE ts>=? AND ts<?",
            (start.isoformat(), end.isoformat()),
        ).fetchall()

    hourly = [0] * 24
    for (timestamp,) in rows:
        try:
            hourly[datetime.fromisoformat(timestamp).hour] += 1
        except ValueError:
            log(f"Invalid count timestamp: {timestamp!r}")

    path = REPORTS / f"TyreTrack_{day.isoformat()}.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["Date", "Hour", "Total"])
        for hour, count in enumerate(hourly):
            if count:
                writer.writerow(
                    [
                        day.strftime("%d/%m/%Y"),
                        f"{hour:02d}:00-{hour:02d}:59",
                        count,
                    ]
                )
        writer.writerow([])
        writer.writerow(["TOTAL", "", sum(hourly)])

    return path


def ensure_email_config():
    if not EMAIL_INI.exists():
        EMAIL_INI.write_text(
            "[EMAIL]\n"
            "sender_email = your_gmail@gmail.com\n"
            "sender_app_password = your_app_password\n"
            "recipient_email = recipient@example.com\n"
            "foreign_alert_recipient = \n"
            "supervisor_email = supervisor@example.com\n",
            encoding="utf-8",
        )


def email_settings():
    ensure_email_config()
    config = configparser.ConfigParser(interpolation=None)
    config.read(EMAIL_INI, encoding="utf-8")

    sender = config.get(
        "EMAIL", "sender_email", fallback=""
    ).strip()
    password = config.get(
        "EMAIL", "sender_app_password", fallback=""
    ).replace(" ", "")
    recipient = config.get(
        "EMAIL", "recipient_email", fallback=""
    ).strip()
    foreign_recipient = config.get(
        "EMAIL", "foreign_alert_recipient", fallback=""
    ).strip()
    valid_recipient = lambda address: bool(address and "example.com" not in address)

    if not valid_recipient(recipient) and valid_recipient(foreign_recipient):
        recipient = foreign_recipient
    if (
        not sender
        or "your_" in sender
        or not password
        or "your_" in password
        or not valid_recipient(recipient)
    ):
        return None

    return sender, password, recipient


def foreign_alert_recipient():
    """Use a dedicated foreign-alert address, falling back to the normal report recipient."""
    config = configparser.ConfigParser(interpolation=None)
    config.read(EMAIL_INI, encoding="utf-8")
    address = config.get("EMAIL", "foreign_alert_recipient", fallback="").strip()
    if address and "example.com" not in address:
        return address
    settings = email_settings()
    return settings[2] if settings else ""


def supervisor_recipient():
    """Separate supervisor address; falls back to existing report recipient."""
    config = configparser.ConfigParser(interpolation=None)
    config.read(EMAIL_INI, encoding="utf-8")
    address = config.get("EMAIL", "supervisor_email", fallback="").strip()
    if not address or "example.com" in address:
        settings = email_settings()
        return settings[2] if settings else ""
    return address


def send_message(subject, body, snapshot=None, recipient_override=None):
    settings = email_settings()
    if settings is None:
        log(f"Email waiting for configuration: {EMAIL_INI}")
        return False

    sender, password, recipient = settings
    recipient = recipient_override or recipient
    message = MIMEMultipart() if snapshot and Path(snapshot).is_file() else MIMEText(body)
    if message.is_multipart():
        message.attach(MIMEText(body))
        with open(snapshot, "rb") as picture:
            attachment = MIMEImage(picture.read())
        attachment.add_header("Content-Disposition", "attachment", filename="TyreTrack_Foreign_Alert.jpg")
        message.attach(attachment)
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient

    try:
        with smtplib.SMTP_SSL(
            "smtp.gmail.com", 465, timeout=20
        ) as smtp:
            smtp.login(sender, password)
            smtp.send_message(message)
        log(f"Gmail accepted: {subject}")
        return True
    except Exception as exc:
        log(
            f"Gmail failed: {type(exc).__name__}: {exc}"
        )
        return False


DASHBOARD_SNAPSHOT = DATA / "dashboard_snapshot.png"

def production_snapshot(now=None):
    """Single Brisbane-time source for dashboard and reporting. OAK events only."""
    now = (now or brisbane_now()).astimezone(brisbane_now().tzinfo)
    day_start = now.replace(hour=5, minute=0, second=0, microsecond=0)
    cutoff = day_start.replace(hour=17, minute=5)
    effective = min(max(now, day_start), cutoff)
    with sqlite3.connect(DB, timeout=15) as con:
        slots, best, _ = hourly_snapshot(con, source=OAK_NAME, now=effective)
        rows = con.execute("SELECT ts, metric_utc FROM counts WHERE source=? AND ((metric_utc>=? AND metric_utc<?) OR (metric_utc IS NULL AND ts>=? AND ts<?)) ORDER BY id",
                           (OAK_NAME,day_start.timestamp(),cutoff.timestamp(),day_start.replace(tzinfo=None).isoformat(),cutoff.replace(tzinfo=None).isoformat())).fetchall()
        all_time = con.execute("SELECT COUNT(*) FROM counts WHERE source=?", (OAK_NAME,)).fetchone()[0]
    events = []
    for ts, epoch in rows:
        try:
            stamp = (datetime.fromtimestamp(epoch, now.tzinfo) if epoch is not None
                     else datetime.fromisoformat(ts).replace(tzinfo=now.tzinfo))
            if day_start <= stamp < cutoff and stamp <= effective:
                events.append(stamp)
        except (ValueError, TypeError, OverflowError):
            continue
    events.sort()
    # The No Count incident window is scoped to this Brisbane shift only.
    # Weekends and pre-shift hours must not accrue new incidents.
    active_shift = now.weekday() < 5 and day_start <= now < cutoff
    incidents = 0
    alert_times = []
    no_flow = 0.0
    if events:
        for previous, following in zip([day_start] + events[:-1], events):
            gap = (following - previous).total_seconds()
            if gap >= 600:
                incidents += 1
                alert_times.append(previous + timedelta(minutes=10))
                no_flow += gap
        trailing = max(0, (effective - events[-1]).total_seconds())
        if trailing >= 600:
            incidents += 1
            alert_times.append(events[-1] + timedelta(minutes=10))
            no_flow += trailing
        status = "WEEKEND" if now.weekday() >= 5 else "CLOSED" if now >= cutoff else "NOT OPEN" if now < day_start else "NO COUNT" if trailing >= 600 else "RUNNING"
    else:
        trailing = max(0, (effective - day_start).total_seconds())
        if active_shift and trailing >= 600:
            incidents = 1
            alert_times.append(day_start + timedelta(minutes=10))
            no_flow = trailing
        status = "WEEKEND" if now.weekday() >= 5 else "CLOSED" if now >= cutoff else "NOT OPEN" if now < day_start else "NO COUNT" if trailing >= 600 else "WAITING"
    current = next((slot for slot in slots if slot['start'] and slot['start'] <= effective < slot['end']), None)
    recent = sum(1 for event in events if effective - timedelta(minutes=5) <= event <= effective)
    return dict(day_start=day_start, day_end=cutoff, daily=len(events), all_time=all_time,
                current_hour=current['count'] if current else 0,
                best_count=best['count'] if best else 0,
                no_count_incidents=incidents, no_flow_minutes=no_flow / 60,
                no_count_status=status, alert_times=alert_times, flow_per_minute=recent / 5)


def best_daily_record(now=None):
    from dashboard_history import best_daily
    return best_daily(DB,OAK_NAME,now or brisbane_now())


def production_report_counts(start, end):
    """One OAK-only database query for hourly, daily and classification counts."""
    brisbane = timezone(timedelta(hours=10))
    def as_brisbane(value):
        return value.replace(tzinfo=brisbane) if value.tzinfo is None else value.astimezone(brisbane)
    start, end = as_brisbane(start), as_brisbane(end)
    day_start = start.replace(hour=5, minute=0, second=0, microsecond=0)
    with sqlite3.connect(DB, timeout=15) as con:
        rows = con.execute(
            "SELECT metric_utc, tyre_type FROM counts "
            "WHERE source=? AND metric_utc>=? AND metric_utc<? ORDER BY metric_utc",
            (OAK_NAME, day_start.timestamp(), end.timestamp())
        ).fetchall()
        all_time = con.execute("SELECT COUNT(*) FROM counts WHERE source=?", (OAK_NAME,)).fetchone()[0]
    hourly_types = {"passenger": 0, "4x4": 0, "standard_suv": 0, "heavy_4x4": 0, "truck": 0, "unknown": 0}
    daily_types = {"passenger": 0, "4x4": 0, "standard_suv": 0, "heavy_4x4": 0, "truck": 0, "unknown": 0}
    hourly = 0
    for epoch, tyre_type in rows:
        kind = tyre_class_name(tyre_type)
        daily_types[kind] += 1
        if start.timestamp() <= epoch < end.timestamp():
            hourly += 1
            hourly_types[kind] += 1
    return dict(hourly=hourly, daily=len(rows), all_time=all_time,
                hourly_types=hourly_types, daily_types=daily_types,
                start=start, end=end)


def build_hourly_report(start, end):
    """Pure report formatter; used by live SMTP and the offline validation suite."""
    r = production_report_counts(start, end)
    start, end = r['start'], r['end']
    h, d = r['hourly_types'], r['daily_types']
    period_minutes = (end-start).total_seconds()/60
    flow = r['hourly'] / period_minutes if period_minutes > 0 else 0.0
    body = (
        "TYRECYCLE | TYRETRACK\n\n"
        f"Period: {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} (Brisbane time)\n\n"
        f"OAK HOURLY TOTAL: {r['hourly']}\n"
        f"Passenger: {h['passenger']}\n"
        f"SUV / 4x4: {h['4x4']}\n"
        f"Standard SUV: {h.get('standard_suv',0)}\n"
        f"Heavy 4x4 / light truck: {h.get('heavy_4x4',0)}\n"
        f"Full-size truck (legacy): {h.get('truck',0)}\n"
        f"Unknown: {h['unknown']}\n\n"
        "HOURLY EPU WEIGHT BY CLASS:\n"
        f"{tyre_weight.hourly_epu_report(h)}\n\n"
        f"AVERAGE FLOW: {flow:.2f} tyres/min\n\n"
        f"OAK DAILY TOTAL: {r['daily']}\n"
        f"Passenger: {d['passenger']}\n"
        f"SUV / 4x4: {d['4x4']}\n"
        f"Standard SUV: {d.get('standard_suv',0)}\n"
        f"Heavy 4x4 / light truck: {d.get('heavy_4x4',0)}\n"
        f"Full-size truck (legacy): {d.get('truck',0)}\n"
        f"Unknown: {d['unknown']}\n\n"
        f"ALL-TIME TOTAL: {r['all_time']}\n"
        "Video-file and webcam tests are excluded.\n"
        "A zero count does not prove that the camera was online.\n"
    )
    subject = f"TYRETRACK OAK Hourly Count - {start:%Y-%m-%d %H:%M} - {r['hourly']} tyres"
    return subject, body


def send_hourly_email(start, end):
    subject, body = build_hourly_report(start, end)
    try:
        body += "\n" + no_count_replies.summary(DB, start.strftime("%Y-%m-%d"))
    except Exception as exc:
        log(f"Supervisor report summary unavailable: {exc}")
    return send_message(subject, body, DASHBOARD_SNAPSHOT)


def oak_in_operating_hours(now=None):
    now = now or brisbane_now()
    return now.weekday() < 5 and 5 <= now.hour and (now.hour < 17 or (now.hour == 17 and now.minute < 5))


def oak_session_allowed(manual_test=False):
    return bool(manual_test) or oak_in_operating_hours()


def oak_stream_stopped():
    with _OAK_IDLE_LOCK:
        _OAK_IDLE.update(
            last_frame=None,
            since=None,
            last_count_id=None,
            sent=False,
            retry_after=0.0,
        )


def oak_frame_received():
    now = time.monotonic()

    if not oak_in_operating_hours():
        oak_stream_stopped()
        return

    with _OAK_IDLE_LOCK:
        if (
            _OAK_IDLE["last_frame"] is None
            or now - _OAK_IDLE["last_frame"] > 30
        ):
            with sqlite3.connect(DB, timeout=15) as con:
                newest_id = con.execute(
                    "SELECT COALESCE(MAX(id),0) FROM counts "
                    "WHERE source=?",
                    (OAK_NAME,),
                ).fetchone()[0]

            _OAK_IDLE["last_count_id"] = newest_id
            _OAK_IDLE["since"] = now  # Begin monitoring with first live frame, before first tyre.
            _OAK_IDLE["sent"] = False
            _OAK_IDLE["retry_after"] = 0.0

        _OAK_IDLE["last_frame"] = now


def oak_no_count_alert_tick():
    if not oak_in_operating_hours():
        return

    now = time.monotonic()

    with _OAK_IDLE_LOCK:
        last_frame = _OAK_IDLE["last_frame"]
        since = _OAK_IDLE["since"]
        if (
            last_frame is None
            or since is None
            or now - last_frame > 30
        ):
            return

        with sqlite3.connect(DB, timeout=15) as con:
            newest_id = con.execute(
                "SELECT COALESCE(MAX(id),0) FROM counts "
                "WHERE source=?",
                (OAK_NAME,),
            ).fetchone()[0]

        if newest_id != _OAK_IDLE["last_count_id"]:
            # Close the previous No Count event when counting resumes.
            try:
                no_count_replies.close_incident(DB, brisbane_now().strftime("%Y-%m-%d %H:%M:%S"))
            except Exception as exc:
                log(f"No Count incident close failed: {exc}")
            _OAK_IDLE["last_count_id"] = newest_id
            _OAK_IDLE["since"] = now  # Reset after a genuine tyre count.
            _OAK_IDLE["sent"] = False
            _OAK_IDLE["retry_after"] = 0.0
            return

        if (
            _OAK_IDLE["sent"]
            or now - since < _OAK_IDLE_SECONDS
            or now < _OAK_IDLE["retry_after"]
        ):
            return

        _OAK_IDLE["retry_after"] = now + 300

    threshold_at = brisbane_now()
    incident_start = threshold_at - timedelta(seconds=now-since)
    incident_id = f"NC-{incident_start:%Y%m%d-%H%M%S}"
    body = (
        "TYRECYCLE | TYRETRACK - SUPERVISOR NO COUNT REPORT\n\n"
        f"Incident ID: {incident_id}\n"
        f"No counts since: {incident_start:%Y-%m-%d %H:%M:%S} Brisbane\n"
        f"Alert raised: {threshold_at:%Y-%m-%d %H:%M:%S} Brisbane\n"
        "No OAK tyre counts for at least 10 minutes while live frames were received.\n"
        "This does not prove that a tyre passed undetected.\n\n"
        "SUPERVISOR: Please REPLY to this email. Complete these three lines "
        "at the TOP of your reply (keep the incident ID in the subject):\n\n"
        "Reason: [Waiting for tyres / Scheduled break / Conveyor stopped / Maintenance / "
        "Conveyor blockage / Camera issue / Other]\n"
        "Supervisor: [Your name]\n"
        "Comments: [Optional details]\n\n"
        "Please do not remove the incident ID from the subject.\n"
    )
    sent = send_message(f"TYRETRACK NO COUNT {incident_id} - Supervisor response required", body,
                        recipient_override=supervisor_recipient())
    if sent:
        try:
            no_count_replies.create_incident(DB, incident_id,
                incident_start.strftime("%Y-%m-%d %H:%M:%S"),
                threshold_at.strftime("%Y-%m-%d %H:%M:%S"))
        except Exception as exc:
            log(f"No Count incident persistence failed: {exc}")

    if sent:
        with _OAK_IDLE_LOCK:
            if newest_id == _OAK_IDLE["last_count_id"]:
                _OAK_IDLE["sent"] = True


def send_daily_production_email(now):
    return send_management_briefing(now, weekly=False)


def send_management_briefing(now, weekly=False):
    settings=email_settings()
    if settings is None:
        log(f"Management report waiting for email configuration: {EMAIL_INI}")
        return False
    from management_reports import build_briefing,send_briefing
    report,paths=build_briefing(DB,OAK_NAME,REPORTS/"management",now,weekly,
        DATA/"foreign_incidents",OAK_RECORDINGS,resource_path("tyrecycle_logo.png"))
    return send_briefing(settings,report,paths,DASHBOARD_SNAPSHOT,logger=log)


def process_scheduled_emails(now):
    """Send 05:00-17:00 hourly reports plus final 17:00-17:05 report.

    `now` is expected in Brisbane local time. Never send outside production
    reporting boundaries; failed sends remain queued for retry.
    """
    if not _EMAIL_LOCK.acquire(blocking=False):
        return
    try:
        global _LAST_REPLY_CHECK
        # Inbox failures must never stop outgoing production reports.
        if time.monotonic() - _LAST_REPLY_CHECK >= 120:
            _LAST_REPLY_CHECK = time.monotonic()
            settings = email_settings()
            if settings is not None:
                sender, password, _ = settings
                try:
                    no_count_replies.check_gmail(DB, sender, password, supervisor_recipient(), log)
                except Exception as exc:
                    log(f"Supervisor Gmail reply check failed (outgoing reports continue): {exc}")
        if now.tzinfo is not None:
            now = now.astimezone(timezone(timedelta(hours=10))).replace(tzinfo=None)
        oak_no_count_alert_tick()
        today_open = now.replace(hour=5, minute=0, second=0, microsecond=0)
        today_close = today_open.replace(hour=17, minute=5)
        if now.weekday()>=5 or now < today_open:
            return
        stored = get_state("hourly_next_start", "")
        try:
            cursor = datetime.fromisoformat(stored) if stored else today_open
        except ValueError:
            cursor = today_open
        if cursor < today_open or cursor > today_close:
            cursor = today_open
        for _ in range(13):
            if cursor >= today_close:
                break
            end = min(cursor + timedelta(hours=1), today_close)
            if now < end:
                break
            if not send_hourly_email(cursor, end):
                return
            cursor = end
            set_state("hourly_next_start", cursor.isoformat())
        if now >= today_close and cursor >= today_close:
            daily_key = f"daily_sent_{today_open:%Y%m%d}"
            if get_state(daily_key, "") != "1":
                if send_daily_production_email(today_close.replace(tzinfo=timezone(timedelta(hours=10)))):
                    set_state(daily_key, "1")
            if today_open.weekday()==4:
                weekly_key=f"weekly_sent_{today_open:%Y%m%d}"
                if get_state(weekly_key, "")!="1":
                    if send_management_briefing(today_close.replace(tzinfo=timezone(timedelta(hours=10))),weekly=True):
                        set_state(weekly_key,"1")
    except Exception:
        log("Hourly scheduler error:\n" + traceback.format_exc())
    finally:
        _EMAIL_LOCK.release()


def set_oak_recording(enabled):
    global RECORD_OAK_VIDEO
    RECORD_OAK_VIDEO = bool(enabled)
    log(
        "OAK recording "
        + ("enabled" if enabled else "disabled")
    )

def set_auto_training_recording(enabled):
    global AUTO_TRAINING_RECORDING
    AUTO_TRAINING_RECORDING=bool(enabled)
    set_state('auto_training_recording','1' if enabled else '0')


def acceptable_box(box, width, height):
    x1, y1, x2, y2 = box
    box_width = max(1.0, float(x2 - x1))
    box_height = max(1.0, float(y2 - y1))
    aspect = max(
        box_width / box_height,
        box_height / box_width,
    )

    return not (
        box_width / width > MAX_BOX_WIDTH_RATIO
        or box_height / height > MAX_BOX_HEIGHT_RATIO
        or (box_width * box_height) / (width * height)
        > MAX_BOX_AREA_RATIO
        or aspect > MAX_BOX_ASPECT_RATIO
    )


def draw_detections(frame, detections):
    """Draw tracked tyre boxes using the final three-class result, not detector class."""
    height, width = frame.shape[:2]
    names = {
        "passenger": "PASSENGER",
        "standard_suv": "STANDARD SUV",
        "heavy_4x4": "HEAVY 4X4",
        "truck": "TRUCK",
        "4x4": "SUV / 4X4",
        "unknown": "UNCLASSIFIED",
    }
    colours = {
        "passenger": (60, 220, 80),
        "standard_suv": (255, 140, 35),
        "heavy_4x4": (225, 225, 225),
        "truck": (180, 100, 255),
        "4x4": (255, 140, 35),
        "unknown": (180, 180, 180),
    }
    drawn = 0

    for detection in detections:
        x1, y1, x2, y2, track_id, detector_confidence = detection[:6]
        tyre_type = detection[6] if len(detection) > 6 else "unknown"
        class_score = detection[7] if len(detection) > 7 else None
        classification_default = bool(detection[8]) if len(detection) > 8 else False
        label_name = names.get(tyre_type, str(tyre_type).replace("_", " ").upper())
        colour = colours.get(tyre_type, colours["unknown"])
        x1 = max(0, min(width - 1, x1))
        x2 = max(0, min(width - 1, x2))
        y1 = max(0, min(height - 1, y1))
        y2 = max(0, min(height - 1, y2))

        if x2 <= x1 or y2 <= y1:
            continue

        centre_x, centre_y = count_point((x1,y1,x2,y2),width,height)
        inset_x = round((x2 - x1) * VISUAL_BOX_INSET)
        inset_y = round((y2 - y1) * VISUAL_BOX_INSET)
        bx1, by1 = x1 + inset_x, y1 + inset_y
        bx2, by2 = x2 - inset_x, y2 - inset_y
        cv2.rectangle(frame, (bx1, by1), (bx2, by2), colour, 1)
        cv2.circle(frame, (centre_x, centre_y), 5, (0, 0, 255), -1)

        label = f"{label_name} ID {track_id}"
        if class_score is not None:
            label += f" CLS {float(class_score):.0%}"
        if classification_default:
            label += " DEFAULT"
        label += f" DET {float(detector_confidence):.0%}"
        cv2.putText(
            frame, label, (bx1, max(24, by1 - 7)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.43, colour, 2, cv2.LINE_AA,
        )
        drawn += 1
    return drawn

def draw_line_and_total(
    frame, line_ratio, line_angle, line_length, total, mode="horizontal", direction="Bottom to Top", top=.22, bottom=.78, left_ratio=0., right_ratio=1.
):
    height, width = frame.shape[:2]
    left,y_left,right,y_right=line_segments(width,height,line_ratio,direction,mode,top,bottom,left_ratio,right_ratio)[1]
    line_y=(y_left+y_right)/2
    y_left,y_right=round(y_left),round(y_right)

    # Yellow in OpenCV's BGR colour order.
    yellow = (0, 255, 255)

    cv2.line(
        frame,
        (round(left), y_left),
        (round(right), y_right),
        yellow,
        4,
    )
    cv2.putText(
        frame,
        "DIAGONAL CHECK" if mode != "horizontal" else "MIDDLE LINE",
        (18, max(32, round(line_y) - 12)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.75,
        yellow,
        2,
    )
    # Small, content-sized video overlay; counting logic is unchanged.
    total_text = f"TOTAL {total}"
    font = cv2.FONT_HERSHEY_SIMPLEX
    total_width = cv2.getTextSize(total_text, font, 0.55, 1)[0][0]
    box_right = min(width - 8, 18 + total_width)
    box_bottom = 35

    cv2.rectangle(
        frame, (8, 8), (box_right, box_bottom), (0, 0, 0), -1
    )
    cv2.putText(
        frame, total_text, (13, 27), font, 0.55,
        (255, 255, 255), 1, cv2.LINE_AA
    )



class OakSource:
    """
    Capture the newest OAK frame independently of inference.

    If recording is enabled, save on-device H264 as unannotated
    640x360 MP4 segments, rotated at a keyframe after 15 minutes.
    """

    def __init__(self, ip="", foreign_enabled=False):
        if not DEPTHAI_OK:
            raise RuntimeError(
                "DepthAI is not installed. Run INSTALL_DEPTHAI.bat."
            )

        self.device = None
        self.queue = None
        self.reader = None
        self.preview_reader = None
        self.recorder = None
        self.record_drops = 0
        self.training_active = False
        self.training_capture = None
        self.training_recording_status = 'waiting for production'
        self.last_read_frame_at = None

        self.stop_event = threading.Event()
        self.condition = threading.Condition()
        self.latest_frame = None
        self.latest_frame_at = None
        self.sequence = 0
        self.last_read_sequence = 0
        self.reader_error = None

        self.capture_fps = 20.0
        self.previous_camera_sequence = None
        self.live_frame = None
        self.live_frame_at = None
        self.live_sequence = -1
        self.live_error = None
        self.preview_received = 0
        self.preview_max_age_ms = 0.0
        self.preview_max_loop_gap_ms = 0.0
        self.preview_last_received = time.monotonic()
        self.capture_diagnostic_since = time.monotonic()
        self.sequence_gaps = 0
        self.largest_sequence_gap = 0
        self.nn_received = 0
        self.pair_received = 0
        self.max_nn_age_ms = 0.0
        self.max_capture_loop_gap_ms = 0.0
        self.worker_last_read_at = time.monotonic()
        self.worker_max_read_gap_ms = 0.0

        from oak_rvc2 import build_pipeline
        pipeline = build_pipeline(dai, resource_path("rvc2_models"), recording=True, foreign_enabled=foreign_enabled, size_classifier=True)
        self.capture_fps = 15.0
        self.latest_neural_output = None
        self.last_read_neural_output = None
        self.pending_frames = {}
        self.pending_outputs = {}
        self.foreign_enabled = foreign_enabled
        self.pending_foreign_frames = {}
        self.pending_foreign_outputs = {}
        self.latest_foreign = None
        self.last_foreign_sequence = -1
        self.foreign_started_at = time.monotonic()
        self.foreign_received_at = self.foreign_started_at
        self.foreign_error = None
        self.foreign_pair_count = 0

        try:
            if ip.strip():
                self.device = dai.Device(
                    pipeline, dai.DeviceInfo(ip.strip())
                )
            else:
                self.device = dai.Device(pipeline)

            self.queue = self.device.getOutputQueue(
                "rgb",
                maxSize=4,
                blocking=False,
            )

            self.nn_queue = self.device.getOutputQueue("nn", maxSize=8, blocking=False)
            self.foreign_frame_queue = self.device.getOutputQueue("foreign_rgb", maxSize=4, blocking=False) if foreign_enabled else None
            self.foreign_nn_queue = self.device.getOutputQueue("foreign_nn", maxSize=8, blocking=False) if foreign_enabled else None
            self.live_queue = self.device.getOutputQueue("live", maxSize=1, blocking=False)
            from oak_size_classifier import Client
            self.size_model = Client(dai,self.device.getInputQueue('size_classifier_in',maxSize=1,blocking=False),
                self.device.getOutputQueue('size_classifier_out',maxSize=1,blocking=False))
            self.encoded_queue = self.device.getOutputQueue("recording", maxSize=120, blocking=False)
            self.preview_reader = threading.Thread(target=self._preview_loop,
                name="OAK independent live preview", daemon=True)
            self.preview_reader.start()
            self.reader = threading.Thread(
                target=self._capture_loop,
                name="OAK RGB capture and recorder",
                daemon=True,
            )
            self.recorder = threading.Thread(target=self._record_loop,
                                             name="OAK H264 stream-copy recorder", daemon=True)
            self.recorder.start()
            self.reader.start()

        except Exception:
            self.release()
            raise

    def _packet_age_ms(self, packet):
        try:
            return max(0.0, (dai.Clock.now()-packet.getTimestamp()).total_seconds()*1000)
        except Exception:
            return -1.0

    def _preview_loop(self):
        previous_loop = time.monotonic()
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                gap_ms = (now-previous_loop)*1000
                previous_loop = now
                packet = self.live_queue.tryGet()
                with self.condition:
                    self.preview_max_loop_gap_ms = max(self.preview_max_loop_gap_ms, gap_ms)
                if packet is None:
                    time.sleep(.003)
                    continue
                frame = packet.getCvFrame()
                received = time.monotonic()
                age = self._packet_age_ms(packet)
                with self.condition:
                    self.live_frame = frame
                    self.live_sequence = int(packet.getSequenceNum())
                    self.live_frame_at = received
                    self.preview_last_received = received
                    self.preview_received += 1
                    self.preview_max_age_ms = max(self.preview_max_age_ms, age)
        except Exception as exc:
            self.live_error = str(exc)
            log("OAK live preview FAULT; counting stream remains independent: "+str(exc))

    def _stream_diagnostics(self, now, last_pair):
        elapsed = now-self.capture_diagnostic_since
        if elapsed < 10:
            return
        with self.condition:
            live_silence = now-self.preview_last_received
            message = ("OAK stream summary: "
                f"camera_rx_fps={self.preview_received/elapsed:.1f}, "
                f"nn_rx_fps={self.nn_received/elapsed:.1f}, matched_fps={self.pair_received/elapsed:.1f}, "
                f"sequence_gaps={self.sequence_gaps}, largest_sequence_gap={self.largest_sequence_gap}; "
                "gaps include inference skips and host latest-frame selection, not proven network loss; "
                f"live_silence_ms={live_silence*1000:.0f}, ai_silence_ms={(now-last_pair)*1000:.0f}, "
                f"max_camera_age_ms={self.preview_max_age_ms:.0f}, max_nn_age_ms={self.max_nn_age_ms:.0f}, "
                f"max_capture_loop_pause_ms={self.max_capture_loop_gap_ms:.0f}, "
                f"max_preview_loop_pause_ms={self.preview_max_loop_gap_ms:.0f}, "
                f"max_worker_read_gap_ms={self.worker_max_read_gap_ms:.0f}, "
                f"recording=on-device-H264, recording_packet_gaps={self.record_drops}")
            self.preview_received = 0
            self.preview_max_age_ms = 0.0
            self.preview_max_loop_gap_ms = 0.0
            self.worker_max_read_gap_ms = 0.0
        log(message)
        self.nn_received = self.pair_received = self.sequence_gaps = self.largest_sequence_gap = 0
        self.max_nn_age_ms = self.max_capture_loop_gap_ms = 0.0
        self.capture_diagnostic_since = now

    def _capture_loop(self):
        last_packet_at = time.monotonic()
        previous_loop = last_packet_at
        stall_reported = False

        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                self.max_capture_loop_gap_ms = max(self.max_capture_loop_gap_ms, (now-previous_loop)*1000)
                previous_loop = now
                self._stream_diagnostics(now, last_packet_at)
                if now-last_packet_at > 1.0 and not stall_reported:
                    with self.condition:
                        preview_silence = now-self.preview_last_received
                    log(f"OAK AI STALL: no matched result for {now-last_packet_at:.2f}s; "
                        f"preview_silence={preview_silence:.2f}s; pending_frames={len(self.pending_frames)}, "
                        f"pending_outputs={len(self.pending_outputs)}; inspect stream summary for timing")
                    stall_reported = True
                # Foreign frames pair independently: never apply a stale hazard to a new tyre frame.
                if self.foreign_enabled:
                    try:
                        from oak_rvc2 import read_layers, unletterbox
                        for q, pending in [(self.foreign_frame_queue,self.pending_foreign_frames),
                                           (self.foreign_nn_queue,self.pending_foreign_outputs)]:
                            for _ in range(32):
                                incoming=q.tryGet()
                                if incoming is None:break
                                pending[int(incoming.getSequenceNum())]=incoming
                                while len(pending)>16:pending.pop(min(pending))
                        common=self.pending_foreign_frames.keys() & self.pending_foreign_outputs.keys()
                        if common:
                            seq=max(common)
                            fr=unletterbox(self.pending_foreign_frames[seq].getCvFrame(), 'foreign')
                            raw=read_layers(self.pending_foreign_outputs[seq], 'foreign')
                            with self.condition:
                                self.foreign_received_at=time.monotonic()
                                self.latest_foreign=(seq,fr,raw,self.foreign_received_at)
                                self.foreign_pair_count+=1
                            for pending in (self.pending_foreign_frames,self.pending_foreign_outputs):
                                for old in list(pending):
                                    if old<=seq:del pending[old]
                    except Exception as exc:
                        self.foreign_error=exc
                        self.foreign_enabled=False
                        self.pending_foreign_frames.clear();self.pending_foreign_outputs.clear()
                        log("OAK foreign detector stream failed; tyre counting continues:\n"+traceback.format_exc())
                # Match NN output and passthrough by camera sequence before publishing.
                for queue_source, pending in [(self.queue, self.pending_frames),
                                              (self.nn_queue, self.pending_outputs)]:
                    for _drain in range(32):
                        incoming = queue_source.tryGet()
                        if incoming is None: break
                        if queue_source is self.nn_queue:
                            self.nn_received += 1
                            self.max_nn_age_ms = max(self.max_nn_age_ms, self._packet_age_ms(incoming))
                        pending[int(incoming.getSequenceNum())] = incoming
                        while len(pending) > 16: pending.pop(min(pending))
                matched = sorted(self.pending_frames.keys() & self.pending_outputs.keys())
                packet = None
                if matched:
                    matched_sequence = matched[-1]
                    packet = self.pending_frames[matched_sequence]
                    neural_packet = self.pending_outputs[matched_sequence]
                    from oak_rvc2 import read_layers
                    neural_values = read_layers(neural_packet,"tyre")
                    for pending in (self.pending_frames, self.pending_outputs):
                        for old in list(pending):
                            if old <= matched_sequence: del pending[old]

                if packet is None:
                    if time.monotonic() - last_packet_at > 6:
                        raise RuntimeError(
                            "No matched OAK AI frames for 6 seconds (see stream timing diagnostics)"
                        )
                    time.sleep(0.005)
                    continue

                if stall_reported:
                    log(f"OAK AI RECOVERED: matched result gap {time.monotonic()-last_packet_at:.2f}s")
                    stall_reported = False
                last_packet_at = time.monotonic()
                self.pair_received += 1
                received_at = datetime.now()
                # Remove inference letterbox and return the original 16:9 scene.
                # Compiled exports accept planar BGR; getCvFrame returns BGR for Qt/OpenCV.
                rgb = packet.getCvFrame()
                from oak_rvc2 import unletterbox
                frame = unletterbox(rgb)

                oak_frame_received()

                try:
                    camera_sequence = int(packet.getSequenceNum())
                    previous = self.previous_camera_sequence

                    if (
                        previous is not None
                        and camera_sequence > previous + 1
                    ):
                        gap = camera_sequence-previous-1
                        self.sequence_gaps += gap
                        self.largest_sequence_gap = max(self.largest_sequence_gap, gap)

                    self.previous_camera_sequence = camera_sequence
                except Exception:
                    pass

                with self.condition:
                    self.latest_neural_output = neural_values
                    self.latest_frame = frame
                    self.latest_frame_at = time.monotonic()
                    self.sequence += 1
                    self.condition.notify_all()


        except Exception as exc:
            self.reader_error = exc
            log(
                "OAK capture/recording failed:\n"
                + traceback.format_exc()
            )
            with self.condition:
                self.condition.notify_all()

        finally:
            oak_stream_stopped()
            self.stop_event.set()

    def _record_loop(self):
        # OAK encoded packets are retained only for optional clean training footage.
        # The user-facing Record OAK option writes annotated analysed frames in Main.
        from training_recording import TrainingRecorder
        training=TrainingRecorder(DATA/'oak_training',log,fps=self.capture_fps)
        self.training_capture=training
        drained = 0
        try:
            while not self.stop_event.is_set() or drained < 120:
                if self.stop_event.is_set(): drained += 1
                packet = self.encoded_queue.tryGet()
                if packet is None:
                    if self.stop_event.is_set(): break
                    self.stop_event.wait(.005)
                    continue
                data=packet.getData();sequence=int(packet.getSequenceNum());stamp=brisbane_now()
                training.feed(data,stamp,sequence,self.training_active,AUTO_TRAINING_RECORDING)
                self.training_recording_status=training.state
                self.recording_path = training.path
                self.record_drops = 0
        except Exception:
            self.training_recording_status='paused: recording thread error'
            log("OAK recording worker failed; live counting continues:\n" + traceback.format_exc())
        finally:
            training.close()
            self.training_capture=None

    def read(self):
        """For inference: return the newest frame and its sequence."""
        with self.condition:
            self.condition.wait_for(
                lambda: (
                    self.sequence != self.last_read_sequence
                    or self.reader_error is not None
                    or self.stop_event.is_set()
                ),
                timeout=1.0,
            )

            if self.reader_error is not None:
                raise RuntimeError(
                    "OAK capture/recording stopped: "
                    f"{self.reader_error}"
                ) from self.reader_error

            if self.sequence == self.last_read_sequence:
                return False, None, None

            self.last_read_sequence = self.sequence
            now = time.monotonic()
            self.worker_max_read_gap_ms = max(self.worker_max_read_gap_ms, (now-self.worker_last_read_at)*1000)
            self.worker_last_read_at = now
            self.last_read_neural_output = self.latest_neural_output
            self.last_read_frame_at = self.latest_frame_at
            return (
                True,
                self.latest_frame.copy(),
                self.sequence,
            )

    def read_foreign(self):
        with self.condition:
            if self.foreign_error is not None:
                raise RuntimeError(f"Foreign OAK detector stream failed: {self.foreign_error}") from self.foreign_error
            if time.monotonic()-self.foreign_received_at > 6:
                raise RuntimeError("No matched foreign OAK result for 6 seconds")
            item=self.latest_foreign
            if item is None or item[0]==self.last_foreign_sequence:return None
            self.last_foreign_sequence=item[0]
            return item

    def preview_snapshot(self):
        """Independent camera image; never changes the matched counting observation."""
        with self.condition:
            if self.live_frame is None:
                return None, self.live_sequence, None
            return self.live_frame.copy(), self.live_sequence, self.live_frame_at

    def release(self):
        self.stop_event.set()
        with self.condition:
            self.condition.notify_all()

        if self.preview_reader is not None and self.preview_reader.is_alive():
            self.preview_reader.join(timeout=2)
        if self.reader is not None and self.reader.is_alive():
            self.reader.join(timeout=5)

        if self.recorder is not None and self.recorder.is_alive():
            self.recorder.join(timeout=5)
            if self.recorder.is_alive():
                log("WARNING: OAK MP4 writer still finishing queued frames")

        if self.device is not None:
            try:
                self.device.close()
            except Exception:
                pass

        if self.reader is not None and self.reader.is_alive():
            self.reader.join(timeout=2)

        if self.reader is not None and self.reader.is_alive():
            log(
                "WARNING: OAK capture thread did not stop cleanly"
            )









class SecondaryOakPreview(QThread):
    """Low-rate preview-only connection for the second OAK camera.

    It runs no neural network, recorder, tracker, or counter. Production totals
    remain owned by the primary camera until cross-camera calibration exists.
    """
    frame_ready = pyqtSignal(object)
    status = pyqtSignal(str)

    def __init__(self, mxid):
        super().__init__()
        self.mxid = str(mxid).strip()

    def run(self):
        device = None
        try:
            if not DEPTHAI_OK:
                raise RuntimeError("DepthAI is not installed")
            pipeline = dai.Pipeline()
            camera = pipeline.create(dai.node.ColorCamera)
            camera.setBoardSocket(dai.CameraBoardSocket.CAM_A)
            camera.setResolution(dai.ColorCameraProperties.SensorResolution.THE_1080_P)
            camera.setPreviewSize(480, 270)
            camera.setPreviewKeepAspectRatio(True)
            camera.setInterleaved(False)
            camera.setColorOrder(dai.ColorCameraProperties.ColorOrder.BGR)
            camera.setFps(5)
            camera.setIspScale(1, 3)
            output = pipeline.create(dai.node.XLinkOut)
            output.setStreamName("camera2_preview")
            output.input.setBlocking(False)
            output.input.setQueueSize(1)
            camera.preview.link(output.input)
            device = dai.Device(pipeline, dai.DeviceInfo(self.mxid))
            queue = device.getOutputQueue("camera2_preview", maxSize=1, blocking=False)
            self.status.emit("CAMERA 2 · CONNECTED · VERIFY VIEW ONLY")
            while not self.isInterruptionRequested():
                packet = queue.tryGet()
                if packet is not None:
                    self.frame_ready.emit(packet.getCvFrame())
                self.msleep(80)
        except Exception as exc:
            self.status.emit("CAMERA 2 · OFFLINE · " + str(exc)[:100])
        finally:
            if device is not None:
                try:
                    device.close()
                except Exception:
                    pass
            self.status.emit("CAMERA 2 · DISCONNECTED")


class CounterWorker(QThread):
    frame_ready = pyqtSignal(object)
    counted = pyqtSignal(int, float)
    review_status = pyqtSignal(str)
    foreign_event = pyqtSignal(object)
    foreign_presence = pyqtSignal(object)
    foreign_status = pyqtSignal(str)
    status = pyqtSignal(str)
    finished_clean = pyqtSignal()

    def save_auto_overlap(self,payload,image):
        from overlap_auto import write_correction
        payload['automatic_correction']=True
        # Both the frame-time and commit-time gates must permit production counting.
        if not (self.running and self.overlap_auto_enabled and self.source_kind=='oak'
                and not self.manual_test and self.counting_enabled and not self.operator_paused
                and oak_in_operating_hours()):return
        try:
            if image is None:raise ValueError('No clean snapshot available')
            evidence=DATA/'overlap_corrections';evidence.mkdir(parents=True,exist_ok=True)
            snapshot=evidence/(payload['event_id']+'.jpg')
            if not cv2.imwrite(str(snapshot),image):raise OSError('Overlap snapshot could not be saved')
            payload['snapshot']=str(snapshot)
            added=write_correction(DB,payload)
        except Exception as exc:
            self.review_status.emit('OVERLAP +1 NOT SAVED: '+str(exc));return
        payload['added_tyres']=int(added)
        payload['association_status']='automatic_plus_one' if added else 'no_automatic_addition'
        self.audit.submit('overlap',payload,image,key=payload['event_id'])
        if added:
            self.session_count+=1;self.session_type_counts['unknown']+=1
            self.counted.emit(-1,float(payload['confidence']))
            self.review_status.emit('OVERLAP V8: +1 unclassified tyre added; snapshot and timestamp saved')

    def __init__(
        self,
        source_kind,
        source,
        direction,
        confidence,
        iou,
        line_ratio=0.59,
        line_angle=0,
        line_length=1.0,
    ):
        super().__init__()

        self.manual_test = False
        self.manual_test_end = None
        self.session_started_monotonic = time.monotonic()
        self.source_kind = source_kind
        self.source = source
        self.direction = direction
        self.confidence = confidence
        self.iou = iou

        self.line_ratio = max(
            0.10, min(0.90, float(line_ratio))
        )
        self.line_angle = max(
            -30, min(30, int(line_angle))
        )
        self.line_length = max(
            0.10, min(1.0, float(line_length))
        )

        self.running = True
        self.session_count = 0
        self.counted_ids = set()
        self.three_line = ThreeLineCounter(direction)
        self.counting_enabled = False
        self.operator_paused = False
        self.show_fixed_lines = False
        self.pending_line_ratio = None
        self.pending_line_mode = None
        self.pending_bounds = None
        self.pending_span = None
        self.pause_day = None
        self.logic_test_counter = None
        self.show_tyre_labels = False
        self.audit = ReviewStore(DATA / 'classification_review', lambda text:self.review_status.emit(text))
        self.pending_comparisons = {}
        self.candidate_observe_enabled=False
        self.live_comparison_enabled=False  # Production trials retired; overlap remains active.
        self.candidate_trial=None
        self.audit_session = uuid.uuid4().hex
        from overlap_review import OverlapReview
        self.overlap_auto_enabled = get_state('overlap_auto_enabled','1')=='1'
        self.overlap_background = None
        from overlap_auto import Events
        self.overlap_events = Events(self.save_auto_overlap,self.audit_session)
        self.overlap_review=OverlapReview(self.audit,self.audit_session,
            'test' if self.manual_test or self.source_kind!='oak' else 'production',self.source_kind)
        self.show_belt_edges = False
        self.belt_assist = BeltWidthAssist()
        self.observe_size_decisions={}
        self.oak_size_model=None
        self.size_classifier=ThreeClassSizer()
        self.pending_size_counts={}
        self.pending_size_trial=None
        self.size_trial_enabled=source_kind=="oak" and get_state("three_class_size_trial","1")=="1"
        self.pending_belt_settings = None
        self.class_votes = defaultdict(
            lambda: defaultdict(float)
        )
        self.session_type_counts = {
            "passenger": 0,
            "4x4": 0, "standard_suv": 0, "heavy_4x4": 0, "truck": 0,
            "unknown": 0
        }
        self.previous_side = {}
        self.previous_x = {}
        self.previous_observation_frame = {}
        self.confirmed_ids = set()
        self.last_seen_frame = {}
        self.processing_frame = 0
        self.video_fps = 20.0
        self.tracker_recoveries = 0
        self.oak_source = None
        self.foreign_enabled = False
        self.foreign_active = False
        self.last_foreign_presence = ()
        self.foreign_reset_pending = False
        self.foreign_confidence = .55
        self.foreign_every = 5
        self.foreign_region = (.03,.98,.18,.82)
        self.foreign_presence_tracker = ForeignPresence(hits=3, clear_after=3.0)
        self.foreign_clear_evidence = ClearEvidence()
        self.foreign_last_seq = None
        self.foreign_model = None
        self.foreign_model_sha256 = None
        self.foreign_boxes = []
        self.foreign_failed = False
        self.overlay_mode = "None"

        # V4.8.1 recorded-video review export.
        self.review_writer = None
        self.review_path = None


        self.overlay_lock = threading.Lock()
        self.oak_overlay = None

    def stop(self):
        self.running = False

    def latest_oak_overlay(self):
        with self.overlay_lock:
            return self.oak_overlay

    def save_pending_comparison(self,track_id,image=None,candidate_context=None):
        item=self.pending_comparisons.pop(track_id,None)
        if item is None:return
        payload,original_image=item
        if candidate_context is not None:payload['candidate_context']=candidate_context
        current=comparison(self.belt_assist,track_id,self.processing_frame,
            payload['original_class'],payload['visual_vote'],payload['final_class'],
            payload['mode'],asdict(self.belt_assist.settings))
        payload.update(current);payload['measurement_frame']=self.processing_frame
        self.audit.submit('tyre',payload,image if image is not None else original_image,
            key='tyre:'+self.audit_session+':'+str(track_id))
        self.record_candidate_trial(payload,image if image is not None else original_image)

    def finish_size_counts(self,force=False):
        # Three-line counting accepts at the first line; measure through the next
        # few frames before committing its single class. Preserve crossing time.
        for ident,item in list(self.pending_size_counts.items()):
            decision=self.size_classifier.decision(ident,self.processing_frame)
            if self.oak_size_model is not None:
                old_decision=self.observe_size_decisions.get(ident,decision)
                decision=self.oak_size_model.decision(ident)
                decision['observe_only_size_class']=old_decision['final_class']
                decision['observe_only_diameter_mm']=old_decision['diameter_mm']
                decision['calibration']=old_decision['calibration']
                ready=decision['classifier_ready']
            else:
                ready=decision['diameter_mm'] is not None
            frame_limit=90 if self.oak_size_model is not None else 30
            seconds_limit=8 if self.oak_size_model is not None else 5
            if not (ready or force or self.processing_frame-item['frame']>=frame_limit or time.monotonic()-item['mono']>=seconds_limit):continue
            if not ready:
                decision['fallback_reason']=(decision.get('fallback_reason','')+'; ' if decision.get('fallback_reason') else '')+'No reliable classification before '+('shutdown/recovery' if force else str(frame_limit)+'-frame / '+str(seconds_limit)+'-second deadline')
            kind=decision['final_class']
            log_count(item['source'],ident,item['confidence'],kind,0.0,counted_at=item['stamp'])
            # A successful production commit must never be retried if review I/O fails.
            del self.pending_size_counts[ident]
            if self.oak_size_model is not None:self.oak_size_model.freeze(ident,decision)
            self.session_type_counts[kind]+=1
            self.session_count+=1
            self.overlap_review.counted(ident,item['stamp'].isoformat(),kind)
            decision.update(original_class=item['original'],visual_vote=item['vote'],
                timestamp=item['stamp'].isoformat(),scope='test' if self.manual_test else 'production',
                source=item['source'],session_id=self.audit_session,track_id=int(ident),
                frame_sequence=item['sequence'],measurement_frame=self.processing_frame,
                count_frame=item['frame'],mode='oak-classifier-production-trial' if self.oak_size_model is not None else 'size-production-trial',
                disagreement=item['original']!=kind,size_disagreement=item['original']!=kind,
                recording_reference=item['recording'],
                note='One accepted crossing; class finalised within bounded deadline. Old OAK and size rule observe-only; no snapshot.')
            try:self.audit.submit('tyre',decision,None,key='tyre:'+self.audit_session+':'+str(ident))
            except Exception as exc:self.review_status.emit('AI Review not saved: '+str(exc))
            self.counted.emit(ident,float(item['confidence']))

    def candidate_crop_context(self,box,boxes,width,height,index,sequence):
        try:
            from candidate_trial import crop_context
            return crop_context(box,boxes,width,height,index,sequence)
        except Exception:
            return {'reason':'context_unavailable'}

    def record_candidate_trial(self,payload,image):
        # Optional trial failures must never interrupt the original count worker.
        if not (self.live_comparison_enabled and self.candidate_observe_enabled and payload.get('candidate_observe_requested')
                and self.source_kind=='oak' and not self.manual_test and payload.get('scope')=='production'):return
        try:
            if self.candidate_trial is None:
                from candidate_trial import Trial
                self.candidate_trial=Trial(DATA/'candidate_trial',resource_path('candidate_classifier/best.onnx'),self.review_status.emit)
            self.candidate_trial.submit(payload,image)
        except Exception as exc:
            self.review_status.emit('CANDIDATE OBSERVE-ONLY: comparison unavailable: '+str(exc))

    def foreign_check(self, frame):
        evidence_frame = frame
        inference_sequence = None
        inference_received = None
        self.foreign_boxes = []
        if self.foreign_reset_pending:
            self.foreign_presence_tracker.clear()
            self.foreign_clear_evidence.reset()
            self.foreign_reset_pending = False
        if not self.foreign_enabled or self.foreign_failed:
            return
        if self.source_kind != "oak" and self.processing_frame % self.foreign_every:
            return
        try:
            now=time.monotonic()
            candidates=[]
            if self.source_kind == "oak":
                from oak_rvc2 import decode as decode_foreign
                item=self.oak_source.read_foreign()
                if item is None:
                    return
                seq, inference_frame, raw, received=item
                if now-received>2 or seq==self.foreign_last_seq:
                    return
                self.foreign_last_seq=seq
                evidence_frame=inference_frame
                inference_sequence=int(seq)
                inference_received=float(received)
                rows,_=decode_foreign(raw,self.foreign_confidence,.5)
                candidates=[(row[:4].tolist(),int(row[5]),float(row[4])) for row in rows]
            else:
                result=self.foreign_model.predict(frame,conf=self.foreign_confidence,
                                                   imgsz=416,device="cpu",verbose=False)[0]
                candidates=[] if result.boxes is None else list(zip(result.boxes.xyxy.cpu().tolist(),
                    result.boxes.cls.int().cpu().tolist(),result.boxes.conf.cpu().tolist()))
            height,width=evidence_frame.shape[:2]
            detections=[]
            for box,c,confidence in candidates:
                labels=OAK_CLASSES if self.source_kind=="oak" else CLASSES
                if not 0<=c<len(labels):
                    continue
                if not in_region(box,width,height,*self.foreign_region):continue
                detections.append(dict(class_id=c,class_name=labels[c],
                                       box=box,confidence=float(confidence)))
            self.foreign_boxes=detections
            new_events,active=self.foreign_presence_tracker.update(detections,now)
            active=self.foreign_clear_evidence.update(detections,active,now)
            active_payload=[dict(track_id=t["track_id"],class_id=t["class_id"],
                                 class_name=t.get("class_name","foreign_object"),box=t["box"],
                                 confidence=t["confidence"]) for t in active]
            signature=tuple(sorted((t["track_id"],t["class_name"]) for t in active_payload))
            self.foreign_active=bool(active_payload)
            if signature!=self.last_foreign_presence:
                self.last_foreign_presence=signature
                self.foreign_presence.emit(active_payload)
            for event in new_events:
                event_frame=evidence_frame.copy()
                self.foreign_event.emit(dict(event,frame=event_frame,
                    frame_sequence=inference_sequence,
                    recording_reference=getattr(self.oak_source,"recording_path",None),
                    evidence_frame_kind="foreign_inference" if self.source_kind=="oak" else "pc_inference",
                    inference_age_seconds=None if inference_received is None else max(0.,now-inference_received),
                    model_sha256=getattr(self,"foreign_model_sha256",None),
                    source_kind="oak_test" if self.manual_test else self.source_kind,
                    source=str(self.source),timestamp=brisbane_now().isoformat(),observed_monotonic=now))
        except Exception as exc:
            self.foreign_failed=True
            log("Foreign detector failed:\n"+traceback.format_exc())
            self.foreign_status.emit(f"FAULT: {exc} — tyre counting continues")

    def draw_foreign_region(self,frame):
        if not self.foreign_enabled:return
        h,w=frame.shape[:2];top,bottom,left,right=self.foreign_region
        points=np.array([[int((.5-(.5-left)*.45)*w),int(top*h)],
                         [int((.5+(right-.5)*.45)*w),int(top*h)],
                         [int(right*w),int(bottom*h)],[int(left*w),int(bottom*h)]],dtype=np.int32)
        cv2.polylines(frame,[points],True,(0,130,255),1)
        for d in self.foreign_boxes:
            x1,y1,x2,y2=map(int,d['box'])
            cv2.rectangle(frame,(x1,y1),(x2,y2),(0,0,255),2)
            cv2.putText(frame,d.get("class_name") or "foreign_object",(x1,max(15,y1-5)),cv2.FONT_HERSHEY_SIMPLEX,.45,(0,0,255),1)

    def run(self):
        source = None
        perf_since = time.monotonic()
        perf_frames = 0
        perf_track_seconds = 0.0

        try:
            model_path = resource_path(MODEL_NAME)
            if not model_path.exists():
                raise FileNotFoundError(
                    f"{MODEL_NAME} not found beside the app."
                )

            if self.source_kind == "oak":
                from oak_rvc2 import OakTracker
                model = OakTracker()
                log("Tyre detection: OAK RVC2 384 RGB; CPU decoding and ByteTrack; detection only; full 16:9 view")
            else:
                self.status.emit("Loading tyre detector...")
                model = YOLO(str(model_path))
                if model.task != "detect":
                    raise ValueError("This build requires the included detection-only tyre model")

            if self.foreign_enabled and self.source_kind != "oak":
                try:
                    self.foreign_model = YOLO(str(resource_path("foreign_model/foreign_object.pt")))
                    actual=tuple(self.foreign_model.names[i] for i in range(len(self.foreign_model.names)))
                    if actual!=CLASSES:raise ValueError(f"Foreign class mapping mismatch: {actual}")
                    self.foreign_status.emit("Synthetic starter · PC inference · 3 confirmations required")
                except Exception as exc:
                    self.foreign_failed=True
                    self.foreign_status.emit(f"FAULT loading foreign model: {exc}")
                    log("Foreign model load failed: "+str(exc))
            if self.source_kind == "oak":
                source = OakSource(str(self.source or ""), foreign_enabled=self.foreign_enabled)
                if self.foreign_enabled:self.foreign_status.emit("OAK foreign-object model · 3 matching detections required")
                self.oak_source = source
                self.oak_size_model=getattr(source,'size_model',None)
                if self.foreign_enabled:
                    digest=hashlib.sha256()
                    with open(resource_path("rvc2_models/foreign/foreign_object.blob"),"rb") as model_file:
                        for block in iter(lambda:model_file.read(1024*1024),b""):
                            digest.update(block)
                    self.foreign_model_sha256=digest.hexdigest()
                    log("OAK foreign model SHA256: "+self.foreign_model_sha256)
                source_name = OAK_TEST_NAME if self.manual_test else OAK_NAME
            else:
                source = cv2.VideoCapture(self.source)
                if not source.isOpened():
                    raise RuntimeError(
                        "Could not open video source."
                    )
                source_name = (
                    Path(self.source).name
                    if self.source_kind == "video"
                    else f"Camera {self.source}"
                )

            self.status.emit("LIVE · camera connected; counting follows production hours")

            if self.source_kind == "video":
                fps = source.get(cv2.CAP_PROP_FPS)

                if not fps or fps <= 0:
                    fps = 20.0
                self.video_fps = float(fps)

                review_folder = REPORTS / "video_reviews"
                review_folder.mkdir(
                    parents=True,
                    exist_ok=True
                )

                timestamp = datetime.now().strftime(
                    "%Y%m%d_%H%M%S"
                )

                self.review_path = (
                    review_folder
                    / f"TyreTrack_Review_{timestamp}.mp4"
                )

                frame_width = int(
                    source.get(cv2.CAP_PROP_FRAME_WIDTH)
                )

                frame_height = int(
                    source.get(cv2.CAP_PROP_FRAME_HEIGHT)
                )

                self.review_writer = cv2.VideoWriter(
                    str(self.review_path),
                    cv2.VideoWriter_fourcc(*"mp4v"),
                    fps,
                    (frame_width, frame_height)
                )

                if not self.review_writer.isOpened():
                    raise RuntimeError(
                        "Could not create review MP4. "
                        "Check codec support and disk space."
                    )

            self.overlap_review.scope='test' if self.manual_test or self.source_kind!='oak' else 'production'
            def training_evidence(payload,image=None):
                capture=getattr(source,'training_capture',None)
                if capture is not None and self.source_kind=='oak' and not self.manual_test:
                    capture.submit(payload,image)
            self.overlap_review.on_evidence=training_evidence
            while self.running:
                self.finish_size_counts()
                # Camera remains connected outside production hours. Only the count gate changes.
                if self.pause_day is not None and self.pause_day != brisbane_now().date():
                    self.operator_paused = False
                    self.pause_day = None
                if self.pending_size_trial is not None:
                    self.finish_size_counts(force=True)
                    self.size_trial_enabled=bool(self.pending_size_trial)
                    self.pending_size_trial=None
                    self.size_classifier.reset()
                    self.observe_size_decisions.clear()
                    if self.oak_size_model is not None:self.oak_size_model.reset()
                if self.pending_belt_settings is not None:
                    self.finish_size_counts(force=True)
                    self.observe_size_decisions.clear()
                    if self.oak_size_model is not None:self.oak_size_model.reset()
                    self.belt_assist = BeltWidthAssist(self.pending_belt_settings)
                    self.pending_belt_settings = None
                if self.pending_span is not None:
                    span=self.pending_span;self.pending_span=None
                    self.three_line.set_span(*span)
                    if self.logic_test_counter is not None:self.logic_test_counter.set_span(*span)
                if self.pending_bounds is not None:
                    bounds=self.pending_bounds;self.pending_bounds=None
                    self.three_line.set_bounds(*bounds)
                    if self.logic_test_counter is not None:self.logic_test_counter.set_bounds(*bounds)
                if self.pending_line_mode is not None:
                    self.three_line.set_mode(self.pending_line_mode)
                    if self.logic_test_counter is not None:self.logic_test_counter.set_mode(self.pending_line_mode)
                    self.pending_line_mode=None
                if self.pending_line_ratio is not None:
                    self.line_ratio = self.pending_line_ratio
                    self.pending_line_ratio = None
                    self.three_line.reset_positions()
                    if self.logic_test_counter is not None:self.logic_test_counter.reset_positions()
                enabled = oak_in_operating_hours() and not self.operator_paused
                if self.operator_paused:
                    # Never let motion observed before an operator pause complete a count after resume.
                    self.three_line.reset_positions()
                if self.source_kind=='oak':source.training_active=bool(enabled and not self.manual_test)
                if enabled != self.counting_enabled:
                    # Keep line-tracking state across the scheduled shift boundary so an
                    # in-flight tyre can still complete a valid crossing after hours.
                    self.counting_enabled = enabled
                    if enabled:
                        self.status.emit("COUNTING")
                    elif self.operator_paused:
                        self.status.emit("LIVE · counting paused by operator")
                    elif self.source_kind == "oak" and not self.manual_test:
                        self.status.emit("OVERTIME MONITOR · tyres crossing the count lines are counted")
                    else:
                        self.status.emit("LIVE · counting paused / outside production hours")
                elif (self.processing_frame == 0 and not enabled and self.source_kind == "oak"
                      and not self.manual_test and not self.operator_paused):
                    self.status.emit("OVERTIME MONITOR · tyres crossing the count lines are counted")
                if self.source_kind == "oak":
                    ok, frame, frame_sequence = source.read()
                else:
                    ok, frame = source.read()
                    frame_sequence = None

                if not ok:
                    if self.source_kind == "oak":
                        continue
                    break

                self.processing_frame += 1
                height, width = frame.shape[:2]
                audit_frame = frame.copy()
                if self.source_kind=='oak' and not self.manual_test and enabled and AUTO_TRAINING_RECORDING and time.monotonic()>=getattr(self,'_next_training_sample',0):
                    training_evidence(dict(kind='scheduled_baseline',timestamp=brisbane_now().isoformat(),
                        scope='production',frame_sequence=frame_sequence,
                        recording_reference=getattr(source,'recording_path',None),
                        note='Unlabelled sample; not assumed normal or empty'),audit_frame)
                    self._next_training_sample=time.monotonic()+600
                self.foreign_check(frame)
                left, right, line_y, slope = segment_bounds(
                    width,
                    height,
                    self.line_ratio,
                    self.line_angle,
                    self.line_length,
                )
                centre_x = (width - 1) / 2

                started = time.monotonic()
                try:
                    if self.source_kind == "oak":
                        result = model.track_oak(frame, source.last_read_neural_output,
                                                 self.confidence, self.iou, V48_AGNOSTIC_NMS)
                    else:
                        result = model.track(
                            frame,
                            persist=True,
                            tracker="bytetrack.yaml",
                            # ByteTrack can associate weak detections with established tracks.
                            # Only tracks observed at the user's threshold are allowed to count.
                            conf=min(self.confidence, 0.10),
                            iou=self.iou,
                            imgsz=INFERENCE_SIZE,
                            agnostic_nms=V48_AGNOSTIC_NMS,
                            verbose=False,
                        )[0]
                except np.linalg.LinAlgError as exc:
                    # A corrupt ByteTrack Kalman covariance can poison subsequent frames.
                    # Reset the tracker; never reset completed counts or session totals.
                    self.overlap_review.finish('tracker_recovery')
                    self.overlap_events.cancel()
                    if self.overlap_background is not None:
                        self.overlap_background.close();self.overlap_background=None
                    self.tracker_recoveries += 1
                    log(f"Tracker numerical failure at frame {self.processing_frame}: {exc}; "
                        f"recovering (attempt {self.tracker_recoveries})")
                    if self.tracker_recoveries > 20:
                        raise RuntimeError("Too many tracker numerical failures; stopping safely") from exc
                    predictor = getattr(model, "predictor", None)
                    trackers = getattr(predictor, "trackers", None)
                    if trackers:
                        for tracker in trackers:
                            tracker.reset()
                    # Track IDs can restart at 1. Namespace them by recovery generation.
                    # Discard old positions/votes to avoid false line crossings.
                    self.three_line.reset_positions()
                    self.previous_side.clear()
                    self.previous_x.clear()
                    self.previous_observation_frame.clear()
                    self.confirmed_ids.clear()
                    self.last_seen_frame.clear()
                    self.class_votes.clear()
                    for ident in list(self.pending_comparisons):self.save_pending_comparison(ident)
                    self.finish_size_counts(force=True)
                    self.belt_assist.reset()
                    self.size_classifier.reset()
                    self.observe_size_decisions.clear()
                    if self.oak_size_model is not None:self.oak_size_model.reset()
                    # Completed line counts remain; new track IDs use a new namespace.
                    # Continue reading frames, including recording this one.
                    if self.review_writer is not None:
                        self.review_writer.write(frame)
                    continue
                perf_track_seconds += (
                    time.monotonic() - started
                )
                perf_frames += 1

                detections = []

                if (
                    result.boxes is not None
                    and result.boxes.id is not None
                ):
                    boxes = result.boxes.xyxy.cpu().numpy()
                    ids = [int(value) + self.tracker_recoveries * 1000000
                           for value in result.boxes.id.int().cpu().tolist()]
                    self.three_line.begin_frame(ids)
                    test_counter = self.logic_test_counter
                    if test_counter is not None:
                        test_counter.begin_frame(ids)
                    confidences = (
                        result.boxes.conf.cpu().tolist()
                    )
                    class_ids = (
                        result.boxes.cls.int().cpu().tolist()
                    )

                    for detection_index, (
                        box, track_id, confidence, class_id
                    ) in enumerate(
                        zip(boxes, ids, confidences, class_ids)
                    ):
                        if not acceptable_box(
                            box, width, height
                        ):
                            continue

                        class_name = tyre_class_name(
                            model.names.get(
                                int(class_id), "unknown"
                            )
                        )

                        if (
                            class_name != "unknown"
                            and track_id not in self.counted_ids
                            and confidence >= self.confidence
                        ):
                            self.class_votes[track_id][class_name] += (
                                float(confidence)
                            )

                        if self.size_trial_enabled and self.oak_size_model is not None and (track_id not in self.counted_ids or track_id in self.pending_size_counts):
                            self.oak_size_model.observe(track_id,frame,box,list(zip(ids,boxes)),self.belt_assist.edges,confidence>=self.confidence)
                        if self.size_trial_enabled:
                            self.size_classifier.observe(track_id,box,list(zip(ids,boxes)),width,height,
                                self.processing_frame,confidence>=self.confidence,self.belt_assist.settings)
                            observed_size=self.size_classifier.decision(track_id,self.processing_frame)
                            if observed_size['diameter_mm'] is not None:self.observe_size_decisions[track_id]=observed_size
                        if self.live_comparison_enabled:
                            self.belt_assist.observe(track_id, box, list(zip(ids, boxes)),
                                width, height, self.processing_frame, confidence >= self.confidence)

                        x1, y1, x2, y2 = (
                            int(value) for value in box
                        )
                        cx, cy = count_point((x1,y1,x2,y2),width,height)
                        counting_y = float(cy)

                        self.last_seen_frame[track_id] = self.processing_frame
                        if confidence >= self.confidence:
                            self.confirmed_ids.add(track_id)
                        # Classification label for this tracked tyre.
                        tyre_type, class_score = tyre_class_vote(
                            self.class_votes.get(track_id, {})
                        )

                        size_changed = False
                        size_evidence = None
                        classification_default = False
                        if self.size_trial_enabled:
                            size_evidence=self.size_classifier.decision(track_id,self.processing_frame)
                            if self.oak_size_model is not None:
                                size_evidence=self.oak_size_model.decision(track_id)
                            tyre_type=size_evidence["final_class"]
                            probabilities=size_evidence.get("classifier_probabilities")
                            if "classifier_ready" in size_evidence:
                                if size_evidence.get("classifier_ready") and probabilities:
                                    class_score=float(max(probabilities))
                                else:
                                    class_score=None
                                    classification_default=True
                            elif size_evidence.get("size_passenger_default"):
                                class_score=None
                                classification_default=True
                            elif size_evidence.get("diameter_mm") is not None:
                                # Belt-relative size estimates have no probability score.
                                class_score=None

                        if tyre_type == "passenger":
                            display_type = "PASSENGER"
                            display_colour = (60, 220, 80)
                        elif tyre_type in ("standard_suv","heavy_4x4"):
                            display_type=SIZE_LABELS[tyre_type].upper()
                            display_colour=(255,140,35) if tyre_type=="standard_suv" else (225,225,225)
                        elif tyre_type == "truck":
                            display_type = "TRUCK"
                            display_colour = (180, 100, 255)
                        elif tyre_type == "4x4":
                            display_type = "SUV / 4X4"
                            display_colour = (255, 140, 35)
                        else:
                            display_type = "UNCLASSIFIED"
                            display_colour = (180, 180, 180)

                        # Keep the final per-track class in the overlay tuple.
                        # Show Boxes must match the current classifier, not the detector's
                        # older generic class name. Indexes 0-5 stay stable for other tools.
                        detections.append((
                            x1, y1, x2, y2, int(track_id), float(confidence),
                            tyre_type, class_score, classification_default,
                        ))

                        label = f"{display_type} ID:{int(track_id)}"
                        if class_score is not None:
                            label += f" CLS:{class_score:.0%}"
                        if classification_default:
                            label += " DEFAULT"
                        if size_evidence:
                            mm=size_evidence.get("diameter_mm")
                            if mm is not None:
                                label += f" ~{mm:.0f}mm TRIAL"
                            elif classification_default:
                                label += " TRIAL"
                            if size_changed:
                                label += " assisted"
                        if self.show_tyre_labels and self.source_kind != "oak":
                            cv2.putText(
                                frame,
                                label,
                                (max(0, x1), max(20, y1 - 8)),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.52,
                                display_colour,
                                2,
                                cv2.LINE_AA
                            )

                        if test_counter is not None:
                            test_counter.observe(int(track_id),cx,counting_y,width,height,self.line_ratio,
                                                 self.processing_frame,confidence >= self.confidence,(x2-x1,y2-y1))
                        # Keep the three-line tracker observing OAK tyres outside
                        # shift hours. Only validated line-crossing events are counted;
                        # manual pauses and video-review sessions remain gated.
                        overtime_monitor = (self.source_kind == "oak" and not self.manual_test
                                            and not self.operator_paused and self.logic_test_counter is None)
                        if self.counting_enabled or overtime_monitor:
                            event = self.three_line.observe(
                                int(track_id), cx, counting_y, width, height,
                                self.line_ratio, self.processing_frame,
                                confidence >= self.confidence, (x2-x1,y2-y1))
                            if event and self.running and not self.operator_paused and (
                                    self.counting_enabled or overtime_monitor):
                                tyre_type, class_conf = tyre_class_vote(self.class_votes.get(track_id, {}))
                                count_stamp=brisbane_now()
                                self.counted_ids.add(track_id)
                                self.overlap_events.counted(track_id,count_stamp.isoformat(),self.processing_frame)
                                self.overlap_review.counted(track_id,count_stamp.isoformat(),tyre_type)
                                if self.size_trial_enabled:
                                    self.pending_size_counts[track_id]=dict(source=source_name,confidence=float(confidence),
                                        original=tyre_type,vote=class_conf,stamp=count_stamp,frame=self.processing_frame,
                                        sequence=frame_sequence,recording=getattr(source,'review_recording_path',None) or getattr(source,'recording_path',None),mono=time.monotonic())
                                else:
                                    log_count(source_name, track_id, confidence, tyre_type, class_conf)
                                    self.session_type_counts[tyre_type] += 1
                                    self.session_count += 1
                                    self.counted.emit(track_id, float(confidence))

                self.finish_size_counts()


                auto_active=bool(self.overlap_auto_enabled and self.source_kind=='oak' and not self.manual_test
                    and self.counting_enabled and not self.operator_paused and oak_in_operating_hours())
                self.overlap_events.tick(de…33658 tokens truncated…rgs):
        muted=self.celebration_mute.isChecked()
        selected=(self.celebration_sound_combo.currentData()
                  if hasattr(self,"celebration_sound_combo") else get_state("celebration_sound","random"))
        sounds=getattr(self,"celebration_sounds",CELEBRATION_SOUNDS)
        label=("Shuffle all supplied sounds" if selected=="random" else
               sounds.get(selected, ("Selected sound unavailable",None))[0])
        self.celebration_indicator.setText("Celebrations: MUTED · enable in Admin → Performance" if muted else "Celebrations: ON · "+label)
        self.celebration_indicator.setStyleSheet("color:#eeb85a;font-size:11px;" if muted else "color:#7295b3;font-size:11px;")

    def celebration_selection_changed(self, *_args):
        selected=self.celebration_sound_combo.currentData()
        set_state("celebration_sound",selected if selected else "random")
        self.update_celebration_indicator()

    def deliver_record_celebration(self, achievements=None):
        """Persist a short-lived retry when Windows cannot start the sound."""
        pending=getattr(self,"_pending_record_sound",None)
        if not hasattr(self,"_pending_record_sound"):
            try:pending=json.loads(get_state("pending_record_sound","null"))
            except (ValueError,TypeError):pending=None
        if achievements:
            best_hour=any("NEW BEST HOUR" in str(item) for item in achievements)
            if best_hour:
                pending=dict(created=time.time(),attempts=0,next_attempt=0,text=" · ".join(achievements))
                log("Best-hour alert event: "+pending['text'])
        if pending and "NEW BEST HOUR" not in str(pending.get("text","")):
            pending=None
        self._pending_record_sound=pending
        if not pending:return
        if self.celebration_mute.isChecked():
            self.celebration_sound_status.setText("Record reached, but automatic celebrations are muted.")
            log("Celebration skipped: muted")
            pending=None
        elif time.time()-pending['created']>120:
            log("Celebration retry expired")
            pending=None
        elif self.alarm_state.get("active"):
            self.celebration_sound_status.setText("Celebration waiting: operational alarm has priority.")
        elif time.time()>=pending['next_attempt']:
            pending['attempts']+=1
            if self.play_celebration_sound():
                log("Automatic celebration sound started")
                self.update_celebration_indicator()
                pending=None
            elif pending['attempts']>=3:
                log("Automatic celebration sound failed after three attempts; check Admin > Performance")
                self.celebration_indicator.setText("Celebration sound failed · check Admin → Performance")
                pending=None
            else:
                self.celebration_indicator.setText("Celebration sound retry pending · check Windows audio")
                pending['next_attempt']=time.time()+5
                log("Automatic celebration sound unavailable; retry scheduled")
        self._pending_record_sound=pending
        set_state("pending_record_sound",json.dumps(pending))

    def claim_daily_record(self, total, previous_best, day):
        """One record celebration per production date, persisted across restarts."""
        if previous_best <= 0 or total <= previous_best:
            return False
        key="celebrated_daily_"+day
        if get_state(key,"0")=="1":return False
        set_state(key,"1")
        return True

    def play_celebration_sound(self, preview=False, backend=None):
        if self.alarm_state.get("active"):
            self.celebration_sound_status.setText("Operational alarm active · celebration audio blocked.");return False
        if not preview and self.celebration_mute.isChecked():
            self.celebration_sound_status.setText("Automatic celebrations are muted. Uncheck Mute celebrations to enable.")
            return False
        selected=(self.celebration_sound_combo.currentData()
                  if hasattr(self,"celebration_sound_combo") else get_state("celebration_sound","random"))
        try:
            shuffle_state=json.loads(get_state("celebration_shuffle","{}"))
        except (ValueError,TypeError):
            shuffle_state={}
        if not isinstance(shuffle_state,dict):shuffle_state={}
        next_shuffle=None
        sounds=getattr(self,"celebration_sounds",CELEBRATION_SOUNDS)
        if selected=="random":
            available=[key for key,(_label,filename) in sounds.items() if resource_path(filename).is_file()]
            if not available:
                self.celebration_sound_status.setText("No celebration sounds are available.");return False
            key,next_shuffle=celebration_library.plan_shuffle(available,shuffle_state)
        else:
            key=selected
        if key not in sounds:
            self.celebration_sound_status.setText("Selected celebration sound is unavailable.");return False
        label,filename=sounds[key]
        path=resource_path(filename)
        if not path.is_file():
            self.celebration_sound_status.setText("Missing audio file: "+filename);return False
        try:
            if backend is None:
                if sys.platform!="win32":
                    self.celebration_sound_status.setText("Speaker playback must be tested on the Windows PC.");return False
                import winsound
                backend=winsound
            backend.PlaySound(str(path),backend.SND_FILENAME|backend.SND_ASYNC|backend.SND_NODEFAULT)
            self._last_celebration_sound=key
            if next_shuffle is not None:
                set_state("celebration_shuffle",json.dumps(next_shuffle))
            log("Celebration sound started: "+key+" · "+label)
            self.celebration_sound_status.setText("Playing: "+label+" · check Windows volume and speakers.")
            return True
        except Exception as exc:
            log(f"Celebration audio unavailable: {exc}")
            self.celebration_sound_status.setText("Audio playback failed: "+str(exc));return False

    def stop_celebration_preview(self, backend=None):
        if self.alarm_state.get("active"):
            self.celebration_sound_status.setText("Operational alarm remains active.");return False
        try:
            if backend is None:
                if sys.platform!="win32":return False
                import winsound
                backend=winsound
            backend.PlaySound(None,0)
            self.celebration_sound_status.setText("Celebration preview stopped.");return True
        except Exception as exc:
            self.celebration_sound_status.setText(str(exc));return False

    def stop_alarm_sound(self):
        if sys.platform=="win32":
            import winsound
            winsound.PlaySound(None,0)
        self.alarm_sound_active=False

    def alarm_tick(self):
        if not self.alarm_state.get("active"):return
        if sys.platform=="win32":
            if not self.alarm_sound_active:
                try:
                    import winsound
                    tone=make_tone(DATA/"foreign_alarm.wav")
                    winsound.PlaySound(str(tone),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_LOOP)
                    self.alarm_sound_active=True
                except Exception:
                    QApplication.beep()
        else:
            QApplication.beep()

    def ask_admin(self):
        password,ok=QInputDialog.getText(self,"Alarm admin","Admin password:",QLineEdit.Password)
        if not ok:return False
        try:valid=verify_password(self.admin_path,password)
        except Exception:valid=False
        if not valid:QMessageBox.warning(self,"Admin access","Incorrect password or unreadable admin credentials.")
        return valid

    def configure_alarm_admin(self):
        if self.admin_path.exists() and not self.ask_admin():return False
        password,ok=QInputDialog.getText(self,"Alarm admin","New password (at least 6 characters):",QLineEdit.Password)
        if not ok:return False
        confirm,ok=QInputDialog.getText(self,"Alarm admin","Repeat new password:",QLineEdit.Password)
        if not ok:return False
        if password!=confirm:
            QMessageBox.warning(self,"Alarm admin","Passwords do not match.");return False
        try:set_password(self.admin_path,password)
        except Exception as exc:
            QMessageBox.warning(self,"Alarm admin",str(exc));return False
        QMessageBox.information(self,"Alarm admin","Admin password saved.")
        return True

    def reset_foreign_alarm(self):
        if self.worker is not None and getattr(self.worker,"foreign_active",False):
            QMessageBox.information(self,"Foreign object present",
                "The alarm will stop automatically after the detector no longer sees the object.")
            return
        self.on_foreign_presence([])

    def update_overlay_mode(self, mode):
        worker = getattr(self, "worker", None)
        if worker is not None:
            worker.overlay_mode = "Bounding Boxes" if self.oak_view_combo.currentText() == "Show Boxes" else "None"
        self._oak_preview_sequence = -1

    def update_tyre_label_visibility(self, checked):
        worker = getattr(self, "worker", None)

        if worker is not None:
            worker.show_tyre_labels = bool(checked)
        self._oak_preview_sequence = -1

    def toggle_counters(self):
        visible = not self.counters_panel.isVisible()
        self.counters_panel.setVisible(visible)
        self.counters_btn.setText("Hide counters" if visible else "Show counters")

    def toggle_controls(self):
        visible = not self.controls_tabs.isVisible()
        self.controls_tabs.setVisible(visible)
        self.controls_btn.setText(
            "Hide controls"
            if visible else "Show controls"
        )

    def export_management_report(self, weekly=False):
        if getattr(self,"_management_thread",None) is not None and self._management_thread.is_alive():return
        now=brisbane_now()
        self.management_daily_btn.setEnabled(False);self.management_weekly_btn.setEnabled(False)
        self.management_report_status.setText("Preparing charts and production report...")
        def work():
            try:
                from management_reports import build_briefing
                _,paths=build_briefing(DB,OAK_NAME,REPORTS/"management",now,weekly,
                    DATA/"foreign_incidents",OAK_RECORDINGS,resource_path("tyrecycle_logo.png"))
                result=dict(paths={k:str(v) for k,v in paths.items()})
            except Exception as exc:
                log(f"Management export failed: {exc}");result=dict(error=str(exc))
            self.management_report_ready.emit(result)
        self._management_thread=threading.Thread(target=work,name="TyreTrack management report",daemon=True)
        self._management_thread.start()

    def management_report_finished(self, result):
        if getattr(self,"closing",False):return
        self.management_daily_btn.setEnabled(True);self.management_weekly_btn.setEnabled(True)
        if 'error' in result:
            self.management_report_status.setText("Report failed: "+result['error']);return
        self.management_report_status.setText("PDF + CSV saved: "+result['paths']['pdf'])
        if sys.platform=="win32":os.startfile(str(Path(result['paths']['pdf']).parent))

    def open_supervisor_reports(self):
        """Read-only incident register; does not interfere with counting or Gmail."""
        dialog = QDialog(self)
        dialog.setWindowTitle("TyreTrack | Supervisor No Count Reports")
        dialog.resize(1050, 610)
        layout = QVBoxLayout(dialog)
        heading = QLabel("SUPERVISOR NO COUNT REPORTS")
        heading.setStyleSheet("font-size: 19px; font-weight: bold;")
        layout.addWidget(heading)
        summary_label = QLabel("Loading incidents…")
        layout.addWidget(summary_label)
        controls = QHBoxLayout()
        today_only = QCheckBox("Today only (Brisbane)")
        today_only.setChecked(True)
        refresh = QPushButton("Refresh")
        controls.addWidget(today_only)
        controls.addStretch()
        controls.addWidget(refresh)
        layout.addLayout(controls)
        table = QTableWidget(0, 7)
        table.setHorizontalHeaderLabels(["Incident ID", "Started (Brisbane)", "Duration", "Status", "Reason", "Supervisor", "Comments"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setAlternatingRowColors(True)
        table.setStyleSheet("QTableWidget { background-color:#102338; alternate-background-color:#183149; color:#edf6ff; gridline-color:#35516a; selection-background-color:#206697; selection-color:#ffffff; } QHeaderView::section { background-color:#142b41; color:#edf6ff; padding:6px; border:1px solid #35516a; } QTableCornerButton::section { background-color:#142b41; }")
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(0, 195)
        table.setColumnWidth(1, 155)
        table.setColumnWidth(2, 100)
        table.setColumnWidth(3, 150)
        table.setColumnWidth(4, 160)
        table.setColumnWidth(5, 125)
        layout.addWidget(table)
        detail = QLabel("Select an incident to view its full comments.")
        detail.setWordWrap(True)
        layout.addWidget(detail)

        def load_rows():
            try:
                # Database connection is always closed before returning to Qt.
                with no_count_replies.db_connection(DB) as con:
                    no_count_replies.ensure_table(con)
                    sql = ("SELECT incident_id, started_brisbane, ended_brisbane, "
                           "status, COALESCE(reason,''), COALESCE(supervisor,''), "
                           "COALESCE(comments,'') FROM supervisor_no_count")
                    params = ()
                    if today_only.isChecked():
                        sql += " WHERE started_brisbane LIKE ?"
                        params = (brisbane_now().strftime('%Y-%m-%d') + '%',)
                    sql += " ORDER BY started_brisbane DESC LIMIT 2000"
                    rows = con.execute(sql, params).fetchall()
                table.setRowCount(len(rows))
                complete = 0
                for row_i, (incident, started, ended, status, reason, supervisor, comments) in enumerate(rows):
                    complete += status == 'COMPLETED'
                    duration = 'Ongoing'
                    if ended:
                        try:
                            minutes = max(0, int((datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds() // 60))
                            duration = f'{minutes // 60}h {minutes % 60}m'
                        except (ValueError, TypeError):
                            duration = 'Unknown'
                    values = (incident, started, duration, status, reason or 'Awaiting reply', supervisor or '—', comments)
                    for col_i, value in enumerate(values):
                        cell = QTableWidgetItem(str(value))
                        cell.setToolTip(str(value))
                        table.setItem(row_i, col_i, cell)
                summary_label.setText(f"Incidents: {len(rows)}    Completed: {complete}    Awaiting reply: {len(rows)-complete}")
                detail.setText("Select an incident to view its full comments.")
            except Exception as exc:
                summary_label.setText("Unable to read supervisor incidents")
                detail.setText(str(exc))
                log(f"Supervisor incident viewer failed: {exc}")

        def show_details():
            row = table.currentRow()
            if row >= 0:
                ident = table.item(row, 0)
                comments = table.item(row, 6)
                detail.setText(f"{ident.text() if ident else ''} — Comments: {comments.text() if comments and comments.text() else 'None supplied'}")

        refresh.clicked.connect(load_rows)
        today_only.toggled.connect(load_rows)
        table.itemSelectionChanged.connect(show_details)
        # Refresh while visible to show new Gmail replies without reopening.
        timer = QTimer(dialog)
        timer.timeout.connect(load_rows)
        timer.start(30000)
        load_rows()
        dialog.exec_()

    def open_fullscreen(self):
        if self.fullscreen_dialog is not None:
            self.fullscreen_dialog.raise_()
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(
            "TyreTrack — Fullscreen video"
        )

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)

        video = VideoLabel()
        video.editable = False
        video.fullscreen_requested.connect(
            dialog.reject
        )
        layout.addWidget(video, 1)

        close_btn = QPushButton(
            "Return to dashboard  •  "
            "Esc or double-click video"
        )
        close_btn.clicked.connect(
            dialog.reject
        )
        layout.addWidget(close_btn)

        if self.video._pix is not None:
            video._pix = QPixmap(
                self.video._pix
            )
            video._redraw()

        self.fullscreen_dialog = dialog
        self.fullscreen_video = video
        dialog.finished.connect(
            self.fullscreen_closed
        )
        dialog.showFullScreen()

    def fullscreen_closed(self, _result):
        dialog = self.fullscreen_dialog
        self.fullscreen_dialog = None
        self.fullscreen_video = None

        self.video._redraw()
        if dialog is not None:
            dialog.deleteLater()

    def display_frame(self, value):
        emitted_at = None
        frame = value

        if isinstance(value, tuple):
            frame, emitted_at = value

        started = time.monotonic()
        prepared = self.video.prepare_frame(frame)
        self.video.set_prepared_frame(prepared, redraw=self.fullscreen_video is None)
        if self.fullscreen_video is not None:
            self.fullscreen_video.set_prepared_frame(prepared)
        self.gui_timing("frame_prepare", (time.monotonic()-started)*1000)

        if emitted_at is not None:
            if not hasattr(self, "_perf_gui_since"):
                self._perf_gui_since = time.monotonic()
                self._perf_gui_frames = 0
                self._perf_gui_delay_sum = 0.0
                self._perf_gui_delay_max = 0.0

            delay = max(
                0.0,
                time.monotonic() - emitted_at,
            )
            self._perf_gui_frames += 1
            self._perf_gui_delay_sum += delay
            self._perf_gui_delay_max = max(
                self._perf_gui_delay_max,
                delay,
            )

            elapsed = (
                time.monotonic()
                - self._perf_gui_since
            )
            if elapsed >= 10:
                count = max(
                    1, self._perf_gui_frames
                )
                log(
                    "PERF GUI display: "
                    f"fps={self._perf_gui_frames / elapsed:.1f}, "
                    "queue_avg_ms="
                    f"{1000 * self._perf_gui_delay_sum / count:.0f}, "
                    "queue_max_ms="
                    f"{1000 * self._perf_gui_delay_max:.0f}"
                )

                self._perf_gui_since = (
                    time.monotonic()
                )
                self._perf_gui_frames = 0
                self._perf_gui_delay_sum = 0.0
                self._perf_gui_delay_max = 0.0

    def gui_timing(self, stage, milliseconds):
        if not hasattr(self, "_gui_timings"):
            self._gui_timings = {}
            self._gui_timing_since = time.monotonic()
        values = self._gui_timings.setdefault(stage, [0, 0.0, 0.0])
        values[0] += 1; values[1] += milliseconds; values[2] = max(values[2], milliseconds)
        now = time.monotonic()
        if now-self._gui_timing_since >= 10:
            details = ", ".join(f"{key}_avg_ms={total/max(1,count):.1f}, {key}_max_ms={maximum:.1f}"
                                for key,(count,total,maximum) in sorted(self._gui_timings.items()))
            active = self.fullscreen_video if self.fullscreen_video is not None else self.video
            log("PERF GUI stages: "+details+f", marquee_gap_max_ms={getattr(self.record_progress, '_max_motion_gap_ms', 0):.1f}, image_paint_max_ms={getattr(active, '_max_image_paint_ms', 0):.1f}")
            active._max_image_paint_ms = 0
            self.record_progress._max_motion_gap_ms = 0
            self._gui_timings = {}; self._gui_timing_since = now

    def scan_secondary_cameras(self):
        if not DEPTHAI_OK:
            self.camera2_status.setText("CAMERA 2 · DepthAI is not installed")
            return
        try:
            current=self.camera2_devices.currentText().strip()
            self.camera2_devices.clear()
            primary_mxid=self.primary_oak_mxid()
            found=[]
            for info in dai.Device.getAllAvailableDevices():
                mxid=info.getMxId()
                if primary_mxid and mxid==primary_mxid:
                    continue
                found.append(mxid)
                self.camera2_devices.addItem(mxid,mxid)
            if current:
                index=self.camera2_devices.findText(current)
                if index>=0:self.camera2_devices.setCurrentIndex(index)
                else:self.camera2_devices.setEditText(current)
            self.camera2_status.setText("CAMERA 2 · Select the serial number for the second physical OAK-D" if found else "CAMERA 2 · No available OAK devices found")
        except Exception as exc:
            self.camera2_status.setText("CAMERA 2 · Scan failed · "+str(exc)[:100])

    def primary_oak_mxid(self):
        worker=getattr(self,"worker",None)
        source=getattr(worker,"oak_source",None)
        device=getattr(source,"device",None)
        if device is None:return ""
        try:return str(device.getDeviceInfo().getMxId())
        except Exception:return ""

    def restore_secondary_camera(self):
        mxid=get_state("secondary_oak_mxid","").strip()
        if not mxid or self.closing:return
        self.camera2_devices.setEditText(mxid)
        self.connect_secondary_camera()

    def connect_secondary_camera(self):
        mxid=self.camera2_devices.currentText().strip()
        if not mxid:
            self.camera2_status.setText("CAMERA 2 · Enter or select its OAK serial number")
            return
        primary_mxid=self.primary_oak_mxid()
        if primary_mxid and mxid==primary_mxid:
            self.camera2_status.setText("CAMERA 2 · Choose the other OAK-D serial number")
            return
        self.disconnect_secondary_camera()
        active=getattr(self,"secondary_camera_worker",None)
        if active is not None and active.isRunning():
            self.camera2_status.setText("CAMERA 2 · Previous connection is still closing")
            return
        set_state("secondary_oak_mxid",mxid)
        self.camera2_view.setText("CONNECTING TO\n"+mxid)
        worker=SecondaryOakPreview(mxid)
        worker.frame_ready.connect(self.display_secondary_camera_frame)
        worker.status.connect(self.camera2_status.setText)
        worker.finished.connect(self.secondary_camera_finished)
        self.secondary_camera_worker=worker
        worker.start()

    def disconnect_secondary_camera(self):
        worker=getattr(self,"secondary_camera_worker",None)
        if worker is not None:
            worker.requestInterruption()
            if worker.isRunning():worker.wait(4000)
            if worker.isRunning():
                self.camera2_status.setText("CAMERA 2 · Waiting for device to close")
                return
            self.secondary_camera_worker=None
        self.camera2_view.setPixmap(QPixmap())
        self.camera2_view.setText("SECOND OAK CAMERA\nNOT CONNECTED")

    def secondary_camera_finished(self):
        worker=self.sender()
        if worker is self.secondary_camera_worker and not worker.isRunning():
            self.secondary_camera_worker=None

    def display_secondary_camera_frame(self, frame):
        if frame is None:return
        pix=VideoLabel.prepare_frame(frame)
        self.camera2_view.setText("")
        self.camera2_view.setPixmap(pix.scaled(self.camera2_view.size(),Qt.KeepAspectRatio,Qt.FastTransformation))

    def refresh_review_recording_status(self):
        recorder = self.review_video_recorder
        if recorder is None:
            self.review_record_status.setText(
                "Waiting for OAK camera · annotated clips save in data/oak_recordings"
                if RECORD_OAK_VIDEO else
                "Off · annotated clips are saved in data/oak_recordings"
            )
        elif recorder.state == "recording":
            elapsed = int(recorder.elapsed_seconds)
            self.review_record_status.setText(
                f"Recording {elapsed // 60:02d}:{elapsed % 60:02d} / 05:00 · "
                f"{recorder.source_frames_queued} analysed frames · skipped {recorder.dropped_frames}"
            )
        elif recorder.state == "finalizing":
            self.review_record_status.setText("Finalising the five-minute MP4 and count summary…")
        elif recorder.state == "saved":
            self.review_record_status.setText(
                f"Saved {recorder.path.name} · {recorder.frames_written} video frames · "
                f"{recorder.dropped_frames} preview frames skipped · data/oak_recordings"
            )
        elif recorder.state == "error":
            self.review_record_status.setText("OAK review recording failed: " + str(recorder.error))

    def display_oak_preview(self):
        now = time.monotonic()
        previous = getattr(self, "_last_preview_callback", now)
        self._last_preview_callback = now
        self.gui_timing("preview_callback_interval", (now-previous)*1000)
        worker = self.worker

        if (
            worker is None
            or not worker.isRunning()
            or worker.source_kind != "oak"
            or worker.oak_source is None
        ):
            return

        detections = ()
        mode = self.overlay_mode_combo.currentText()
        matched_view = self.oak_view_combo.currentText() == "Show Boxes"
        recorder = self.review_video_recorder
        if RECORD_OAK_VIDEO:
            should_start = recorder is None or recorder.state == "saved" or (
                recorder.state == "error" and not self._record_oak_enabled_last
            )
            if should_start:
                try:
                    from review_video import FiveMinuteReviewRecorder
                    recorder = FiveMinuteReviewRecorder(OAK_RECORDINGS, fps=15.0, duration_seconds=300)
                    self.review_video_recorder = recorder
                    self._review_last_sequence = None
                    worker.oak_source.review_recording_path = str(recorder.path)
                except Exception as exc:
                    log("Annotated OAK recording start failed: " + str(exc))
                    self.review_record_status.setText("OAK review recording failed: " + str(exc))
            elif recorder is not None and recorder.state == "recording":
                worker.oak_source.review_recording_path = str(recorder.path)
        elif recorder is not None and recorder.state == "recording":
            recorder.stop()
            worker.oak_source.review_recording_path = None
        self._record_oak_enabled_last = bool(RECORD_OAK_VIDEO)
        recording_review = recorder is not None and recorder.state == "recording"
        # AI boxes and labels stay on the exact analysed frame; live view is independent.
        overlay = worker.latest_oak_overlay() if matched_view or recording_review else None
        if matched_view:
            if overlay is None:
                return
            captured_at, sequence, dimensions, detections, processed_frame, result = overlay
            frame = processed_frame.copy()
        else:
            frame, sequence, captured_at = worker.oak_source.preview_snapshot()
        display_key = (matched_view, sequence)
        if frame is None or display_key == self._oak_preview_sequence:
            return
        self._oak_preview_sequence = display_key
        visible_box_count = 0
        if matched_view:
            visible_box_count = draw_detections(frame, detections)
        if not matched_view:
            cv2.putText(frame, "SMOOTH LIVE", (8,18), cv2.FONT_HERSHEY_SIMPLEX,.42,(255,255,255),1)

        draw_line_and_total(
            frame,
            worker.line_ratio,
            worker.line_angle,
            worker.line_length,
            worker.session_count,
            worker.three_line.mode,
            worker.direction,
            worker.three_line.top_ratio,worker.three_line.bottom_ratio,
            worker.three_line.left_ratio,worker.three_line.right_ratio,
        )
        if matched_view:
            visible_text=f"BOXES NOW {visible_box_count}  |  SESSION COUNT {worker.session_count}"
            text_width=cv2.getTextSize(visible_text,cv2.FONT_HERSHEY_SIMPLEX,.40,1)[0][0]
            left=max(8,frame.shape[1]-text_width-16)
            cv2.rectangle(frame,(left,8),(frame.shape[1]-8,35),(0,0,0),-1)
            cv2.putText(frame,visible_text,(left+4,27),cv2.FONT_HERSHEY_SIMPLEX,.40,
                (255,255,255),1,cv2.LINE_AA)

        if self.show_fixed_lines.isChecked():
            h, w = frame.shape[:2]
            for ratio, label in ((worker.three_line.bottom_ratio, "START"), (worker.three_line.top_ratio, "END")) if worker.direction == "Bottom to Top" else ((worker.three_line.top_ratio, "START"), (worker.three_line.bottom_ratio, "END")):
                y = round(ratio * (h-1))
                cv2.line(frame, (round(worker.three_line.left_ratio*(w-1)),y), (round(worker.three_line.right_ratio*(w-1)),y), (180,180,180), 2)
                cv2.putText(frame, label, (10,max(18,y-7)), cv2.FONT_HERSHEY_SIMPLEX,.5,(220,220,220),1)
        counts = worker.three_line
        cv2.putText(frame, f"{counts.mode.upper().replace('ZIGZAG_REVERSE','DIAGONAL 2').replace('ZIGZAG','DIAGONAL')} S:{counts.crossings[0]} M:{counts.crossings[1]} E:{counts.crossings[2]} | recovered M:{counts.recoveries[1]} E:{counts.recoveries[2]}", (8,frame.shape[0]-10), cv2.FONT_HERSHEY_SIMPLEX,.4,(255,255,255),1)
        if recording_review and overlay is not None:
            _, review_sequence, _, review_detections, processed_frame, _ = overlay
            if review_sequence != self._review_last_sequence:
                review_frame = processed_frame.copy()
                draw_detections(review_frame, review_detections)
                draw_line_and_total(
                    review_frame, worker.line_ratio, worker.line_angle, worker.line_length,
                    worker.session_count, worker.three_line.mode, worker.direction,
                    worker.three_line.top_ratio, worker.three_line.bottom_ratio,
                    worker.three_line.left_ratio, worker.three_line.right_ratio,
                )
                summary = {
                    "elapsed_seconds": int(recorder.elapsed_seconds),
                    "total_count": int(worker.session_count),
                    "classes": {str(k): int(v) for k, v in worker.session_type_counts.items()},
                    "line_crossings": [int(v) for v in worker.three_line.crossings],
                    "line_recoveries": [int(v) for v in worker.three_line.recoveries],
                    "frame_sequence": int(review_sequence),
                }
                from review_video import annotate_review_summary
                annotate_review_summary(review_frame, summary)
                recorder.submit(review_frame, summary)
                self._review_last_sequence = review_sequence

        self.display_frame(frame)

        self._oak_preview_frames += 1
        elapsed = (
            time.monotonic()
            - self._oak_preview_since
        )

        if elapsed >= 10:
            age_ms = (
                1000 * max(
                    0.0,
                    time.monotonic() - captured_at,
                )
                if captured_at is not None
                else -1
            )
            log(
                f"PERF OAK preview ({'matched' if matched_view else 'live'}): "
                f"fps={self._oak_preview_frames / elapsed:.1f}, "
                f"latest_frame_age_ms={age_ms:.0f}"
            )
            self._oak_preview_since = (
                time.monotonic()
            )
            self._oak_preview_frames = 0

    def update_source_status(self):
        source = self.source_combo.currentText()
        is_file = source == "Video File"

        self.browse_btn.setVisible(is_file)
        self.file_lbl.setVisible(is_file)

        if is_file:
            name = (
                Path(self.video_path).name
                if self.video_path
                else "select a video"
            )
            self.source_status.setText(
                f"Source: {name}"
            )
        else:
            self.source_status.setText(
                f"Source: {source}"
            )

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select conveyor video",
            "",
            "Video (*.mp4 *.avi *.mov *.mkv)",
        )
        if not path:
            return

        self.video_path = path
        self.file_lbl.setText(
            Path(path).name
        )
        self.source_combo.setCurrentText(
            "Video File"
        )
        self.update_source_status()

        cap = cv2.VideoCapture(path)
        try:
            ok, frame = cap.read()
            if ok:
                self.display_frame(frame)
        finally:
            cap.release()

    def auto_schedule_changed(self, enabled):
        set_state("auto_schedule", "1" if enabled else "0")
        if enabled:
            set_state("auto_paused_day", "")
            self.auto_retry_at = 0.0

    def schedule_tick(self):
        if self.closing or getattr(self,"offline_testing",False):
            return
        if self.worker is not None and self.worker.isRunning():
            self.worker.show_fixed_lines = self.show_fixed_lines.isChecked()
            self.start_btn.setEnabled(self.worker.operator_paused)
            self.stop_btn.setEnabled(not self.worker.operator_paused)
            return
        if time.monotonic() < self.auto_retry_at:
            return
        self.auto_retry_at = time.monotonic() + 60
        self.start(automatic=True)

    def selected_source(self):
        return "oak", ""

    def set_running_controls(self, running):
        self.manual_oak_test.setEnabled(not running)
        self.foreign_switch.setEnabled(True)
        self.foreign_every.setEnabled(not running)
        self.video.editable = False
        self.video.update()

        self.start_btn.setEnabled(
            not running
        )
        self.stop_btn.setEnabled(running)
        self.reset_btn.setEnabled(
            not running
        )
        self.source_combo.setEnabled(
            not running
        )
        self.browse_btn.setEnabled(
            not running
        )
        self.dir_combo.setEnabled(
            not running
        )
        self.conf.setEnabled(
            not running
        )

        self.line_pos.setEnabled(self.line_mode.currentData()=="horizontal")
        self.middle_control.setEnabled(self.line_mode.currentData()=="horizontal")
        self.line_angle.setEnabled(False)
        self.line_length.setEnabled(False)

        for button in self.line_buttons:
            button.setEnabled(
                not running
            )

    def start(self, checked=False, automatic=False):
        if getattr(self,"offline_testing",False):
            if not automatic:self.open_video_test()
            return
        if self.worker is not None and self.worker.isRunning():
            self.worker.operator_paused = False
            self.start_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
            return

        selected = self.selected_source()
        if selected is None:
            return

        self.auto_attempt = automatic
        manual_test = selected[0] == "oak" and not automatic and self.manual_oak_test.isChecked()
        if selected[0] == "oak" and not manual_test:
            set_state("auto_paused_day", "")
        try:
            if selected[0] != "oak":
                raise ValueError("This production build supports OAK-D only.")
            if self.foreign_switch.isChecked():
                t,b,l,r=self.foreign_region_values()
                if not (t<b and l<r):raise ValueError("Foreign region requires top < bottom and left < right")
            self.session = 0
            self.test_events = []
            self.refresh_counts()

            worker = CounterWorker(
                selected[0],
                selected[1],
                self.dir_combo.currentText(),
                self.conf.value() / 100,
                IOU_DEFAULT,
                self.line_pos.value() / 100.0,
                self.line_angle.value(),
                self.line_length.value() / 100.0,
            )
            worker.belt_assist = BeltWidthAssist(self.belt_size_settings())
            worker.show_belt_edges=self.belt_edge_preview.isChecked()
            worker.review_status.connect(self.on_review_status)
            worker.three_line.set_mode(self.line_mode.currentData())
            worker.three_line.set_bounds(self.top_line_slider.value()/100,self.bottom_line_slider.value()/100)
            worker.three_line.set_span(self.left_span_slider.value()/100,self.right_span_slider.value()/100)
            worker.manual_test=manual_test
            worker.show_fixed_lines=self.show_fixed_lines.isChecked()
            worker.session_started_monotonic=time.monotonic()
            if manual_test:
                now=brisbane_now()
                next_start=now.replace(hour=5,minute=0,second=0,microsecond=0)
                worker.manual_test_end=next_start if now<next_start else next_start+timedelta(days=1)
            worker.overlay_mode = "Bounding Boxes" if self.oak_view_combo.currentText() == "Show Boxes" else "None"
            worker.show_tyre_labels = (
                self.show_tyre_labels.isChecked()
            )
            worker.foreign_enabled=self.foreign_switch.isChecked() and not self.foreign_recovery_hold
            if self.foreign_recovery_hold and self.foreign_switch.isChecked():
                self.on_foreign_status("FAULT: foreign detection paused for camera recovery; counting only. Use Apply camera settings to retry.")
            worker.foreign_confidence=self.foreign_conf.value()/100
            worker.foreign_every=self.foreign_every.value()
            worker.foreign_region=self.foreign_region_values()
            worker.foreign_event.connect(self.on_foreign_alarm)
            worker.foreign_presence.connect(self.on_foreign_presence)
            worker.foreign_status.connect(self.on_foreign_status)
            self.on_foreign_status("Loading foreign model..." if worker.foreign_enabled else "Disabled")
            self.worker = worker
            self.refresh_counts()

            worker.frame_ready.connect(
                self.display_frame
            )
            worker.counted.connect(
                self.on_count
            )
            worker.status.connect(
                self.on_status
            )
            worker.finished_clean.connect(
                self.worker_done
            )

            self.set_running_controls(True)
            worker.start()

            if selected[0] == "oak":
                self._oak_preview_sequence = 0
                self._oak_preview_since = (
                    time.monotonic()
                )
                self._oak_preview_frames = 0
                self.oak_preview_timer.start()

        except Exception as exc:
            log(
                "START failed:\n"
                + traceback.format_exc()
            )
            self.set_running_controls(False)
            if not automatic:
                QMessageBox.critical(self, "Start Failed", str(exc))
            else:
                self.status_lbl.setText(f"Auto OAK start failed; retry in 60 seconds: {exc}")

    def _confirm_admin_pin(self, action):
        """Guard operator-initiated shutdowns; scheduled stops are automatic."""
        pin, accepted = QInputDialog.getText(
            self, "TyreTrack administrator", f"Enter 4-digit PIN to {action}:",
            QLineEdit.Password,
        )
        if not accepted:
            return False
        if pin != "0808":
            QMessageBox.warning(self, "Administrator PIN", "Incorrect PIN. Action cancelled.")
            return False
        return True

    def stop(self, checked=False, scheduled=False):
        if self.worker is not None and self.worker.isRunning():
            self.worker.operator_paused = True
            self.worker.pause_day = brisbane_now().date()
            self.start_btn.setEnabled(True)
            self.stop_btn.setEnabled(False)
            self.status_lbl.setText("LIVE · counting paused · camera and recording remain connected")

    def worker_done(self):
        recorder = getattr(self, "review_video_recorder", None)
        if recorder is not None and recorder.state == "recording":
            recorder.stop()
        if self.worker is not None and self.worker.foreign_enabled and not self.foreign_fault:
            self.on_foreign_status("Stopped · foreign detector offline")
        self.oak_preview_timer.stop()
        self.set_running_controls(False)
        if getattr(self,"offline_testing",False):
            self.health.setText("● VIDEO TEST")
            self.status_lbl.setText("VIDEO TEST MODE · OAK reconnect paused · test counts isolated")

    def on_status(self, status):
        messages = {
            "COUNTING":
                "Counting in progress  •  Tyres count "
                "once across start, middle and end lines",
            "STOPPED":
                "Stopped  •  Session totals are "
                "ready to export",
        }
        self.status_lbl.setText(
            messages.get(status, status)
        )

        if status.startswith("ERROR:"):
            worker=getattr(self,"worker",None)
            if worker is not None and worker.foreign_enabled:
                self.foreign_recovery_hold = True
                self.auto_retry_at = time.monotonic() + 2
                log("OAK recovery: reconnecting without foreign detection after "+status)
                self.on_foreign_status("FAULT: camera error with foreign detection active. Reconnecting for counting only.")
            self.health.setText(
                "● CHECK SYSTEM"
            )
            self.health.setStyleSheet(
                "color:#ff9b9b"
            )
            if not self.auto_attempt:
                QMessageBox.critical(
                    self,
                    "TYRETRACK - System Error",
                    status[6:].strip()
                    + "\n\nFull details: "
                    + str(LOG),
                )
        elif status == "COUNTING":
            is_test=self.worker is not None and self.worker.manual_test
            if is_test:
                self.status_lbl.setText("OAK MANUAL TEST · live camera · counts excluded from production")
            self.health.setText("● OAK TEST" if is_test else "● COUNTING")
            self.health.setStyleSheet(
                "color:#7de7bc"
            )
        elif status.startswith("LIVE"):
            self.health.setText("● LIVE · COUNT OFF")
            self.health.setStyleSheet("color:#42B7FF")
        elif status == "STOPPED":
            self.health.setText(
                "● READY"
            )
            self.health.setStyleSheet("")

    def on_count(self, _track_id, _confidence):
        # Already committed to SQLite in CounterWorker.
        self.session += 1
        if self.worker is not None and (self.worker.source_kind == "video" or self.worker.manual_test):
            elapsed=(self.worker.processing_frame / max(1.0,self.worker.video_fps)
                     if self.worker.source_kind=="video" else time.monotonic()-self.worker.session_started_monotonic)
            self.test_events.append(elapsed)

        if self.worker is not None and self.worker.source_kind == "oak" and not self.worker.manual_test:
            if not hasattr(self, "_csv_exporter"):
                from background_export import CoalescedExport
                self._csv_exporter = CoalescedExport(
                    lambda: (export_daily_csv(), export_classification_csv()),
                    lambda exc: log(f"Daily CSV update failed: {exc}"))
            # Request a cheap committed-count read immediately; historical reports
            # cannot hold up this independent worker or overwrite its display.
            self.request_live_totals()
            if time.monotonic()-getattr(self,"_last_count_csv",0)>=10:
                self._last_count_csv=time.monotonic()
                self._csv_exporter.request()
            else:
                if not hasattr(self,"_csv_flush_timer"):
                    self._csv_flush_timer=QTimer(self)
                    self._csv_flush_timer.setSingleShot(True)
                    self._csv_flush_timer.timeout.connect(self._csv_exporter.request)
                if not self._csv_flush_timer.isActive():self._csv_flush_timer.start(10000)
        # SQLite already contains the count. The existing 1-second timer refreshes cards;
        # never scan all reports or write CSV synchronously for every crossing.

    @staticmethod
    def _slot_minutes(slot):
        """Duration for both datetime production slots and float video-test slots."""
        duration = slot["end"] - slot["start"]
        seconds = duration.total_seconds() if hasattr(duration, "total_seconds") else float(duration)
        return max(seconds / 60.0, 1.0 / 60.0)

    def refresh_production_hours(self, test_mode=False, test_seconds=0.0):
        if test_mode:
            # Recorded footage uses a virtual production clock beginning at 05:00.
            # These values never affect the real OAK production database.
            slots = []
            for index in range(13):
                begin = index * 3600.0
                finish = min((index + 1) * 3600.0, 12 * 3600.0 + 300.0)
                slots.append(dict(number=index+1, start=begin, end=finish,
                                  count=sum(begin <= t < finish for t in self.test_events),
                                  completed=test_seconds >= finish))
            completed = [s for s in slots if s["completed"]]
            best = max(completed, key=lambda s:s["count"]) if completed else None
            lowest = min(completed, key=lambda s:s["count"]) if completed else None
        else:
            if self._dashboard_cache is None: return
            slots, best, lowest = self._dashboard_cache['hourly']

        def display(slot):
            return f"H{slot['number']}  ·  {slot['count']:,}" if slot else "0  ·  waiting"

        completed_slots = [slot for slot in slots if slot['completed']]
        if test_mode:
            elapsed_seconds=min(12*3600+300,max(0.0,float(test_seconds)))
            elapsed_hours=max(elapsed_seconds/3600.0,1.0/60.0)
            produced=sum(slot['count'] for slot in slots if slot['start']<elapsed_seconds)
            current=next((slot for slot in slots if slot['start']<=test_seconds<slot['end']),None)
        else:
            now=brisbane_now()
            shift_start=slots[0]['start']
            shift_end=slots[-1]['end']
            elapsed_seconds=max(0.0,min((now-shift_start).total_seconds(),(shift_end-shift_start).total_seconds()))
            elapsed_hours=max(elapsed_seconds/3600.0,1.0/60.0)
            cutoff=shift_start+timedelta(seconds=elapsed_seconds)
            produced=sum(slot['count'] for slot in slots if slot['start']<cutoff)
            current=next((slot for slot in slots if slot['start']<=now<slot['end']),None)
        # Pace includes completed hours plus the current partial hour, so it
        # changes during the shift instead of staying frozen until the next
        # hour closes. Hourly tiles use the same live baseline.
        average=produced/elapsed_hours if elapsed_seconds>0 else 0.0
        self.production_average.setText(f"{average:,.1f} / hour\n{average/60:,.2f} / minute")
        achievements=[]
        if not test_mode:
            now = brisbane_now()
            # Catch records crossed in the final frame of an hour, and establish
            # the first non-empty completed hour as today's first benchmark.
            for candidate in slots:
                recent=candidate['completed'] and 0 <= (now-candidate['end']).total_seconds() <= 120
                is_current=candidate is current
                earlier=[slot for slot in completed_slots if slot['start']<candidate['start']]
                qualifies=(recent or (is_current and earlier)) and candidate['count']>max((slot['count'] for slot in earlier),default=0)
                key=candidate['start'].isoformat()
                if qualifies and key not in self._celebrated_hours:
                    self._celebrated_hours.add(key)
                    state_key="celebrated_"+key
                    if get_state(state_key,"0")!="1":
                        set_state(state_key,"1")
                        achievements.append("NEW BEST HOUR TODAY!")
            metrics=self._dashboard_cache.get('metrics',{})
            prior=self._dashboard_cache.get('prior_best',(None,0))[1]
            daily=int(metrics.get('daily',0))
            recent_close=any(slot['completed'] and 0 <= (now-slot['end']).total_seconds() <= 120 for slot in slots)
            if (current or recent_close) and self.claim_daily_record(daily,prior,now.date().isoformat()):
                achievements.append("NEW BEST DAILY TOTAL!")
            if achievements:
                self.celebration_banner.setText("★ " + "  ·  ".join(achievements) + " ★")
                QTimer.singleShot(12000, lambda: self.celebration_banner.setText(""))
            self.deliver_record_celebration(achievements)
        benchmark=max((slot['count'] for slot in completed_slots),default=0)
        if current:
            remaining=max(0,benchmark-int(current['count'])+1) if completed_slots else max(0,1-int(current['count']))
            if remaining:
                unit="tyre" if remaining==1 else "tyres"
                text=(f"TEST · {remaining:,} {unit} to beat the best test hour" if test_mode else
                      f"{remaining:,} {unit} to beat today's best hour" if completed_slots else
                      f"{remaining:,} {unit} to set today's first best hour")
            else:
                text="New best hour pace — keep it going!"
        else:
            text="Next shift: build the next best hour"
        self.record_progress.setText(text)
        self.dashboard_record_progress.setText(text)
        # Best sustained flow measured across completed hourly slots, including zero-count hours.
        flow = max((slot['count'] / self._slot_minutes(slot)
                    for slot in completed_slots), default=0.0)
        self.production_flow_best.setText(f"{flow:.2f} tyres per min")
        self.session_lbl.setText(tyre_total_text(best['count'] if best else 0))
        if best:
            if test_mode:
                a = 5 * 3600 + best['start']; b = 5 * 3600 + best['end']
                period_label = f"{int(a//3600):02d}:{int(a%3600//60):02d}–{int(b//3600):02d}:{int(b%3600//60):02d}"
            else:
                period_label = f"{best['start']:%H:%M}–{best['end']:%H:%M}"
            self.best_hour_card.setToolTip(f"Best completed hour: {period_label} Brisbane")
        for prefix, slot in (("best", best), ("lowest", lowest)):
            getattr(self, prefix + "_hour_total").setText(display(slot))
            if slot:
                if test_mode:
                    a = 5 * 3600 + slot['start']
                    b = 5 * 3600 + slot['end']
                    period = f"{int(a//3600):02d}:{int(a%3600//60):02d}–{int(b//3600):02d}:{int(b%3600//60):02d} VIDEO TEST"
                else:
                    period = f"{slot['start']:%H:%M:%S}–{slot['end']:%H:%M:%S} Brisbane"
            else:
                period = "No completed hour yet"
            getattr(self, prefix + "_hour_period").setText(period)
        self.best_hour_types.setText("VIDEO TEST · virtual start 05:00" if test_mode else
                                     "Production day · closes 17:05 Brisbane UTC+10")
        self.lowest_hour_note.setText("Completed empty hours included; current/future excluded")
        self.history_heading.setText("HOURLY HISTORY · VIDEO TEST (05:00 virtual)" if test_mode else
                                     "HOURLY HISTORY · starts 05:00 · cutoff 17:05 Brisbane UTC+10")
        now = brisbane_now()
        active = 0
        for index, slot in enumerate(slots):
            completed = slot['completed']
            current = (slot['start'] <= test_seconds < slot['end']) if test_mode else (slot['start'] <= now < slot['end'])
            colour = "#38D996" if completed else "#42B7FF" if current else "#84929E"
            tag = "✓" if completed else "live" if current else "–"
            self.production_slots[index].setText(f"H{index+1} {tag}\n{slot['count']:,}")
            style = f"color:{colour};font-size:13px;font-weight:700;padding:2px;"
            if self.production_slots[index].styleSheet() != style:
                self.production_slots[index].setStyleSheet(style)
            if test_mode:
                self.production_slots[index].setToolTip("Video playback time, starting at virtual 05:00")
            else:
                self.production_slots[index].setToolTip(
                    f"{slot['start']:%H:%M:%S}–{slot['end']:%H:%M:%S}")
            if index < len(self.dashboard_hour_blocks):
                block=self.dashboard_hour_blocks[index]
                if test_mode:
                    a=5*3600+slot['start'];b=5*3600+slot['end']
                    period=f"{int(a//3600):02d}:{int(a%3600//60):02d}–{int(b//3600):02d}:{int(b%3600//60):02d}"
                else:
                    period=f"{slot['start']:%H:%M}–{slot['end']:%H:%M}"
                amount=f"{slot['count']:,}" if completed or current else "—"
                tile_period=(period[:2]+"–"+("17:05" if index==12 else period[6:8]))
                block.setText(f'<span style="font-size:10px;font-weight:700">{tile_period}</span><br><span style="font-size:16px;font-weight:900">{amount}</span><br><span style="font-size:6px;font-weight:700">{tyre_weight.hourly_epu_line(slot.get("types",{})) if not test_mode and (completed or current) else "EPU —"}</span>')
                if completed or current:
                    below=slot['count']<average
                    on_average=math.isclose(slot['count'],average,rel_tol=0.0,abs_tol=1e-9)
                    pace_colour=("#ff5c68" if below else
                                 "#c5cdd5" if on_average else "#38d996")
                    pace_label=("below" if below else "on" if on_average else "above")
                else:
                    pace_colour="#b5c4ce"
                    pace_label="upcoming"
                tile_bg=("#48262a" if pace_label=="below" else "#252b32" if pace_label=="on" else "#17251f" if pace_label=="above" else "#252d33")
                block.setStyleSheet(f"background:{tile_bg};border:2px solid {pace_colour};border-radius:6px;color:#f7f8fa;font:8px 'Segoe UI';")
                baseline_note=(f" · {slot['count']:,} is {pace_label} the {average:,.1f} tyre average" if completed or current else "")
                block.setToolTip((tyre_weight.hourly_epu_report(slot.get("types",{}))+"\n" if not test_mode and (completed or current) else "")+("VIDEO TEST · class weights unavailable · " if test_mode else "Brisbane · ")+period+(" · live" if current else " · completed" if completed else " · upcoming")+baseline_note)
            if completed or current:
                active = index
        self.production_scroll.ensureWidgetVisible(self.production_slots[active])

    def refresh_weekday_totals(self):
        days=(self._dashboard_cache or {}).get('weekdays',[])
        if not days:return
        self.weekday_heading.setText(f"DAILY TOTALS · THIS WEEK · {days[0]['date']:%d %b}–{days[-1]['date']:%d %b} · BRISBANE")
        for block,day in zip(self.dashboard_day_blocks,days):
            colour="#42b7ff" if day['current'] else "#38d996" if day['completed'] else "#b5c4ce"
            amount="—" if day['future'] else f"{day['count']:,}"
            tag=" · TODAY" if day['current'] else ""
            block.setText(f'<span style="font-size:10px;font-weight:700">{day["date"]:%a · %d %b}{tag}</span><br><span style="font-size:16px;font-weight:900">{amount}</span> <span style="font-size:10px;font-weight:700">tyres</span><br><span style="font-size:10px;font-weight:700">{tyre_weight.weight_note(day) if not day["future"] else "Est. weight —"}</span>')
            block.setStyleSheet(f"background:#252d33;border:1px solid #8a949e;border-radius:6px;color:{colour};font:8px 'Segoe UI';")
            block.setToolTip(tyre_weight.weight_note(day)+f"; {day.get('unknown_weight',0)} source records use passenger 8 kg default.\n{day['date']:%A %d %B %Y} · Brisbane 05:00–17:05 · Production OAK counts only; video/manual test counts excluded")

    def refresh_month_week_totals(self):
        weeks=(self._dashboard_cache or {}).get('month_weeks',[])
        if not weeks:return
        self.month_week_heading.setText(f"WEEKLY TOTALS · {weeks[0]['start']:%B %Y} · BRISBANE")
        for i,block in enumerate(self.dashboard_week_blocks):
            block.setVisible(i<len(weeks))
            if i>=len(weeks):continue
            week=weeks[i];last=week['end']-timedelta(days=1)
            colour="#42b7ff" if week['current'] else "#38d996" if week['completed'] else "#b5c4ce"
            amount="—" if week['future'] else f"{week['count']:,}"
            tag=" · LIVE" if week['current'] else ""
            block.setText(f'<span style="font-size:10px;font-weight:700">WEEK {i+1} · {week["start"]:%d}–{last:%d %b}{tag}</span><br><span style="font-size:16px;font-weight:900">{amount}</span> <span style="font-size:10px;font-weight:700">tyres</span><br><span style="font-size:10px;font-weight:700">{tyre_weight.weight_note(week) if not week["future"] else "Est. weight —"}</span>')
            block.setStyleSheet(f"background:#252d33;border:1px solid #8a949e;border-radius:6px;color:{colour};font:8px 'Segoe UI';")
            block.setToolTip(tyre_weight.weight_note(week)+f"; {week.get('unknown_weight',0)} source records use passenger 8 kg default.\n{week['start']:%d %b}–{last:%d %b %Y} · Monday–Sunday week clipped to this month. Original OAK production counts, weekdays 05:00–17:05 only. Replay/test counts and review adjustments excluded.")

    def update_production_forecast(self):
        worker = self.worker
        test_mode = worker is not None and (worker.source_kind == "video" or worker.manual_test)
        from monthly_forecast import forecast_text,set_projection_card
        projections=(self._dashboard_cache or {}).get('production_projections',{})
        for period,title in [('day','TODAY'),('week','THIS WEEK'),('month','THIS MONTH')]:
            data=projections.get(period)
            value=(f"{data['projected_tyres']:,} tyres\n{data['projected_tonnes']:,.1f} tonnes" if data and data['ready'] else "— tyres\n— tonnes")
            label=self.projection_labels[period]
            set_projection_card(label,title,value,test_mode)
            label.setToolTip(forecast_text(data,test_mode)+"\nBrisbane weekdays 05:00–17:05. Estimate, not guaranteed output.")

    def refit_projection_cards(self):
        self._projection_refit_pending=False
        if self.closing:return
        # Resize events can precede the child scroll viewport's final geometry.
        height=self.stats_scroll.viewport().height()
        if (height>=780)!=self._dashboard_expanded or (height<610)!=self._dashboard_tight:
            self.apply_dashboard_density()
            return
        self.update_production_forecast()

    def load_web_connection(self):
        if not self._confirm_admin_pin("configure web sharing"):return
        path,_=QFileDialog.getOpenFileName(self,"Load TyreTrack web connection", "", "Connection file (*.json)")
        if not path:return
        try:
            self._web_publisher.import_file(path)
            self.web_enabled.setChecked(False)
            self.web_image_enabled.setChecked(False)
            self.web_status.setText(self._web_publisher.status)
        except Exception as exc:QMessageBox.warning(self,"Web dashboard",str(exc))

    def toggle_web_sharing(self,enabled):
        try:self._web_publisher.enable(enabled)
        except Exception as exc:
            self.web_enabled.blockSignals(True);self.web_enabled.setChecked(False);self.web_enabled.blockSignals(False)
            QMessageBox.warning(self,"Web dashboard",str(exc))
        self.web_status.setText(self._web_publisher.status)

    def toggle_web_snapshot(self,enabled):
        if not self._web_publisher.config:
            self.web_image_enabled.blockSignals(True);self.web_image_enabled.setChecked(False);self.web_image_enabled.blockSignals(False)
            QMessageBox.warning(self,"Web snapshot","Load your existing web connection file first.");return
        self._web_publisher.config['snapshot_enabled']=bool(enabled)
        self._web_publisher.save()
        self._web_image_publisher.status='Waiting for next dashboard capture' if enabled else 'Dashboard snapshot sharing off'
        self.web_image_status.setText(self._web_image_publisher.status)

    def publish_dashboard_image(self,full_image):
        if getattr(self,"closing",False) or getattr(self,"offline_testing",False):return
        worker=self.worker
        if worker is not None and (worker.source_kind=="video" or worker.manual_test):return
        config=self._web_publisher.config
        if not config or not config['enabled'] or not config.get('snapshot_enabled'):return
        from web_dashboard import operator_image
        # Capture only the visible production dashboard; admin tabs and controls stay excluded.
        # Share both camera previews in the operator still. The hidden legacy
        # class-summary widget and admin/control area are intentionally omitted.
        safe_widgets=[self.camera_views,self.fod_badge,self.stats_scroll.viewport(),self.hourly_strip,self.weekday_strip]
        rectangles=[]
        for widget in safe_widgets:
            if widget.isVisible():
                rect=widget.rect().translated(widget.mapTo(self,QPoint(0,0))).intersected(self.rect())
                if not rect.isEmpty():rectangles.append(rect)
        if not rectangles:return
        image=operator_image(full_image,rectangles)
        self._web_image_publisher.request(image,datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z'))

    def publish_web_statistics(self):
        publisher=getattr(self,"_web_publisher",None)
        if not publisher or not publisher.config or not publisher.config['enabled']:return
        if time.monotonic()-getattr(self,"_dashboard_cache_received",-1e9)>30:return
        live=getattr(self,"_live_totals",None)
        if not live or time.monotonic()-live.get('ready_mono',-1e9)>15:return
        worker=self.worker
        testing=bool(worker is not None and (worker.source_kind=="video" or worker.manual_test))
        source=getattr(worker,"oak_source",None)
        connected=bool(source is not None and time.monotonic()-getattr(source,"preview_last_received",-1e9)<10)
        from web_dashboard import build_snapshot
        cache=dict(self._dashboard_cache or {})
        cache["public_health"]=getattr(self,"_public_health",None)
        payload=build_snapshot(live,cache,brisbane_now(),connected,getattr(self,"production_target",0),testing)
        publisher.request(payload)

    def request_live_totals(self):
        if getattr(self,"closing",False):return
        if not hasattr(self,"_live_loader"):
            from background_export import CoalescedExport
            from live_totals import snapshot
            self._live_loader=CoalescedExport(
                lambda:self.live_totals_ready.emit(snapshot(DB,OAK_NAME,brisbane_now())),
                lambda exc:log(f"Live counter refresh failed: {exc}"))
        self._live_loader.request()

    def live_totals_received(self,data):
        if getattr(self,"closing",False):return
        self._live_totals=data
        self.publish_web_statistics()
        self.gui_timing('live_totals_read',data.get('read_ms',0))
        self.gui_timing('live_totals_delivery',max(0,(time.monotonic()-data.get('ready_mono',time.monotonic()))*1000))
        self.apply_live_totals()

    def apply_live_totals(self):
        self.update_production_forecast()
        worker=self.worker
        if worker is not None and (worker.source_kind=="video" or worker.manual_test):return
        data=getattr(self,"_live_totals",None);now=brisbane_now()
        if not data or data['day']!=now.date().isoformat() or data['hour']!=now.hour:return
        value = tyre_total_text(data['daily'])
        if self.day_lbl.text() != value: self.day_lbl.setText(value)
        value = tyre_total_text(data['current_hour'])
        if self.hour_lbl.text() != value: self.hour_lbl.setText(value)
        dates = data.get('all_time_dates')
        date_text = "No production dates recorded"
        if dates:
            first, last = (datetime.fromisoformat(day).strftime("%d %b %Y") for day in dates)
            date_text = f"{first} – {last} (Brisbane)"
        if self.alltime_dates_lbl.text() != date_text:
            self.alltime_dates_lbl.setText(date_text)
        value = tyre_total_text(data['all_time'])
        if self.total_lbl.text() != value: self.total_lbl.setText(value)
        value = tyre_total_text(data.get('out_of_shift_today', 0))
        if self.out_of_shift_lbl.text() != value: self.out_of_shift_lbl.setText(value)
        self.refresh_weight_totals(data['types'])

    def request_dashboard_data(self):
        now_mono=time.monotonic()
        if hasattr(self,"_dashboard_loader"):
            with self._dashboard_loader.lock:
                if self._dashboard_loader.running:return
            if now_mono-getattr(self,"_last_statistics_request",0)<5:return
        self._last_statistics_request=now_mono
        if not hasattr(self, "_dashboard_loader"):
            from background_export import CoalescedExport
            def collect():
                started = time.monotonic()
                metrics = production_snapshot()
                now = brisbane_now()
                with sqlite3.connect(DB,timeout=15) as con:
                    types = con.execute("SELECT tyre_type,COUNT(*) FROM counts WHERE source=? AND metric_utc>=? AND metric_utc<? GROUP BY tyre_type",
                        (OAK_NAME,metrics['day_start'].timestamp(),min(now,metrics['day_end']).timestamp())).fetchall()
                    hourly = hourly_snapshot(con, source=OAK_NAME)
                    from weekly_dashboard import weekday_snapshot,month_week_snapshot
                    weekdays = weekday_snapshot(con, source=OAK_NAME, now=now)
                    month_weeks=month_week_snapshot(con,source=OAK_NAME,now=now)
                    from monthly_forecast import all_snapshots
                    if time.monotonic()-getattr(self, '_month_collected', 0)>60 or not hasattr(self, '_month_data'):
                        self._month_data=all_snapshots(con,OAK_NAME,now)
                        self._month_collected=time.monotonic()
                    production_projections=self._month_data
                    monthly_forecast=production_projections['month']
                    from production_support import activity_bins,read_observations
                    from management_reports import read_events
                    if time.monotonic()-getattr(self,'_activity_collected',0)>60 or not hasattr(self,'_activity_data') or getattr(self,'_activity_day',None)!=now.date():
                        begin=now.replace(hour=5,minute=0,second=0,microsecond=0)
                        end=min(now,now.replace(hour=17,minute=5,second=0,microsecond=0))
                        self._activity_data=activity_bins(read_events(con,OAK_NAME,begin,end),begin,end,read_observations(DATA/'system_health',begin,end)) if end>begin and now.weekday()<5 else []
                        self._activity_collected=time.monotonic()
                        self._activity_day=now.date()
                    activity=self._activity_data
                best = best_daily_record()
                day_key=now.date().isoformat()
                if getattr(self,"_prior_best_date",None)!=day_key:
                    self._prior_best_value=best_daily_record(now.replace(hour=0,minute=0,second=0,microsecond=0))
                    self._prior_best_date=day_key
                prior_best=self._prior_best_value
                self.dashboard_ready.emit(dict(metrics=metrics, types=types, hourly=hourly,
                    best=best, prior_best=prior_best, weekdays=weekdays, month_weeks=month_weeks, monthly_forecast=monthly_forecast, production_projections=production_projections, activity=activity, collect_ms=(time.monotonic()-started)*1000))
            self._dashboard_loader = CoalescedExport(collect,
                lambda exc: log(f"Dashboard background refresh failed: {exc}"))
        self._dashboard_loader.request()

    def dashboard_data_ready(self, data):
        if getattr(self, "closing", False): return
        self._dashboard_cache = data
        self.update_production_forecast()
        self._dashboard_cache_received=time.monotonic()
        self.gui_timing("dashboard_collect_background", data['collect_ms'])
        started = time.monotonic()
        self.refresh_counts(use_cached=True)
        self.gui_timing("dashboard_apply", (time.monotonic()-started)*1000)

    def refresh_counts(self, use_cached=False):
        if not use_cached:
            self.request_live_totals()
            self.request_dashboard_data()
        worker = self.worker
        test_mode = bool(worker is not None and (worker.source_kind == "video" or worker.manual_test))
        self.alltime_metric_card.setVisible(not test_mode)
        self.out_of_shift_metric_card.setVisible(not test_mode)
        if test_mode:
            elapsed = (worker.processing_frame / max(1.0,worker.video_fps) if worker.source_kind=="video"
                       else time.monotonic()-worker.session_started_monotonic)
            events = sorted(self.test_events)
            hour_index = min(12, int(elapsed // 3600))
            this_hour = sum(hour_index*3600 <= t < min((hour_index+1)*3600, 43500) for t in events)
            last_five = sum(max(0, elapsed-300) <= t <= elapsed for t in events)
            gaps = [b-a for a,b in zip(events,events[1:]) if b-a >= 600]
            trailing = max(0, elapsed-events[-1]) if events else 0
            if trailing >= 600:
                gaps.append(trailing)
            types = worker.session_type_counts
            # Worker commits before emitting the counted signal, so session totals agree.
            self.hour_lbl.setText(tyre_total_text(this_hour))
            self.day_lbl.setText(tyre_total_text(len(events)))
            completed = [sum(i*3600 <= t < min((i+1)*3600,43500) for t in events)
                         for i in range(13) if elapsed >= min((i+1)*3600,43500)]
            # Best-hour count is refreshed from completed slots below.
            test_starts = [a + 600 for a,b in zip(events, events[1:]) if b-a >= 600]
            if events and trailing >= 600:
                test_starts.append(events[-1] + 600)
            test_stamp = str(timedelta(seconds=int(test_starts[-1]))) if test_starts else "None"
            self.no_count_lbl.setText(f"{len(gaps)} · TEST {test_stamp}")
            self.no_count_lbl.setToolTip("Video elapsed time when the 10-minute threshold was reached")
            self.set_flow_rate(last_five / max(1/60, min(300, max(elapsed,1))) * 60)
            self.gap_lbl.setText(f"{sum(gaps)/60:.0f} min")
            self.production_status_lbl.setText("TEST · NO COUNT" if elapsed >= 600 and (trailing >= 600 or not events) else "OAK MANUAL TEST" if worker.manual_test else "TEST MODE")
            self.all_time_lbl.setText("TEST SESSION  " + str(len(events)))
            self.passenger_lbl.setText(str(types.get("passenger",0)))
            self.suv_lbl.setText(str(types.get("4x4",0)))
            self.refresh_weight_totals(types,test_mode=True)
            self.refresh_production_hours(test_mode=True,test_seconds=elapsed)
        else:
            if self._dashboard_cache is None: return
            metrics = self._dashboard_cache['metrics']
            self.hour_lbl.setText(tyre_total_text(metrics["current_hour"]))
            self.day_lbl.setText(tyre_total_text(metrics["daily"]))
            self.total_lbl.setText(tyre_total_text(metrics["all_time"]))
            # Best-hour count is refreshed from completed slots below.
            stamps = metrics["alert_times"]
            latest = stamps[-1].strftime("%d %b %H:%M:%S") if stamps else "None today"
            self.no_count_lbl.setText(f"{metrics['no_count_incidents']} · {latest}")
            self.no_count_lbl.setToolTip("Brisbane alert threshold times (10 min without counts):\n" +
                                         "\n".join(t.strftime("%Y-%m-%d %H:%M:%S") for t in stamps))
            self.set_flow_rate(metrics['flow_per_minute'])
            self.gap_lbl.setText(f"{metrics['no_flow_minutes']:.0f} min")
            self.production_status_lbl.setText(metrics["no_count_status"])
            self.all_time_lbl.setText("ALL TIME  " + str(metrics["all_time"]))
            types = self._dashboard_cache['types']
            class_totals = {"passenger":0,"4x4":0,"standard_suv":0,"heavy_4x4":0,"truck":0}
            for name,n in types:
                key=tyre_class_name(name)
                if key in class_totals:
                    class_totals[key]+=n
            self.passenger_lbl.setText(str(class_totals['passenger']))
            self.suv_lbl.setText(str(class_totals['4x4']))
            self.refresh_weight_totals(types)
            self.refresh_production_hours()
        self.apply_live_totals()
        self.refresh_weekday_totals()
        self.refresh_month_week_totals()
        best_date, best_count = self._dashboard_cache['best'] if self._dashboard_cache else (None, 0)
        self.best_daily_lbl.setText(f"{best_count:,} tyres")
        self.best_daily_lbl.setToolTip(f"Best production day: {best_date or 'No OAK counts yet'} · 05:00–17:05 Brisbane; includes today")
        self.gap_lbl.setStyleSheet("color:#FF5C68;font-size:22px;font-weight:900;")
        self.no_count_lbl.setStyleSheet("color:#a1b8cf;font-size:12px;font-weight:700;")
        alert = "NO COUNT" in self.production_status_lbl.text()
        self.production_status_lbl.setStyleSheet(
            "color:#FF5C68;font-size:11px;font-weight:700;" if alert else "color:#88b5cd;font-size:11px;font-weight:700;")
        if getattr(self, "_last_dashboard_snapshot", 0) + 300 < time.monotonic():
            self._last_dashboard_snapshot = time.monotonic()
            if not hasattr(self,"_snapshot_writer"):
                from preview_output import SnapshotWriter
                self._snapshot_writer=SnapshotWriter(DASHBOARD_SNAPSHOT,lambda exc:log("Dashboard PNG failed: "+str(exc)))
            captured=self.grab().toImage()
            self._snapshot_writer.request(captured)
            self.publish_dashboard_image(captured)

    def refresh_weight_totals(self, types, test_mode=False):
        values=tyre_weight.totals(types,default_passenger=True)
        for key,label in (("passenger",self.passenger_lbl),("standard_suv",self.suv_lbl),("heavy_4x4",self.truck_lbl)):
            label.setText(f"{values['counts'].get(key,0):,}")
            self.weight_labels[key].setText(f"{values['weights'].get(key,0):,} kg")
            if hasattr(self,"left_class_count_labels"):
                self.left_class_count_labels[key].setText(f"{values['counts'].get(key,0):,} tyres")
                self.left_class_weight_labels[key].setText(f"{values['weights'].get(key,0):,} kg")
        legacy=sum(values['counts'].get(k,0) for k in ('4x4','truck'))
        prefix="TEST ESTIMATED WEIGHT" if test_mode else "ESTIMATED WEIGHT"
        self.total_weight_lbl.setText(f"{prefix}: {values['total_kg']:,} kg · {values['total_epu']:,} EPU"+(f' · {legacy:,} legacy' if legacy else ''))
        self.total_weight_lbl.setToolTip(f"{'Test session' if test_mode else 'Today’s production'}: {values['total_count']:,} counted tyres. Size trial: Passenger 8 kg/1 EPU; Standard SUV 12 kg/1.5 EPU; Heavy 4x4 16 kg/2 EPU. Legacy combined SUV/4x4 and full-size truck records remain separate and unchanged. Weight is an estimate. {values['unknown']:,} unclassified source records use passenger 8 kg / 1 EPU for weight and EPU. Legacy counts are included in total weight, not silently relabelled into the new classes.")

    def set_flow_rate(self, rate):
        text = f"{rate:.1f}"
        for label in (self.flow_lbl,getattr(self,"dashboard_flow_lbl",None)):
            if label is not None and label.text()!=text:label.setText(text)
        low = rate < 5
        if low != getattr(self, "_low_flow", None):
            self._low_flow = low
            # Keep the compact operator flow value on the application's
            # normal palette when production is at/above threshold. Only
            # apply an override for low flow so the card's inherited style
            # remains intact when the warning clears.
            if self.flow_lbl is not None:
                self.flow_lbl.setStyleSheet("color:#FF5C68;font:900 30px 'Consolas';" if low else "")
            dashboard_flow_lbl=getattr(self,"dashboard_flow_lbl",None)
            if dashboard_flow_lbl is not None:
                dashboard_flow_lbl.setStyleSheet("color:#FF5C68;font:900 30px 'Consolas';" if low else "color:#38d996;font:900 30px 'Consolas';")
            self.flow_lbl.setToolTip("Low flow: below 5 tyres per minute" if low else "Flow: tyres per minute")
            if getattr(self,"dashboard_flow_lbl",None) is not None:
                self.dashboard_flow_lbl.setToolTip("Low flow: below 5 tyres per minute" if low else "Live production rate from the recent five-minute window")

    def reset_session(self):
        if (
            self.worker is not None
            and self.worker.isRunning()
        ):
            QMessageBox.information(
                self,
                "Stop counting first",
                "Stop the current run before "
                "resetting its total.",
            )
            return

        if self.session:
            answer = QMessageBox.question(
                self,
                "Reset session total",
                "Clear the session total on this "
                "screen? Saved records remain.",
            )
            if answer != QMessageBox.Yes:
                return

        self.session = 0
        self.test_events = []
        if self.worker is not None:
            self.worker.session_count = 0
            self.worker.session_type_counts = {"passenger": 0, "4x4": 0, "standard_suv": 0, "heavy_4x4": 0, "truck": 0, "unknown": 0}
            self.worker.counted_ids.clear()
        self.refresh_counts()

    def export_results(self):
        try:
            suggested = (
                f"TyreTrack_"
                f"{datetime.now().date().isoformat()}.csv"
            )
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Export TyreTrack Results",
                suggested,
                "CSV Files (*.csv)",
            )
            if not path:
                return

            if not path.lower().endswith(".csv"):
                path += ".csv"

            report = export_daily_csv()
            if Path(report).resolve() != Path(path).resolve():
                shutil.copy2(str(report), path)
            QMessageBox.information(
                self,
                "Export Complete",
                f"Results exported to:\n{path}",
            )
        except Exception as exc:
            log(
                "Manual export failed:\n"
                + traceback.format_exc()
            )
            QMessageBox.critical(
                self,
                "Export Failed",
                str(exc),
            )

    def open_training_recordings(self):
        try:
            folder=DATA/'oak_training';folder.mkdir(parents=True,exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):raise OSError('Folder could not be opened')
        except Exception as exc:
            QMessageBox.warning(self,'Automatic training recordings',str(exc))

    def open_oak_recordings(self):
        try:
            os.startfile(
                str(OAK_RECORDINGS)
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                "OAK recordings",
                f"Cannot open folder: {exc}\n\n"
                f"{OAK_RECORDINGS}",
            )

    def mouse_line_changed(
        self, ratio, angle, length
    ):
        sliders = (
            self.line_pos,
            self.line_angle,
            self.line_length,
        )

        for slider in sliders:
            slider.blockSignals(True)

        self.line_pos.setValue(
            round(ratio * 100)
        )
        self.line_angle.setValue(angle)
        self.line_length.setValue(
            round(length * 100)
        )

        for slider in sliders:
            slider.blockSignals(False)

        self.line_changed()

    def line_changed(self):
        ratio = self.line_pos.value() / 100.0
        angle = self.line_angle.value()
        length = self.line_length.value() / 100.0

        self.line_pos_lbl.setText(
            f"Position: {self.line_pos.value()}%"
        )
        self.line_angle_lbl.setText(
            f"Angle: {angle:+d}°"
        )
        self.line_length_lbl.setText(
            f"Length: {self.line_length.value()}%"
        )

        if self.worker is not None and self.worker.isRunning():
            self.worker.pending_line_ratio = ratio
        self.video.line_ratio = ratio
        self.video.line_angle = angle
        self.video.line_length = length
        self.video.update()

        set_state("line_ratio", ratio)
        set_state("line_angle", angle)
        set_state("line_length", length)

    def reset_line(self):
        if (
            self.worker is not None
            and self.worker.isRunning()
        ):
            return

        self.line_pos.setValue(59)
        self.line_angle.setValue(0)
        self.line_length.setValue(100)
        self.line_changed()

    def open_backup_folder(self):
        if not self._confirm_admin_pin("open private backups"):return
        from PyQt5.QtGui import QDesktopServices
        from PyQt5.QtCore import QUrl
        folder=DATA/"backups";folder.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def update_system_support(self):
        if getattr(self,"closing",False):return
        from production_support import SupportService
        if not hasattr(self,"_support"):
            self._support=SupportService(DB,PRIVATE_CONFIG_DIR,DATA)
        worker=self.worker;now=time.monotonic()
        testing=bool(getattr(self,"offline_testing",False) or (worker and (worker.source_kind!="oak" or worker.manual_test)))
        source=getattr(worker,"oak_source",None) if worker else None
        running=bool(worker and worker.isRunning() and source is not None)
        preview_at=getattr(source,"live_frame_at",None)
        ai_at=getattr(source,"latest_frame_at",None)
        preview_age=max(0,now-preview_at) if preview_at else None
        ai_age=max(0,now-ai_at) if ai_at else None
        camera='online' if running and preview_age is not None and preview_age<3 else 'stale'
        recorder=getattr(source,"recorder",None)
        recording=('off' if not RECORD_OAK_VIDEO else 'worker active' if running and recorder and recorder.is_alive() else 'check')
        if AUTO_TRAINING_RECORDING and running:
            recording='auto '+getattr(source,'training_recording_status','waiting')
        stamp=brisbane_now()
        sample=dict(at=stamp.isoformat(),testing=testing,camera=camera,preview_age=preview_age,ai_age=ai_age,recording=recording,frames=getattr(worker,'processing_frame',0))
        self._support.request(sample)
        result=self._support.snapshot()
        age=lambda v:'—' if v is None else f'{max(0,v):.1f}s'
        if result.get('processing_fps') is not None and not testing:text_fps=f" · Processing {result['processing_fps']:.1f} FPS"
        else:text_fps=''
        disk=result.get('free_gb')
        cpu=result.get('app_cpu')
        text=("TEST · Health history paused" if testing else f"CAMERA {camera.upper()} · Preview {age(preview_age)} · AI result {age(ai_age)} · Recording {recording}")
        text+=text_fps
        text+=f"\nApp CPU {cpu:.0f}%" if cpu is not None else ""
        if disk is not None:text+=f" · Disk free {disk:.1f} GB"+(' · LOW SPACE' if disk<10 else '')
        warning=not testing and (camera!='online' or ai_age is None or ai_age>3 or recording=='check' or 'paused:' in recording or (disk is not None and disk<10))
        self._public_health=None if testing else dict(at=stamp.isoformat(),camera=camera,preview_age=preview_age,ai_age=ai_age,recording=recording,processing_fps=result.get('processing_fps'),app_cpu=cpu,free_gb=disk)
        self.system_health_label.setText(text)
        self.system_health_label.setStyleSheet("color:"+('#ffbe66' if warning else '#9be8dd')+";font:700 12px 'Segoe UI';")
        self.system_health_label.setToolTip("App CPU is TyreTrack process usage normalized across logical cores, not whole-PC CPU. Ages refer to received data; they do not verify detection accuracy. Recording worker active does not verify saved packets or completed files.")
        backup_text="PRIVATE LOCAL BACKUP · "+result.get('backup','Pending')
        if result.get('last_backup'):backup_text+=' · Last successful: '+result['last_backup']
        if result.get('error'):backup_text+=" · "+result['error']
        self.backup_status.setText(backup_text)
        colours={'activity / camera issue':'#b53c48','activity':'#168c70','no counts observed':'#ad792b','camera issue':'#b53c48','unobserved':'#354052'}
        slots=(self._dashboard_cache or {}).get('activity',[])
        for label in self.activity_blocks:
            label.setStyleSheet("background:#354052;color:white;font:700 11px 'Segoe UI';padding:2px;")
            label.setToolTip('Unobserved or upcoming · no conveyor status inferred')
        for label,slot in zip(self.activity_blocks,slots):
            state=slot['state'];label.setStyleSheet(f"background:{colours[state]};color:white;font:700 11px 'Segoe UI';padding:2px;")
            label.setToolTip(f"{slot['start'][11:16]}–{slot['end'][11:16]} · {state} · {slot['count']:,} tyres. No-count periods do not prove conveyor downtime; see supervisor reports.")

    def tick(self):
        try:self.update_system_support()
        except Exception:log("System support check failed: " + traceback.format_exc())
        for task_name, task in (("Alarm timer", self.alarm_tick),
                                ("Auto-schedule timer", self.schedule_tick)):
            try:
                task()
            except Exception:
                log(task_name + " failed (dashboard remains open):\n" + traceback.format_exc())
        self.refresh_logic_test()
        refresh_started = time.monotonic()
        try:
            self.refresh_counts()
        except Exception:
            log(
                "Count refresh failed:\n"
                + traceback.format_exc()
            )

        self.gui_timing("dashboard_refresh", (time.monotonic()-refresh_started)*1000)
        # Manual OAK and video tests never send live production reports or alerts.
        if self.worker is not None and self.worker.manual_test:
            return
        if self.worker is not None and self.worker.source_kind != "oak":
            return
        if not self.auto_schedule.isChecked() and (self.worker is None or not self.worker.isRunning()):
            return

        email_thread_idle = (
            self.email_thread is None
            or not self.email_thread.is_alive()
        )
        if (
            email_thread_idle
            and time.monotonic()
            >= self.email_retry_at
        ):
            self.email_retry_at = (
                time.monotonic() + 60
            )
            self.email_thread = threading.Thread(
                target=process_scheduled_emails,
                args=(brisbane_now(),),
                daemon=True,
            )
            self.email_thread.start()

    def apply_dashboard_density(self):
        """Use the sample's roomier cards on full displays and compact cards on short screens."""
        if not hasattr(self, "hourly_strip"):
            return
        # Keep the five dated weekday cards readable at CI/site widths while
        # releasing those width hints on smaller laptop displays.
        wide_layout=self.width()>=1280
        self.stats_scroll.setMinimumWidth(716 if wide_layout else 0)
        self.primary_camera_view.setMinimumWidth(350 if wide_layout else 0)
        available_height=self.stats_scroll.viewport().height()
        # Expanded cards require about 750 px plus clearance on Windows.
        # Choose from the real viewport after headers/controls, not window height.
        expanded = available_height >= 780
        tight = available_height < 610
        self._dashboard_expanded=expanded
        self._dashboard_tight=tight
        top_card_height=104 if expanded else 84
        class_row_height=80 if expanded else 64
        total_font_size=48 if expanded else 38
        self.dashboard_top_spacer.setFixedHeight(0)
        self.today_metric_card.setFixedHeight(top_card_height)
        self.alltime_metric_card.setFixedHeight(top_card_height)
        self.class_summary.setFixedHeight(class_row_height)
        self.total_lbl.setStyleSheet(f"color:#f7f8fa;font:900 {total_font_size}px 'Consolas';")
        self.total_weight_lbl.setStyleSheet("color:#dce3ea;font:700 11px 'Segoe UI';")
        self.alltime_dates_lbl.setStyleSheet("color:#dce3ea;font:700 10px 'Segoe UI';")
        self.day_lbl.setStyleSheet(f"color:#f7f8fa;font:900 {total_font_size}px 'Consolas';")
        for key,label,colour in (("passenger",self.passenger_lbl,"#38D996"),
                                 ("standard_suv",self.suv_lbl,"#42B7FF"),
                                 ("heavy_4x4",self.truck_lbl,"#f1f4f7")):
            card=self.weight_labels[key].parentWidget()
            card.setFixedHeight(class_row_height)
            label.setStyleSheet(f"color:{colour};font:900 {36 if expanded else 30}px 'Consolas';")
            self.weight_labels[key].setAlignment(Qt.AlignCenter)
            self.weight_labels[key].setStyleSheet(f"color:{colour};font:700 11px 'Segoe UI';")
        self.hour_lbl.setStyleSheet("color:#38d996;font:900 44px 'Consolas';")
        self.session_lbl.setStyleSheet("color:#42b7ff;font:900 44px 'Consolas';")
        self.best_daily_lbl.setStyleSheet("color:#42b7ff;font:900 40px 'Consolas';")
        self.dashboard_flow_card.setFixedHeight(110 if expanded else 84 if tight else 88)
        for card in (self.current_hour_card,self.best_hour_card,self.best_daily_card):
            card.setFixedHeight(116 if expanded else 96 if tight else 108)
        self.averages_metric_card.setFixedHeight(110 if expanded else 84 if tight else 88)
        compact_laptop = self.height() < 700
        projection_font = "20px" if expanded else "16px"
        projection_padding = "2px"
        for label in self.projection_labels.values():
            label.setFixedHeight(110 if expanded else 84 if tight else 88)
            label.setStyleSheet(
                "color:#f4f7f9;background:#11151a;border:1px solid #9aa6b0;"
                "border-radius:8px;font:900 " + projection_font + " 'Segoe UI';padding:" + projection_padding + ";"
            )
        self.hourly_strip.setFixedHeight(96 if expanded else 76)
        for block in self.dashboard_hour_blocks:
            block.setFixedHeight(72 if expanded else 54)
        self.weekday_strip.setFixedHeight(92 if expanded else 68 if tight else 72)
        for block in self.dashboard_day_blocks:
            block.setFixedHeight(72 if expanded else 48 if tight else 52)
        self.month_week_strip.setFixedHeight(92 if expanded else 68 if tight else 72)
        for block in self.dashboard_week_blocks:
            block.setFixedHeight(72 if expanded else 48 if tight else 52)
        compact_laptop = self.height() < 700
        camera_min_height = 120 if compact_laptop else 150
        camera_max_height = 340 if compact_laptop else 420 if expanded else 380
        self.video.setMinimumHeight(camera_min_height)
        self.video.setMaximumHeight(camera_max_height)
        self.camera2_view.setMinimumHeight(camera_min_height)
        self.camera2_view.setMaximumHeight(camera_max_height)
        self.operator_controls_scroll.setMaximumHeight(80)
        self.counters_panel.layout().setSpacing(10 if expanded else 4 if tight else 5)
        self.test_transport.setFixedHeight(23 if expanded else 20)
        self.fod_badge.setFixedHeight(42 if expanded else 34)
        if hasattr(self,"worker") and hasattr(self,"_dashboard_cache") and not getattr(self,"_projection_refit_pending",False):
            self._projection_refit_pending=True
            QTimer.singleShot(0,self.refit_projection_cards)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.apply_dashboard_density()

    def closeEvent(self, event):
        if not self._confirm_admin_pin("close TyreTrack"):
            event.ignore()
            return
        self.video_test_pending=False
        if getattr(self,"_replay_process",None) is not None and self._replay_process.poll() is None:
            self.stop_video_test()
        self.closing = True
        if hasattr(self,"_support"):self._support.wait(3)
        self.oak_preview_timer.stop()
        secondary=getattr(self,"secondary_camera_worker",None)
        if secondary is not None:
            secondary.requestInterruption()
            if secondary.isRunning():secondary.wait(5000)

        if (
            self.worker is not None
            and self.worker.isRunning()
        ):
            self.worker.stop()

            if not self.worker.wait(15000):
                QMessageBox.warning(
                    self,
                    "Still stopping",
                    "The detector has not finished "
                    "its current frame. Wait, then "
                    "close the app again.",
                )
                if self.worker.source_kind == "oak":
                    self.oak_preview_timer.start()
                self.closing = False
                event.ignore()
                return

        review_recorder=getattr(self,"review_video_recorder",None)
        if review_recorder is not None:
            review_recorder.stop()
            if not review_recorder.join(8):
                QMessageBox.warning(self,"Still stopping","The review video is still finalising. Wait, then close the app again.")
                self.closing=False
                event.ignore()
                return
        live_loader=getattr(self,"_live_loader",None)
        if live_loader is not None:live_loader.wait(3)
        csv_timer=getattr(self,"_csv_flush_timer",None)
        if csv_timer is not None and csv_timer.isActive():
            csv_timer.stop()
            self._csv_exporter.request()
        loader = getattr(self, "_dashboard_loader", None)
        if loader is not None: loader.wait(3)
        exporter = getattr(self, "_csv_exporter", None)
        if exporter is not None and not exporter.wait(3):
            log("CSV export still finishing at close; committed counts remain in SQLite")
        snapshot_writer=getattr(self,"_snapshot_writer",None)
        if snapshot_writer is not None:snapshot_writer.wait(3)
        report_thread=getattr(self,"_management_thread",None)
        if report_thread is not None and report_thread.is_alive():report_thread.join(3)
        # Stop refreshes and drain the reader before closing its store or removing data.
        self.review_dashboard_timer.stop()
        review_reader=getattr(self,"_review_dashboard_thread",None)
        if review_reader is not None and review_reader.is_alive():
            review_reader.join(6)
            if review_reader.is_alive():
                QMessageBox.warning(self,"Still stopping","The review reader is still finishing. Wait, then close the app again.")
                self.closing=False
                event.ignore()
                return
        review_store=getattr(self,"_classification_review_store",None)
        if review_store is not None and not review_store.close():
            QMessageBox.warning(self,"Still stopping","Review records are still being saved. Wait, then close the app again.")
            self.closing=False
            event.ignore()
            return
        self.stop_alarm_sound()
        event.accept()


if __name__ == "__main__":
    if "--replay-test" in sys.argv:
        from offline_replay import main as replay_main
        index=sys.argv.index("--replay-test")
        sys.exit(replay_main(sys.argv[index+1:],default_model=resource_path("tyre_detector.pt")))
    if "--oak-hardware-test" in sys.argv:
        from oak_hardware_test import main as hardware_main
        index=sys.argv.index("--oak-hardware-test")
        sys.exit(hardware_main(sys.argv[index+1:],root=resource_path(".")))
    if "--build-smoke-test" in sys.argv:
        from build_support.smoke_test import run
        output = sys.argv[sys.argv.index("--build-smoke-test") + 1]
        sys.exit(run(sys.modules[__name__], output))

    def _uncaught_exception(exc_type, exc_value, exc_tb):
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log("UNHANDLED APPLICATION ERROR:\n" + details)
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _uncaught_exception
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Hold for the entire GUI lifetime; duplicate startup entries cannot open
    # two OAK workers against the same production database and camera.
    instance_lock = QLockFile(str(DATA / "production_instance.lock"))
    instance_lock.setStaleLockTime(0)
    if not instance_lock.tryLock(0):
        log("TyreTrack startup skipped: production application is already running or its lock is unavailable")
        sys.exit(0)
    window = Main()
    window.show()

    sys.exit(app.exec_())
