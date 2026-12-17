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
    QToolTip,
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
                self.overlap_events.tick(detections,self.processing_frame,auto_active)
                if auto_active:
                    if self.overlap_background is None:
                        from overlap_auto import Background
                        self.overlap_background=Background(resource_path('overlap_v8/best.onnx'),self.review_status.emit)
                    result=self.overlap_background.poll()
                    if result is not None:
                        boxes,meta=result
                        if 0<=self.processing_frame-meta['frame']<=15:self.overlap_events.observe(boxes,meta)
                    self.overlap_background.submit(dict(image=audit_frame.copy(),tracks=[list(d) for d in detections],
                        frame=self.processing_frame,stamp=brisbane_now().isoformat(),enabled=True,source=source_name,
                        sequence=frame_sequence,recording=getattr(source,'recording_path',None)))
                elif self.overlap_background is not None:
                    self.overlap_background.close();self.overlap_background=None

                self.overlap_review.observe(detections,self.processing_frame,brisbane_now().isoformat(),
                    audit_frame,frame_sequence,getattr(source,'recording_path',None),self.confidence,self.counting_enabled)

                # Retire stale positions after 90 processed frames, not wall time.
                # Keep counted IDs for the entire session to prevent repeat counts.
                for track_id, seen in list(self.last_seen_frame.items()):
                    if self.processing_frame-seen > 90:
                        for index in (0,):
                            self.previous_side.pop((index,track_id), None)
                            self.previous_x.pop((index,track_id), None)
                            self.previous_observation_frame.pop((index,track_id), None)
                        self.confirmed_ids.discard(track_id)
                        self.last_seen_frame.pop(track_id, None)
                        self.save_pending_comparison(track_id)
                        self.observe_size_decisions.pop(track_id,None)
                        if self.oak_size_model is not None:self.oak_size_model.forget(track_id)
                        self.belt_assist.forget(track_id)
                        self.size_classifier.forget(track_id)

                if self.show_belt_edges and self.belt_assist.settings.valid():
                    for index in (0,1):
                        start=self.belt_assist.edges(0,width,height)[index]
                        end=self.belt_assist.edges(height,width,height)[index]
                        cv2.line(frame,(round(start),0),(round(end),height-1),(255,255,0),2)
                    cv2.putText(frame,'BELT EDGES / ASSUMED CALIBRATION',(8,20),cv2.FONT_HERSHEY_SIMPLEX,.45,(255,255,0),1)
                self.draw_foreign_region(frame)
                if self.source_kind == "oak":
                    # One immutable snapshot, including the frame
                    # sequence used for inference. An empty result
                    # clears boxes from earlier detections.
                    with self.overlay_lock:
                        self.oak_overlay = (
                            source.last_read_frame_at,
                            frame_sequence,
                            (width, height),
                            tuple(detections),
                            frame.copy(),
                            result,
                        )
                else:
                    if self.overlay_mode == "Bounding Boxes":
                        draw_detections(frame, detections)
                    draw_line_and_total(
                        frame,
                        self.line_ratio,
                        self.line_angle,
                        self.line_length,
                        self.session_count,
                    )
                    if self.review_writer is not None:
                        self.review_writer.write(frame)

                    self.frame_ready.emit(
                        (frame.copy(), time.monotonic())
                    )

                if self.source_kind == "oak":
                    elapsed = time.monotonic() - perf_since
                    if elapsed >= 10:
                        log(
                            "PERF OAK processing: "
                            f"fps={perf_frames / elapsed:.1f}, "
                            "track_avg_ms="
                            f"{1000 * perf_track_seconds / max(1, perf_frames):.0f}"
                        )
                        perf_since = time.monotonic()
                        perf_frames = 0
                        perf_track_seconds = 0.0

            self.status.emit("STOPPED")

        except Exception as exc:
            log(
                "Counter worker failed:\n"
                + traceback.format_exc()
            )
            self.status.emit(f"ERROR: {exc}")

        finally:
            try:self.finish_size_counts(force=True)
            except Exception as exc:
                log("Size count finalisation failed: "+str(exc))
                self.status.emit("ERROR: size count finalisation failed: "+str(exc))
            self.overlap_events.cancel()
            if self.overlap_background is not None:self.overlap_background.close()
            self.overlap_review.finish()
            for track_id in list(self.pending_comparisons):self.save_pending_comparison(track_id)
            if self.candidate_trial is not None:self.candidate_trial.close()
            self.audit.close()
            if self.review_writer is not None:
                try:
                    self.review_writer.release()

                    if self.review_path is not None:
                        log(
                            "Review video saved: "
                            + str(self.review_path)
                        )

                except Exception:
                    log(
                        "Review video close failed:\\n"
                        + traceback.format_exc()
                    )

                self.review_writer = None

            if source is not None:
                try:
                    source.release()
                except Exception:
                    log(
                        "Source release failed:\n"
                        + traceback.format_exc()
                    )
            self.finished_clean.emit()


def tyre_total_text(value):
    """Visible units without making long totals overflow their cards."""
    return f'{int(value):,} <span style="font-family:Segoe UI;font-size:20px;font-weight:600;">tyres</span>'


class PeriodWeightLabel(QLabel):
    """Fit full period/count/weight text to the actual styled Windows rectangle."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self._period_template=self.text();self._period_fitting=False
    def setText(self,text):
        self._period_template=text;self._fit_period()
    def setStyleSheet(self,style):
        # Qt repolishes even an identical stylesheet and emits change events.
        if style!=self.styleSheet():super().setStyleSheet(style)
    def resizeEvent(self,event):
        super().resizeEvent(event);self._fit_period()
    def showEvent(self,event):
        super().showEvent(event);self._fit_period()
    def changeEvent(self,event):
        super().changeEvent(event)
        if hasattr(self,'_period_template'):self._fit_period()
    def _fit_period(self):
        if getattr(self,'_period_fitting',False):return
        import re
        from PyQt5.QtGui import QTextDocument
        original=getattr(self,'_period_template','')
        if 'font-size:' not in original:
            super().setText(original);return
        self._period_fitting=True
        try:
            self.ensurePolished();area=self.contentsRect();width=max(1,area.width()-4);height=max(1,area.height()-4)
            fit_key=(original,width,height,self.font().toString(),self.styleSheet(),
                     self.logicalDpiX(),self.logicalDpiY(),self.devicePixelRatioF())
            if fit_key==getattr(self,'_period_fit_key',None):return
            for scale in (1.,.95,.9,.85,.8,.75,.7,.65,.6):
                text=re.sub(r'font-size:(\d+)px',lambda m:'font-size:'+str(max(6,round(int(m[1])*scale)))+'px',original)
                text='<div style="font-family:Segoe UI;font-size:'+str(max(6,round(10*scale)))+'px;font-weight:700"><nobr>'+text.replace('<br>','</nobr><br><nobr>')+'</nobr></div>'
                doc=QTextDocument();doc.documentLayout().setPaintDevice(self);doc.setDocumentMargin(0);doc.setDefaultFont(self.font());doc.setHtml(text);doc.setTextWidth(width)
                if doc.size().height()<=height and doc.idealWidth()<=width:break
            if self.text()!=text:super().setText(text)
            self._period_fit_key=fit_key
        finally:self._period_fitting=False


class ScrollingRecordLabel(QLabel):
    """Compatibility name; stationary text with no animation timer."""
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(58)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.setMinimumWidth(0)

    def setText(self, text):
        if text == self.text(): return
        super().setText(text)
        self.setToolTip(text)
        self.setAccessibleName(text)


class VideoLabel(QLabel):
    line_dragged = pyqtSignal(float, int, float)
    bounds_dragged = pyqtSignal(float,float)
    span_dragged = pyqtSignal(float,float)
    fullscreen_requested = pyqtSignal()

    def __init__(self):
        super().__init__("CONNECTING TO OAK-D S2…")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 240)
        self.setStyleSheet(
            "background:#05080d;color:#718096;"
            "border:1px solid #263241;"
            "border-radius:12px;font-size:18px;"
        )

        self._pix = None
        self.line_ratio = 0.59
        self.line_angle = 0
        self.line_length = 1.0
        self.editable = True
        self.bounds_editable=False
        self.top_ratio=.22;self.bottom_ratio=.78
        self.left_ratio=0.;self.right_ratio=1.
        self.count_mode="zigzag";self.belt_direction="Bottom to Top"
        self.drag_mode = None
        self.setCursor(Qt.CrossCursor)

    @staticmethod
    def prepare_frame(frame):
        # Qt supports BGR888 in the pinned Qt 5.15 runtime: no OpenCV RGB conversion.
        height, width = frame.shape[:2]
        image = QImage(frame.data, width, height, frame.strides[0], QImage.Format_BGR888).copy()
        return QPixmap.fromImage(image)

    def set_frame(self, frame):
        self.set_prepared_frame(self.prepare_frame(frame))

    def set_prepared_frame(self, pixmap, redraw=True):
        # QPixmap uses implicit sharing; both views reference the same native-size frame.
        self._pix = pixmap
        if self.text(): self.setText("")
        if redraw: self._redraw()

    def resizeEvent(self, event):
        self._redraw()
        super().resizeEvent(event)

    def _redraw(self):
        # Paint scaling does not change QLabel's pixmap/size hint or trigger layout work.
        self.update()

    def image_geometry(self):
        if self._pix is None:
            return None

        scale = min(
            self.width() / self._pix.width(),
            self.height() / self._pix.height(),
        )
        width = self._pix.width() * scale
        height = self._pix.height() * scale

        return (
            (self.width() - width) / 2,
            (self.height() - height) / 2,
            width,
            height,
            scale,
        )

    def line_points(self):
        geometry = self.image_geometry()
        if geometry is None:
            return None

        ox, oy, _, _, scale = geometry
        left, right, line_y, slope = segment_bounds(
            self._pix.width(),
            self._pix.height(),
            self.line_ratio,
            self.line_angle,
            self.line_length,
        )
        centre_x = (self._pix.width() - 1) / 2

        return (
            ox + left * scale,
            oy + (
                line_y + slope * (left - centre_x)
            ) * scale,
            ox + right * scale,
            oy + (
                line_y + slope * (right - centre_x)
            ) * scale,
        )

    def paintEvent(self, event):
        started = time.monotonic()
        super().paintEvent(event)
        if self._pix is not None:
            ox, oy, width, height, _ = self.image_geometry()
            image_painter = QPainter(self)
            image_painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
            image_painter.drawPixmap(round(ox), round(oy), round(width), round(height), self._pix)
            image_painter.end()
        self._last_image_paint_ms = (time.monotonic()-started)*1000
        self._max_image_paint_ms = max(getattr(self, '_max_image_paint_ms', 0), self._last_image_paint_ms)

        if self.bounds_editable and self._pix is not None:
            ox,oy,width,height,scale=self.image_geometry()
            painter=QPainter(self);painter.setRenderHint(QPainter.Antialiasing)
            for index,(x1,y1,x2,y2) in enumerate(line_segments(self._pix.width(),self._pix.height(),self.line_ratio,self.belt_direction,self.count_mode,self.top_ratio,self.bottom_ratio,self.left_ratio,self.right_ratio)):
                colour=QColor("#b398ff" if index==1 else "#48e1ef")
                painter.setPen(QPen(colour,2))
                painter.drawLine(round(ox+x1*scale),round(oy+y1*scale),round(ox+x2*scale),round(oy+y2*scale))
            for ratio,label in ((self.top_ratio,"TOP / DRAG"),(self.bottom_ratio,"BOTTOM / DRAG")):
                px=round(ox+(self.left_ratio+self.right_ratio)/2*(self._pix.width()-1)*scale);py=round(oy+ratio*(self._pix.height()-1)*scale)
                painter.setPen(QPen(QColor("#48e1ef"),2));painter.setBrush(QColor("#0d2035"))
                painter.drawEllipse(px-8,py-8,16,16)
                painter.drawText(px+15,py-8,label)
            cy=round(oy+(self.top_ratio+self.bottom_ratio)/2*(self._pix.height()-1)*scale)
            for ratio,label in ((self.left_ratio,"L"),(self.right_ratio,"R")):
                px=round(ox+ratio*(self._pix.width()-1)*scale)
                painter.drawEllipse(px-7,cy-7,14,14);painter.drawText(px+9,cy-9,label)
            painter.end();return
        if not self.editable:
            return

        points = self.line_points()
        if points is None:
            return

        x1, y1, x2, y2 = points
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#ffd400"), 3))
        painter.drawLine(
            round(x1),
            round(y1),
            round(x2),
            round(y2),
        )

        for x, y in (
            (x1, y1),
            (x2, y2),
            ((x1 + x2) / 2, (y1 + y2) / 2),
        ):
            painter.drawEllipse(
                round(x) - 7,
                round(y) - 7,
                14,
                14,
            )
        painter.end()

    def mousePressEvent(self, event):
        if self.bounds_editable and self._pix is not None and event.button()==Qt.LeftButton:
            ox,oy,width,height,scale=self.image_geometry()
            cy=oy+(self.top_ratio+self.bottom_ratio)/2*(self._pix.height()-1)*scale
            for ratio,name in ((self.left_ratio,"left_span"),(self.right_ratio,"right_span")):
                px=ox+ratio*(self._pix.width()-1)*scale
                if math.hypot(event.x()-px,event.y()-cy)<=18:self.drag_mode=name;return
            if ox <= event.x() <= ox+width:
                options=[(abs(event.y()-(oy+ratio*(self._pix.height()-1)*scale)),name) for ratio,name in ((self.top_ratio,"top_bound"),(self.bottom_ratio,"bottom_bound"))]
                distance,name=min(options)
                if distance<=18:self.drag_mode=name
            return
        if (
            not self.editable
            or event.button() != Qt.LeftButton
        ):
            return

        points = self.line_points()
        if points is None:
            return

        x1, y1, x2, y2 = points
        x, y = event.x(), event.y()

        if not x1 <= x <= x2:
            return

        expected = (
            y1 + (y2 - y1)
            * (x - x1)
            / max(1, x2 - x1)
        )
        if abs(y - expected) > 18:
            return

        self.drag_mode = (
            "resize"
            if abs(x - x1) < 22
            or abs(x - x2) < 22
            else "move"
        )

    def mouseMoveEvent(self, event):
        if self.bounds_editable and self.drag_mode in ("left_span","right_span") and self._pix is not None:
            ox,oy,width,height,scale=self.image_geometry()
            ratio=(event.x()-ox)/max(1,(self._pix.width()-1)*scale)
            if self.drag_mode=="left_span":self.left_ratio=max(0,min(self.right_ratio-.1,ratio))
            else:self.right_ratio=min(1,max(self.left_ratio+.1,ratio))
            self.span_dragged.emit(self.left_ratio,self.right_ratio);self.update();return
        if self.bounds_editable and self.drag_mode in ("top_bound","bottom_bound") and self._pix is not None:
            ox,oy,width,height,scale=self.image_geometry()
            ratio=(event.y()-oy)/max(1,(self._pix.height()-1)*scale)
            if self.drag_mode=="top_bound":self.top_ratio=max(.05,min(self.bottom_ratio-.12,ratio))
            else:self.bottom_ratio=min(.95,max(self.top_ratio+.12,ratio))
            self.bounds_dragged.emit(self.top_ratio,self.bottom_ratio);self.update();return
        if not self.drag_mode or not self.editable:
            return

        geometry = self.image_geometry()
        if geometry is None:
            return

        ox, oy, width, height, _ = geometry

        if self.drag_mode == "move":
            ratio = (
                event.y()
                - oy
                - math.tan(
                    math.radians(self.line_angle)
                ) * (event.x() - ox - width / 2)
            ) / height
            self.line_ratio = max(
                0.10, min(0.90, ratio)
            )
        else:
            dx = event.x() - ox - width / 2
            if abs(dx) < 15:
                return

            angle = math.degrees(
                math.atan(
                    (
                        event.y()
                        - oy
                        - height * self.line_ratio
                    ) / dx
                )
            )
            self.line_angle = max(
                -30, min(30, round(angle))
            )
            self.line_length = max(
                0.10,
                min(1.0, 2 * abs(dx) / width),
            )

        self.line_dragged.emit(
            self.line_ratio,
            self.line_angle,
            self.line_length,
        )
        self.update()

    def mouseDoubleClickEvent(self, event):
        self.drag_mode = None
        if event.button() == Qt.LeftButton:
            self.fullscreen_requested.emit()

    def mouseReleaseEvent(self, event):
        self.drag_mode = None


class ControlScrollArea(QScrollArea):
    """Keep wrapped pages at viewport width, including Windows scrollbar changes."""
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().installEventFilter(self)

    def fit_width(self):
        host=self.widget()
        if host is not None and self.viewport().width()>0:
            width=self.viewport().width()
            if host.width()!=width or host.minimumWidth()!=width:
                host.setFixedWidth(width)
                host.updateGeometry()

    def eventFilter(self, watched, event):
        if watched is self.viewport() and event.type()==QEvent.Resize:
            self.fit_width()
        return super().eventFilter(watched,event)

    def showEvent(self,event):
        super().showEvent(event)
        self.fit_width()
        QTimer.singleShot(0,self.fit_width)


class Main(QMainWindow):
    review_dashboard_ready = pyqtSignal(object)
    conveyor_stop_result = pyqtSignal(str)
    management_report_ready = pyqtSignal(object)
    live_totals_ready = pyqtSignal(object)
    dashboard_ready = pyqtSignal(object)
    def __init__(self):
        super().__init__()

        init_db()
        ensure_email_config()

        if not get_state("hourly_next_start"):
            boundary = brisbane_now().replace(
                minute=0, second=0, microsecond=0
            )
            set_state(
                "hourly_next_start",
                boundary.replace(tzinfo=None).isoformat(),
            )

        self.auto_retry_at = 0.0
        self.foreign_recovery_hold = False
        self.auto_attempt = False
        self.closing = False
        self.alarm_state_path = PRIVATE_CONFIG_DIR / "foreign_alarm_state.json"
        self.admin_path = PRIVATE_CONFIG_DIR / "alarm_admin.json"
        # Active alarms are presence-based and intentionally do not survive restart.
        self.alarm_state = {"active":False}
        self.foreign_presence_objects = []
        try:
            write_json(self.alarm_state_path,{"active":False,"latched":False,"updated_at":brisbane_now().isoformat()})
        except Exception as exc:
            log(f"Could not clear stale foreign alarm state: {exc}")
        self.alarm_sound_active = False
        self.foreign_fault = ""
        self.foreign_monitor_status = "Off · enable in Admin Settings"
        self.email_thread = None
        self.email_retry_at = 0.0
        self.worker = None
        self.secondary_camera_worker = None
        self.offline_testing = False
        self.video_test_dialog = None
        self.video_test_pending = False
        self.video_test_cancelled = False
        self.video_path = ""
        self.review_video_recorder = None
        self._review_last_sequence = None
        self._record_oak_enabled_last = False
        self.fullscreen_dialog = None
        self.fullscreen_video = None
        self.session = 0
        self.test_events = []  # Video playback seconds at confirmed crossings.

        self.setWindowTitle(
            APP_NAME + " - Performance update 2026-10-29"
        )
        screen=QApplication.primaryScreen()
        available=screen.availableGeometry() if screen is not None else None
        if available is not None:
            start_width=max(960,min(1450,available.width()-16))
            start_height=max(600,min(850,available.height()-16))
            self.resize(start_width,start_height)
        else:
            self.resize(1450,850)
        self.dashboard_ready.connect(self.dashboard_data_ready)
        self.live_totals_ready.connect(self.live_totals_received)
        self._dashboard_cache = None
        self.build_ui()
        # Keep the main dashboard usable on 720 px tall operator displays.
        self.setMinimumHeight(600)
        self.apply_dashboard_density()

        self.refresh_counts()

        self.oak_preview_timer = QTimer(self)
        self.oak_preview_timer.setTimerType(Qt.PreciseTimer)
        self.oak_preview_timer.setInterval(
            OAK_PREVIEW_INTERVAL_MS
        )
        self.oak_preview_timer.timeout.connect(
            self.display_oak_preview
        )
        self._oak_preview_sequence = 0
        self._oak_preview_since = time.monotonic()
        self._oak_preview_frames = 0

        self.video_test_preview_timer=QTimer(self)
        self.video_test_preview_timer.setInterval(125)
        self.video_test_preview_timer.timeout.connect(self.poll_video_test_preview)
        self.video_test_preview_timer.start()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        self.clock.start(1000)
        self.clock.timeout.connect(self.refresh_review_recording_status)
        self.source_combo.hide()
        self.browse_btn.hide()
        self.file_lbl.hide()
        self.manual_oak_test.hide()
        self.auto_schedule.hide()
        self.oak_view_combo.setCurrentText("Smooth")
        self.start_btn.setText("Resume")
        self.stop_btn.setText("Pause")
        self.setWindowTitle("TyreTrack · TyreCycle / Ozcom")
        self.apply_2070_theme()
        self.on_foreign_status("Ready for next start" if self.foreign_switch.isChecked() else "Disabled")
        self.tick()
        if get_state("secondary_oak_mxid",""):
            QTimer.singleShot(2500, self.restore_secondary_camera)

    def card(self, heading):
        frame = QFrame()
        frame.setObjectName("card")

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)

        title = QLabel(heading)
        title.setObjectName("cardTitle")
        layout.addWidget(title)

        return frame, layout

    def build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        self.foreign_flash_overlay=QWidget(root)
        self.foreign_flash_overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.foreign_flash_overlay.setAttribute(Qt.WA_StyledBackground)
        self.foreign_flash_overlay.setStyleSheet("background-color:rgba(255,0,0,90);")
        self.foreign_flash_overlay.hide()
        self.foreign_flash_timer=QTimer(self)
        self.foreign_flash_timer.setInterval(650)
        self.foreign_flash_timer.timeout.connect(self.flash_foreign_dashboard)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(6)

        header = QHBoxLayout()
        title_column = QVBoxLayout()
        title_column.setSpacing(1)

        brand = QLabel("TYRETRACK")
        brand.setObjectName("brand")
        subtitle = QLabel("PRODUCTION INTELLIGENCE  /  OZCOM")
        subtitle.setObjectName("subtitle")

        title_column.addWidget(brand)
        title_column.addWidget(subtitle)

        self.health = QLabel("● READY")
        self.health.setObjectName("health")

        # Optional official logo: place tyrecycle_logo.png beside this Python file.
        # This also works in a packaged executable via resource_path().
        logo_path = resource_path("tyrecycle_logo.png")
        if logo_path.exists():
            logo_pixmap = QPixmap(str(logo_path))
            if not logo_pixmap.isNull():
                logo_label = QLabel()
                logo_label.setObjectName("tyrecycleLogo")
                logo_label.setPixmap(logo_pixmap.scaled(
                    136, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation
                ))
                logo_label.setFixedSize(140, 62)
                logo_label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
                header.addWidget(logo_label)
        header.addLayout(title_column)
        header.addStretch()
        self.shredder_hours_shortcut=QPushButton("SHREDDER HRS")
        self.shredder_hours_shortcut.setObjectName("shredderHoursShortcut")
        self.shredder_hours_shortcut.setToolTip("Open shredder hours; enter the shredder meter reading")
        self.shredder_hours_shortcut.setFixedWidth(100)
        self.shredder_hours_shortcut.setStyleSheet("background:#147a55;color:#fff;font:900 9px 'Segoe UI';padding:2px 3px;border-radius:6px;")
        header.addWidget(self.shredder_hours_shortcut)
        live_dashboard_tag=QLabel("OPERATOR DASHBOARD")
        live_dashboard_tag.setStyleSheet("color:#d4dbe0;font-size:12px;font-weight:800;letter-spacing:1px;padding:4px 10px;")
        header.addWidget(live_dashboard_tag)

        self.counters_btn = QPushButton("Hide counters")
        self.counters_btn.setToolTip("Show or hide production counters to enlarge the camera")
        self.counters_btn.clicked.connect(self.toggle_counters)

        self.controls_btn = QPushButton("Hide controls")
        self.controls_btn.clicked.connect(
            self.toggle_controls
        )
        fullscreen_btn = QPushButton("Fullscreen video")
        fullscreen_btn.clicked.connect(
            self.open_fullscreen
        )

        self.counters_btn.hide()
        self.controls_btn.hide()
        header.addWidget(fullscreen_btn)
        header.addWidget(self.health)
        outer.addLayout(header)

        # Compact totals: existing live classification QLabel objects are reused.
        self.passenger_lbl = QLabel("0")
        self.suv_lbl = QLabel("0")
        self.passenger_lbl.setToolTip("Passenger tyres in the current session; resets with SESSION.")
        self.suv_lbl.setToolTip("SUV / 4x4 tyres in the current session; resets with SESSION.")
        self.truck_lbl = QLabel("0")  # Reserved for future truck classification.
        self.session_lbl = QLabel(tyre_total_text(0))
        self.no_count_lbl = QLabel("0")
        self.flow_lbl = QLabel("0.0")
        self.gap_lbl = QLabel("0 min")
        self.production_status_lbl = QLabel("WAITING")
        self.hour_lbl = QLabel(tyre_total_text(0))
        self.day_lbl = QLabel(tyre_total_text(0))
        self.out_of_shift_lbl = QLabel(tyre_total_text(0))
        self.month_lbl = QLabel("0")
        self.total_lbl = QLabel("—")

        def metric_card(name, label, accent=None):
            frame = QFrame()
            frame.setObjectName("metric")
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(10, 3, 10, 3)
            layout.setSpacing(0)
            title = QLabel("▏  " + name)
            title.setObjectName("metricName")
            label.setObjectName("metricValue")
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if accent:
                label.setStyleSheet("color:" + accent + ";font-size:22px;font-weight:900;")
            layout.addWidget(title)
            layout.addWidget(label)
            return frame

        self.counters_panel = QFrame()
        self.counters_panel.setObjectName("metricRail")
        self.counters_panel.setMinimumWidth(570)
        counters_layout=QVBoxLayout(self.counters_panel)
        counters_layout.setContentsMargins(0,0,0,0)
        counters_layout.setSpacing(5)
        counters_layout.setAlignment(Qt.AlignTop)
        self.rail_heading=QLabel("CREW PERFORMANCE  /  BRISBANE")
        self.rail_heading.setObjectName("railHeading")
        self.rail_heading.hide()
        counters_layout.addWidget(self.rail_heading)
        self.system_health_label=QLabel("SYSTEM HEALTH · Starting checks")
        self.system_health_label.setWordWrap(True)
        self.system_health_label.setStyleSheet("color:#9be8dd;font:700 12px 'Segoe UI';")
        self.system_health_label.hide()
        counters_layout.addWidget(self.system_health_label)
        self._review_dashboard_busy=False
        self._shift_refresh_pending=False
        self.review_dashboard_ready.connect(self.show_comparison_dashboard)
        self.review_dashboard_timer=QTimer(self);self.review_dashboard_timer.setInterval(60000)
        self.review_dashboard_timer.timeout.connect(self.refresh_comparison_dashboard)
        self.review_dashboard_timer.start()
        QTimer.singleShot(1500,self.refresh_comparison_dashboard)

        timeline_key=QLabel("ACTIVITY · Green: counts · Amber: no counts · Red: camera issue · Grey: unobserved/upcoming")
        timeline_key.setStyleSheet("color:#9caec0;font:700 11px 'Segoe UI';")
        timeline_key.hide()
        counters_layout.addWidget(timeline_key)
        activity_row=QHBoxLayout();activity_row.setSpacing(2)
        self.activity_blocks=[]
        for hour in range(5,18):
            block=QLabel(str(hour).zfill(2));block.setAlignment(Qt.AlignCenter)
            block.setStyleSheet("background:#354052;color:white;font:700 11px 'Segoe UI';padding:2px;")
            block.hide()
            activity_row.addWidget(block,1);self.activity_blocks.append(block)
        counters_layout.addLayout(activity_row)

        # Match the reference composition: the main Today card shares the top
        # row with the three class totals.
        daily=metric_card("TODAY",self.day_lbl,"#f1f4f7")
        daily.setFixedHeight(218)
        self.today_metric_card=daily
        self.total_weight_lbl=QLabel("ESTIMATED WEIGHT: 0 kg · 0 EPU")
        self.total_weight_lbl.setStyleSheet("color:#e2e7ec;font:700 16px 'Segoe UI';letter-spacing:1px;")
        daily.layout().addWidget(self.total_weight_lbl)
        self.alltime_metric_card=metric_card("ALL-TIME TOTAL",self.total_lbl,"#e4edff")
        self.alltime_metric_card.setToolTip("Total tyres recorded in this installation's history")
        self.out_of_shift_metric_card=metric_card("OUT OF SHIFT",self.out_of_shift_lbl,"#ffb86b")
        self.out_of_shift_metric_card.setFixedHeight(108)
        self.out_of_shift_metric_card.setToolTip("Counts recorded today outside Brisbane weekday hours 05:00–17:05, including all weekend hours.")
        self.alltime_dates_lbl = QLabel("No production dates recorded")
        self.alltime_dates_lbl.setStyleSheet("color:#a3b9cf;font:600 12px 'Segoe UI';")
        self.alltime_metric_card.layout().addWidget(self.alltime_dates_lbl)
        # All-time is a peer of Today, rather than a nested card.
        # Match the main total's numeral size to the Passenger/SUV/Truck
        # totals beside it, so the class figures read as first-class KPIs.
        self.day_lbl.setStyleSheet("color:#f7f8fa;font:900 54px 'Consolas';")
        self.projection_labels={}
        from monthly_forecast import projection_card_html
        projection_row=QHBoxLayout()
        for period,title in [('day','TODAY'),('week','THIS WEEK'),('month','THIS MONTH')]:
            label=QLabel(projection_card_html(title,"— tyres\n— tonnes"))
            label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            label.setMinimumWidth(0)
            label.setFixedHeight(88)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            label.setStyleSheet("color:#f4f7f9;background:#11151a;border:1px solid #9aa6b0;border-radius:8px;font:900 24px 'Segoe UI';padding:6px;")
            projection_row.addWidget(label,1)
            self.projection_labels[period]=label
        self.forecast_label=self.projection_labels['month']  # Compatibility for dashboard consumers.
        self.production_target = 0  # Legacy web payload compatibility; daily target retired.


        # Class totals use the established large count type and sit with the
        # right-hand production statistics.
        classes=QHBoxLayout();classes.setSpacing(5);classes.setContentsMargins(0,0,0,0)
        self.class_summary=QFrame();self.class_summary.setObjectName("classSummary")
        self.class_summary.setLayout(classes)
        self.class_summary.setFixedHeight(218)
        self.truck_lbl=QLabel("0")
        self.weight_labels={}
        for key,name,label,colour,kg,epu in (("passenger","PASSENGER · SIZE",self.passenger_lbl,"#38D996",8,1),("standard_suv","SUV · SIZE TRIAL",self.suv_lbl,"#42B7FF",12,1.5),("heavy_4x4","4X4 · SIZE TRIAL",self.truck_lbl,"#f1f4f7",16,2)):
            card=metric_card(name,label,colour);card.setFixedHeight(70)
            card.layout().setDirection(QBoxLayout.TopToBottom)
            card.layout().setContentsMargins(8,2,8,2)
            label.setStyleSheet("color:"+colour+";font:900 54px 'Consolas';")
            card.findChild(QLabel,"metricName").setStyleSheet("color:#f1f4f7;font-size:12px;font-weight:800;")
            weight=QLabel("0 kg");weight.setStyleSheet("color:"+colour+";font:700 13px 'Consolas';")
            card.layout().addWidget(weight);self.weight_labels[key]=weight
            card.setToolTip(f"Today’s counted {name} tyres × {kg} kg; {epu} EPU per tyre. Estimated weight, not a scale reading."+(" Current model has Passenger and SUV classes only; truck detection requires a truck-capable model." if key=="truck" else ""))
            classes.addWidget(card,1)
        today_row=QHBoxLayout();today_row.setSpacing(5)
        for card in (daily,self.alltime_metric_card):
            card.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed);card.setMinimumWidth(0)
        today_row.addWidget(daily,1)
        today_row.addWidget(self.alltime_metric_card,1)
        counters_layout.addLayout(today_row)
        counters_layout.addWidget(self.class_summary)
        self.out_of_shift_lbl.setStyleSheet("color:#ffb86b;font:900 48px 'Consolas';")
        for label in (self.day_lbl,self.total_lbl,self.out_of_shift_lbl,self.passenger_lbl,self.suv_lbl,self.truck_lbl):
            label.setAlignment(Qt.AlignCenter)
        for card in (daily,self.alltime_metric_card,self.out_of_shift_metric_card)+tuple(self.weight_labels[k].parentWidget() for k in ('passenger','standard_suv','heavy_4x4')):
            card.findChild(QLabel,'metricName').setAlignment(Qt.AlignCenter)
        self.total_weight_lbl.setAlignment(Qt.AlignCenter)
        self.alltime_dates_lbl.setAlignment(Qt.AlignCenter)
        self.alltime_dates_lbl.setWordWrap(True)
        grid=QGridLayout();grid.setSpacing(5)
        hour=metric_card("THIS HOUR",self.hour_lbl,"#edf5ff")
        self.current_hour_card=hour
        self.best_hour_card=metric_card("BEST HOUR",self.session_lbl,"#f1f4f7")
        self.best_hour_card.setToolTip("Highest completed production hour, Brisbane time")
        self.best_daily_lbl=QLabel("0 tyres")
        self.best_daily_card=metric_card("BEST DAY",self.best_daily_lbl,"#f1f4f7")
        self.best_daily_lbl.setStyleSheet("color:#f7f8fa;font:900 48px 'Consolas';")
        self.best_daily_lbl.setWordWrap(True)
        for c,card in enumerate((hour,self.best_hour_card,self.best_daily_card,self.out_of_shift_metric_card)):
            card.setFixedHeight(108);grid.addWidget(card,0,c);grid.setColumnStretch(c,1)
            if card is not self.best_daily_card: card.findChild(QLabel,"metricValue").setStyleSheet("font:900 44px 'Consolas';color:#f7f8fa;")
        for card,label in ((hour,self.hour_lbl),(self.best_hour_card,self.session_lbl)):
            card.findChild(QLabel,"metricName").setStyleSheet("color:#f3f7ff;font-size:18px;font-weight:900;letter-spacing:1px;")
            label.setStyleSheet("font:900 54px 'Consolas';color:#f7f8fa;")
        self.out_of_shift_metric_card.findChild(QLabel,"metricName").setStyleSheet("color:#ffcf9a;font-size:13px;font-weight:900;")
        self.out_of_shift_lbl.setStyleSheet("font:900 42px 'Consolas';color:#ffb86b;")
        counters_layout.addLayout(grid)
        self.record_progress=ScrollingRecordLabel("Build the next best hour")
        self.record_progress.setStyleSheet("color:#55f1d7;font:800 18px 'Segoe UI';")
        flow_card=metric_card("FLOW / TYRES PER MINUTE",self.flow_lbl,"#38d996")
        flow_card.setFixedHeight(57)
        self.dashboard_flow_lbl=QLabel("0.0")
        self.dashboard_flow_lbl.setObjectName("metricValue")
        self.dashboard_flow_lbl.setAlignment(Qt.AlignLeft|Qt.AlignVCenter)
        self.dashboard_flow_lbl.setStyleSheet("color:#38d996;font:900 30px 'Consolas';")
        dashboard_flow_card=metric_card("TYRES PER MINUTE",self.dashboard_flow_lbl,"#38d996")
        dashboard_flow_card.setFixedHeight(88)
        self.dashboard_flow_card=dashboard_flow_card
        self.production_average=QLabel("0 / hour\n0 / minute")
        averages=metric_card("PRODUCTION AVERAGES",self.production_average,"#91bfff")
        averages.setFixedHeight(88)
        self.averages_metric_card=averages
        self.production_average.setStyleSheet("color:#f1f4f7;font:700 13px 'Consolas';")
        for card in (averages,dashboard_flow_card):
            card.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            card.setMinimumWidth(0)
            card.findChild(QLabel,"metricName").setWordWrap(True)
        average_forecast_row=QHBoxLayout();average_forecast_row.setSpacing(5)
        # The average, rate and three forecast cards share one even-width grid.
        average_forecast_row.addWidget(averages,1)
        average_forecast_row.addWidget(dashboard_flow_card,1)
        average_forecast_row.addLayout(projection_row,3)
        counters_layout.addLayout(average_forecast_row)
        self.dashboard_record_progress=QLabel("Build the next best hour")
        self.dashboard_record_progress.setAlignment(Qt.AlignCenter)
        self.dashboard_record_progress.setFixedHeight(42)
        self.dashboard_record_progress.setStyleSheet("background:#11151a;border:1px solid #9aa6b0;border-radius:5px;color:#55f1d7;font:900 24px 'Segoe UI';padding:2px 8px;")
        secondary_metric_cards=[]
        for name,label in (("NO-COUNT ALERTS",self.no_count_lbl),("SHIFT STATUS",self.production_status_lbl)):
            card=metric_card(name,label);card.setFixedHeight(46)
            label.setStyleSheet("font:700 12px 'Segoe UI';color:#a3b9cf;")
            label.setWordWrap(True);secondary_metric_cards.append(card)
        # Detailed history and secondary metrics stay available in Admin > Performance.
        self.history_frame=QFrame();history_layout=QVBoxLayout(self.history_frame)
        self.history_heading=QLabel("HOURLY HISTORY · BRISBANE")
        history_layout.addWidget(self.history_heading)
        history_layout.addWidget(QLabel("RECORD PACE"));history_layout.addWidget(self.record_progress)
        history_layout.addWidget(flow_card)
        for card in secondary_metric_cards:history_layout.addWidget(card)
        self.production_flow_best=QLabel("0 tyres per min")
        history_layout.addWidget(QLabel("BEST FLOW AVERAGE TODAY"));history_layout.addWidget(self.production_flow_best)
        history_layout.addWidget(QLabel("NO-FLOW TIME"));history_layout.addWidget(self.gap_lbl)
        scroll=QScrollArea();scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        content=QWidget();row=QHBoxLayout(content);self.production_slots=[]
        for index in range(24):
            label=QLabel(f"H{index+1} –\n0");label.setAlignment(Qt.AlignCenter);label.setMinimumWidth(76)
            row.addWidget(label);self.production_slots.append(label)
        scroll.setWidget(content);scroll.setFixedHeight(76)
        self.production_scroll=scroll;history_layout.addWidget(scroll)
        self.alarm_banner=QLabel()
        self.alarm_banner.setWordWrap(True)
        outer.addWidget(self.alarm_banner)
        self.update_alarm_banner()

        self.dashboard_top_spacer=QWidget()
        self.dashboard_top_spacer.setFixedHeight(0)
        outer.addWidget(self.dashboard_top_spacer)
        body = QHBoxLayout()
        outer.addLayout(body, 1)
        self.hourly_strip=QFrame()
        strip_layout=QVBoxLayout(self.hourly_strip)
        strip_layout.setContentsMargins(0,0,0,0);strip_layout.setSpacing(3)
        hour_header=QHBoxLayout();hour_header.setSpacing(4)
        hour_heading=QLabel("▏  HOURLY · BRISBANE · 05:00–17:05")
        hour_heading.setStyleSheet("color:#f1f4f7;font-size:12px;font-weight:900;letter-spacing:0.3px;")
        hour_header.addWidget(hour_heading,3)
        hour_legend=QLabel("RED < AVG · SILVER = AVG · GREEN > AVG")
        hour_legend.setStyleSheet("color:#d4dbe0;font-size:10px;font-weight:800;")
        hour_header.addWidget(hour_legend,3)
        strip_layout.addLayout(hour_header)
        blocks=QGridLayout();blocks.setSpacing(4)
        self.dashboard_hour_blocks=[]
        for index in range(13):
            end="17:05" if index==12 else f"{index+6:02d}:00"
            label=PeriodWeightLabel(f"{index+5:02d}:00–{end}\n—")
            label.setAlignment(Qt.AlignCenter)
            label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            label.setMinimumWidth(0);label.setFixedHeight(74)
            label.setStyleSheet("background:#252d33;border:1px solid #56636d;border-radius:6px;color:#b8c1c8;font-size:12px;")
            blocks.addWidget(label,0,index);blocks.setColumnStretch(index,1)
            self.dashboard_hour_blocks.append(label)
        strip_layout.addLayout(blocks)
        self.hourly_strip.setFixedHeight(96)
        # Added to the right-hand dashboard rail below the main production KPIs.

        self.weekday_strip=QFrame()
        daily_layout=QVBoxLayout(self.weekday_strip)
        daily_layout.setContentsMargins(0,0,0,0);daily_layout.setSpacing(2)
        self.weekday_heading=QLabel("▏  DAILY TOTALS · THIS WEEK · BRISBANE")
        self.weekday_heading.setStyleSheet("color:#f1f4f7;font-size:12px;font-weight:900;letter-spacing:1px;")
        daily_layout.addWidget(self.weekday_heading)
        daily_blocks=QHBoxLayout();daily_blocks.setSpacing(4)
        self.dashboard_day_blocks=[]
        for name in ("MONDAY","TUESDAY","WEDNESDAY","THURSDAY","FRIDAY"):
            label=PeriodWeightLabel(name+" · —")
            label.setAlignment(Qt.AlignCenter)
            label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            label.setMinimumWidth(0);label.setFixedHeight(72)
            label.setStyleSheet("background:#252d33;border:1px solid #56636d;border-radius:6px;color:#b8c1c8;")
            daily_blocks.addWidget(label,1);self.dashboard_day_blocks.append(label)
        daily_layout.addLayout(daily_blocks)
        self.weekday_strip.setFixedHeight(92)
        # Added to the right-hand dashboard rail below hourly totals.

        # Keep both totals strips in the right-hand production rail, matching
        # the selected dashboard sample and removing the detached footer band.
        counters_layout.addWidget(self.hourly_strip)
        counters_layout.addWidget(self.weekday_strip)

        self.month_week_strip=QFrame()
        week_layout=QVBoxLayout(self.month_week_strip)
        week_layout.setContentsMargins(0,0,0,0);week_layout.setSpacing(2)
        self.month_week_heading=QLabel("WEEKLY TOTALS · THIS MONTH · BRISBANE")
        self.month_week_heading.setStyleSheet("color:#f1f4f7;font-size:12px;font-weight:900;")
        week_layout.addWidget(self.month_week_heading)
        week_blocks=QHBoxLayout();week_blocks.setSpacing(4)
        self.dashboard_week_blocks=[]
        for i in range(5):
            block=PeriodWeightLabel(f"WEEK {i+1} · —")
            block.setAlignment(Qt.AlignCenter)
            block.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            block.setMinimumWidth(0);block.setFixedHeight(52)
            block.setStyleSheet("background:#252d33;border:1px solid #84929e;border-radius:6px;color:#84929e;")
            week_blocks.addWidget(block,1);self.dashboard_week_blocks.append(block)
        week_layout.addLayout(week_blocks)
        self.month_week_strip.setFixedHeight(72)
        counters_layout.addWidget(self.month_week_strip)
        from machine_hours_ui import HoursPanel,ShiftCloseCard
        self.machine_hours_panel=HoursPanel(self.open_machine_hours,self)
        self.shift_close_card=ShiftCloseCard(self.open_quick_shift_entry,self,open_settings=self.open_dashboard_oee_settings)
        # Admin keeps read-only history and OEE settings; shift entry is on the dashboard.

        # Use the open footer area for the record-pace prompt, keeping the
        # hourly and daily totals visually uncluttered.
        counters_layout.addStretch(1)
        counters_layout.addWidget(self.dashboard_record_progress)

        self.camera_panel = QWidget()
        self.camera_panel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.camera_panel.setMinimumWidth(320)
        left = QVBoxLayout(self.camera_panel)
        left.setContentsMargins(0,0,0,0)
        left.setSpacing(6)
        body.addWidget(self.camera_panel, 5)

        self.video = VideoLabel()
        self.video.fullscreen_requested.connect(
            self.open_fullscreen
        )
        self.video.line_dragged.connect(
            self.mouse_line_changed
        )
        self.video.bounds_dragged.connect(self.drag_bounds_changed)
        self.video.span_dragged.connect(self.drag_span_changed)
        self.video.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.video.setObjectName("cameraViewport")
        # Both camera previews share the available camera area vertically, so
        # keep matching minimum/maximum heights rather than letting Camera 1
        # crowd out Camera 2 on shorter operator displays.
        self.video.setMinimumHeight(120)
        self.video.setMinimumWidth(350)
        self.video.setMaximumHeight(420)
        self.test_transport=QLabel("OAK CAMERA / LIVE VIEW")
        self.test_transport.setObjectName("transport")
        self.test_transport.setWordWrap(True)
        self.test_transport.setFixedHeight(20)
        left.addWidget(self.test_transport)
        self.test_progress=QProgressBar();self.test_progress.setRange(0,1000)
        self.test_progress.setTextVisible(False);self.test_progress.setFixedHeight(4);self.test_progress.hide()
        left.addWidget(self.test_progress)
        camera_views=QWidget();camera_views.setObjectName("cameraViews")
        camera_views_layout=QVBoxLayout(camera_views);camera_views_layout.setContentsMargins(0,0,0,0);camera_views_layout.setSpacing(6)
        self.camera_views=camera_views
        primary_view=QWidget();primary_layout=QVBoxLayout(primary_view);primary_layout.setContentsMargins(0,0,0,0);primary_layout.setSpacing(3)
        self.primary_camera_view=primary_view
        primary_title=QLabel("CAMERA 1 · COUNTING");primary_title.setObjectName("transport");primary_title.setFixedHeight(20);primary_layout.addWidget(primary_title)
        secondary_view=QWidget();secondary_layout=QVBoxLayout(secondary_view);secondary_layout.setContentsMargins(0,0,0,0);secondary_layout.setSpacing(3)
        self.camera2_status=QLabel("CAMERA 2 · NOT CONFIGURED");self.camera2_status.setObjectName("transport");self.camera2_status.setWordWrap(False);self.camera2_status.setFixedHeight(20);secondary_layout.addWidget(self.camera2_status)
        self.camera2_view=QLabel("SECOND OAK CAMERA\nNOT CONNECTED")
        self.camera2_view.setAlignment(Qt.AlignCenter);self.camera2_view.setMinimumSize(150,120);self.camera2_view.setMaximumHeight(420);self.camera2_view.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        self.camera2_view.setStyleSheet("background:#05080d;color:#718096;border:1px solid #263241;border-radius:8px;font-size:12px;")
        secondary_layout.addWidget(self.camera2_view,1)
        primary_layout.addWidget(self.video,1)
        # Match the two display areas exactly: equal title heights and equal
        # stretch for the live preview widgets, with Camera 2 directly below.
        camera_views_layout.addWidget(primary_view,1);camera_views_layout.addWidget(secondary_view,1)
        left.addWidget(camera_views,1)
        # Retain hidden compatibility labels used by existing dashboard
        # capture/update code. Class totals remain in the right-hand summary;
        # the camera column is reserved for the two equally sized previews.
        self.left_class_summary=QWidget()
        self.left_class_summary.setObjectName("leftClassSummary")
        self.left_class_count_labels={}
        self.left_class_weight_labels={}
        self.left_class_strips=[]
        for key in ("passenger","standard_suv","heavy_4x4"):
            self.left_class_count_labels[key]=QLabel("0 tyres",self.left_class_summary)
            self.left_class_weight_labels[key]=QLabel("0 kg",self.left_class_summary)
        self.left_class_summary.hide()
        self.fod_badge=QLabel("●  FOD: OFF")
        self.fod_badge.setAlignment(Qt.AlignCenter)
        self.fod_badge.setFixedHeight(34)
        self.fod_badge.setStyleSheet("background:#171c22;border:1px solid #8a949e;border-radius:6px;color:#c8d0d6;font-weight:800;padding:3px 8px;")
        left.addWidget(self.fod_badge)
        left.addWidget(self.shift_close_card)
        self.no_count_reason_btn = QPushButton("No Count Reason")
        self.no_count_reason_btn.setObjectName("noCountReason")
        self.no_count_reason_btn.setMinimumHeight(34)
        self.no_count_reason_btn.setToolTip("Record why a no-count alert happened")
        self.no_count_reason_btn.clicked.connect(self.open_no_count_reason)
        left.addWidget(self.no_count_reason_btn)
        # Windows font metrics can make status/control rows taller. Let this
        # secondary area scroll instead of taking height from the live video.
        self.operator_controls_scroll=ControlScrollArea()
        self.operator_controls_scroll.setFrameShape(QFrame.NoFrame)
        self.operator_controls_scroll.setMinimumHeight(44)
        self.operator_controls_scroll.setMaximumHeight(80)
        self.operator_controls=QWidget()
        self.operator_controls.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        operator_layout=QVBoxLayout(self.operator_controls)
        operator_layout.setContentsMargins(0,0,0,0);operator_layout.setSpacing(4)
        self.operator_controls_scroll.setWidget(self.operator_controls)
        left.addWidget(self.operator_controls_scroll)
        self.stats_scroll=QScrollArea()
        self.stats_scroll.setWidgetResizable(True)
        self.stats_scroll.setFrameShape(QFrame.NoFrame)
        self.stats_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stats_scroll.setMinimumWidth(0)
        self.stats_scroll.setWidget(self.counters_panel)
        body.addWidget(self.stats_scroll, 7)

        run_row = QHBoxLayout()

        self.start_btn = QPushButton(
            "▶  START COUNTING"
        )
        self.start_btn.setObjectName("start")
        self.start_btn.clicked.connect(self.start)

        self.stop_btn = QPushButton(
            "■  STOP COUNTING"
        )
        self.stop_btn.setObjectName("stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)

        run_row.addWidget(self.start_btn,1)
        run_row.addWidget(self.stop_btn,1)
        operator_layout.addLayout(run_row)
        tools_row=QHBoxLayout()
        operator_layout.addLayout(tools_row)
        self.status_lbl = QLabel(
            "OAK-D auto-connect · counting follows Brisbane production hours"
        )
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setObjectName("status")
        operator_layout.addWidget(self.status_lbl)

        footer = QHBoxLayout()

        self.all_time_lbl = QLabel("ALL TIME  0")
        self.all_time_lbl.setObjectName("footer")

        self.source_status = QLabel(
            "Source: none selected"
        )
        self.source_status.setObjectName("footer")

        footer.addWidget(self.all_time_lbl)
        footer.addStretch()
        footer.addWidget(self.source_status)
        self.all_time_lbl.hide();self.source_status.hide()
        operator_layout.addLayout(footer)

        tabs = QTabWidget()
        self.controls_tabs = tabs
        tabs.setMinimumWidth(360)
        tabs.setUsesScrollButtons(True)
        body.addWidget(tabs, 2)
        tabs.hide()
        settings_button = QPushButton("SHREDDER HOURS / OEE SETTINGS")
        settings_button.setObjectName("adminSettingsButton")
        settings_button.setToolTip("Open admin tabs, including shredder meter readings and OEE settings.")
        def toggle_admin():
            if tabs.isVisible():
                tabs.hide()
                self.stats_scroll.show()
                settings_button.setText("SHREDDER HOURS / OEE SETTINGS")
            elif self._confirm_admin_pin("open settings"):
                # Settings take the right-hand dashboard rail instead of adding
                # a third squeezed column that makes its controls unreadable.
                self.stats_scroll.hide()
                tabs.show()
                settings_button.setText("Dashboard")
        settings_button.clicked.connect(toggle_admin)
        tools_row.addWidget(settings_button)
        video_test_btn=QPushButton("Upload video test")
        video_test_btn.clicked.connect(self.open_video_test)
        tools_row.addWidget(video_test_btn)
        self.edit_bounds_btn=QPushButton("Adjust lines")
        self.edit_bounds_btn.setCheckable(True)
        self.edit_bounds_btn.toggled.connect(self.toggle_bounds_edit)
        tools_row.addWidget(self.edit_bounds_btn)
        self.show_fixed_lines = QCheckBox("Show fixed lines")
        self.show_fixed_lines.hide()
        self.celebration_mute = QCheckBox("Mute celebrations")
        self.celebration_mute.setChecked(get_state("mute_celebrations","0")=="1")
        self.celebration_mute.toggled.connect(lambda checked:set_state("mute_celebrations","1" if checked else "0"))
        self.celebration_mute.hide()
        self.celebration_indicator=QLabel()
        self.celebration_indicator.setWordWrap(True)
        operator_layout.addWidget(self.celebration_indicator)
        self.celebration_mute.toggled.connect(self.update_celebration_indicator)
        self.update_celebration_indicator()
        self.celebration_banner = QLabel("")
        self.celebration_banner.setWordWrap(True)
        operator_layout.addWidget(self.celebration_banner)
        self._celebrated_hours = set()

        def tab_page(name):
            scroll = ControlScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(
                Qt.ScrollBarAlwaysOff
            )

            host = QWidget()
            layout = QVBoxLayout(host)
            layout.setSizeConstraint(QLayout.SetNoConstraint)
            layout.setContentsMargins(8, 8, 8, 8)
            layout.setSpacing(10)

            scroll.setWidget(host)
            tabs.addTab(scroll, name)
            return layout

        source_tab = tab_page("CAMERA")
        foreign_tab = tab_page("FOREIGN")
        line_tab = tab_page("COUNTING")
        reviews_tab = tab_page("AI REVIEWS")
        self.review_admin_page = tabs.widget(tabs.count()-1)
        from review_cards import ReviewCards
        self.review_cards=ReviewCards(self.open_overlap_reviews,
            get_state('overlap_auto_enabled','1')=='1',self)
        self.review_cards.cards[1].hide()  # Retired belt-size trial; keep overlap only.
        reviews_tab.addWidget(self.review_cards)
        # Historical trial records stay available; no live candidate model or per-tyre crops.
        history_button=QPushButton('Open previous classifier trial reviews')
        history_button.clicked.connect(self.open_candidate_reviews)
        reviews_tab.addWidget(history_button)
        comparison_button=QPushButton('Open daily comparison and alert reviews')
        comparison_button.clicked.connect(self.open_classification_reviews)
        reviews_tab.addWidget(comparison_button)
        self.review_status_label=QLabel('Overlap is active. Live classifier trials and per-tyre snapshots are disabled.')
        self.review_status_label.setWordWrap(True)
        reviews_tab.addWidget(self.review_status_label)
        reviews_tab.addStretch()
        reports_tab = tab_page("REPORTS")
        hours_tab = tab_page("SHREDDER HOURS / OEE")
        self.shredder_hours_tab_page=tabs.widget(tabs.count()-1)
        def open_shredder_hours():
            if not tabs.isVisible():
                if not self._confirm_admin_pin("open shredder hours"):
                    return
                self.stats_scroll.hide()
                tabs.show()
                settings_button.setText("Dashboard")
            tabs.setCurrentWidget(self.shredder_hours_tab_page)
            self.shredder_hours_tab_page.verticalScrollBar().setValue(0)
        self.shredder_hours_shortcut.clicked.connect(open_shredder_hours)
        hours_tab.addWidget(self.machine_hours_panel)
        hours_tab.addWidget(self.history_frame)
        hours_tab.addWidget(self.celebration_mute)
        self.celebration_mute.show()
        hours_tab.addWidget(QLabel("Celebration sound"))
        self.celebration_sound_combo=QComboBox()
        self.celebration_sound_combo.addItem("Shuffle all supplied sounds", "random")
        self.celebration_sounds=CELEBRATION_SOUNDS
        # Migrate the previous single-track setting once. Random then remains
        # selected and the supplied clips shuffle automatically by default.
        if get_state("celebration_pack","")!="voicy_r4v3_b0y_v1":
            set_state("celebration_sound","random")
            set_state("celebration_shuffle","{}")
            set_state("celebration_pack","voicy_r4v3_b0y_v1")
        for key,(label,_filename) in self.celebration_sounds.items():
            self.celebration_sound_combo.addItem(label,key)
        selected=self.celebration_sound_combo.findData(get_state("celebration_sound","random"))
        self.celebration_sound_combo.setCurrentIndex(max(0,selected))
        self.celebration_sound_combo.setToolTip("Random plays each supplied sound once per shuffle cycle, without repeats back-to-back.")
        self.celebration_sound_combo.currentIndexChanged.connect(self.celebration_selection_changed)
        hours_tab.addWidget(self.celebration_sound_combo)
        self.update_celebration_indicator()
        self.test_sound_btn=QPushButton("Test celebration sound")
        self.test_sound_btn.clicked.connect(lambda:self.play_celebration_sound(preview=True))
        hours_tab.addWidget(self.test_sound_btn)
        stop_sound=QPushButton("Stop celebration preview")
        stop_sound.clicked.connect(lambda:self.stop_celebration_preview());hours_tab.addWidget(stop_sound)
        self.celebration_sound_status=QLabel("A shuffled sound plays for a new best hour only. Daily-total records remain silent. Test works when celebrations are muted.")
        self.celebration_sound_status.setWordWrap(True);hours_tab.addWidget(self.celebration_sound_status)
        test_tab = tab_page("COUNT LOGIC TEST")
        test_note = QLabel("Live shadow test · OAK only. Production counting continues on its schedule. Test counters and exports never change production totals or reports. Show fixed lines for a visual comparison.")
        test_note.setWordWrap(True)
        test_tab.addWidget(test_note)
        self.test_summary = QLabel("No test started")
        self.test_summary.setWordWrap(True)
        test_tab.addWidget(self.test_summary)
        self.hand_count = QLineEdit()
        self.hand_count.setPlaceholderText("Your hand count for this test")
        test_tab.addWidget(self.hand_count)
        self.hand_count.textChanged.connect(self.refresh_logic_test)
        for text, callback in (("Start / reset live test",self.start_logic_test),
                               ("Stop live test",self.stop_logic_test),
                               ("Export test result",self.export_logic_test),
                               ("Run simulated logic checks",self.simulate_logic_test),
                               ("Offline replay test · PC only",self.launch_offline_replay)):
            button=QPushButton(text);button.clicked.connect(callback);test_tab.addWidget(button)
        self.simulation_summary = QLabel("")
        self.simulation_summary.setWordWrap(True)
        test_tab.addWidget(self.simulation_summary)
        test_tab.addStretch()
        self.logic_test_result = None
        self.logic_test_started = None
        self.logic_test_finished = None

        source_card, source_layout = self.card(
            "OAK-D S2 · CAMERA & RECORDING"
        )
        self.source_combo = QComboBox()
        self.source_combo.addItems(
            [
                OAK_NAME,
            ]
        )
        self.source_combo.currentTextChanged.connect(
            self.update_source_status
        )
        source_layout.addWidget(self.source_combo)
        self.auto_schedule = QCheckBox("Auto connect and count")
        schedule_note = QLabel("Camera connects 24/7. Counts Monday–Friday 05:00–17:05 Brisbane. Automatic reconnection every 60 seconds.")
        schedule_note.setObjectName("helper")
        schedule_note.setWordWrap(True)
        # Every launch arms production scheduling, including upgraded installations
        # that previously saved Auto=off or a manual-stop pause for today.
        set_state("auto_schedule", "1")
        set_state("auto_paused_day", "")
        self.auto_schedule.setChecked(True)
        self.auto_schedule.toggled.connect(self.auto_schedule_changed)
        source_layout.addWidget(self.auto_schedule)
        source_layout.addWidget(schedule_note)
        self.manual_oak_test = QCheckBox("Manual OAK test · any time")
        self.manual_oak_test.setChecked(False)
        source_layout.addWidget(self.manual_oak_test)
        test_note=QLabel("Check this and press Start to test OAK outside production hours. Test counts stay separate; no production emails. With Auto enabled, an overnight test hands over at the next 05:00 Brisbane start.")
        test_note.setWordWrap(True)
        test_note.hide()

        self.record_oak_checkbox = QCheckBox(
            "Record OAK video · annotated 5-minute clips"
        )
        self.record_oak_checkbox.setToolTip("Records analysed OAK frames with tyre boxes, IDs, predicted classes, total and class counts, and line-crossing counters. Saves five-minute MP4 clips plus JSON summaries in data/oak_recordings. Uncheck to stop. This does not change the counting logic.")
        self.record_oak_checkbox.setChecked(False)
        self.record_oak_checkbox.toggled.connect(set_oak_recording)
        source_layout.addWidget(self.record_oak_checkbox)
        self.review_record_status = QLabel("Off · annotated clips are saved in data/oak_recordings")
        self.review_record_status.setWordWrap(True)
        self.review_record_status.setObjectName("helper")
        source_layout.addWidget(self.review_record_status)
        self.overlap_auto_checkbox=QCheckBox('Overlap: automatically add one missed tyre')
        self.overlap_auto_checkbox.setChecked(get_state('overlap_auto_enabled','1')=='1')
        self.overlap_auto_checkbox.setToolTip('65% confidence, three stable observations, one linked OAK count. Adds one unclassified tyre once after tracks leave. Two counts: no addition. Tests/paused/outside hours excluded. Review/reverse automatic corrections below.')
        def toggle_overlap(value):
            set_state('overlap_auto_enabled','1' if value else '0')
            if self.worker is not None:self.worker.overlap_auto_enabled=bool(value)
            self.review_cards.set_enabled(value)
        self.overlap_auto_checkbox.toggled.connect(toggle_overlap)
        reviews_tab.insertWidget(0,self.overlap_auto_checkbox)
        self.auto_training_checkbox=QCheckBox('Optional training recording (extra disk use)')
        if get_state('lean_capture_upgrade','0')!='1':
            set_state('auto_training_recording','0');set_state('lean_capture_upgrade','1')
        self.auto_training_checkbox.setChecked(get_state('auto_training_recording','0')=='1')
        set_auto_training_recording(self.auto_training_checkbox.isChecked())
        self.auto_training_checkbox.setToolTip('Automatic clean 15-minute OAK segments during production, overlap/count event index and clean samples. No extra inference or PC encoding. Stops at 25 GB training folder or below 10 GB free; never deletes footage. Saved in data/oak_training. Manual/test runs excluded.')
        self.auto_training_checkbox.toggled.connect(set_auto_training_recording)
        source_layout.addWidget(self.auto_training_checkbox)
        training_folder=QPushButton('Open automatic training recordings')
        training_folder.clicked.connect(self.open_training_recordings)
        source_layout.addWidget(training_folder)
        self.overlay_mode_combo = QComboBox()
        self.overlay_mode_combo.addItems(["None", "Bounding Boxes"])
        self.overlay_mode_combo.setCurrentText("Bounding Boxes")
        self.overlay_mode_combo.currentTextChanged.connect(
            self.update_overlay_mode)
        self.oak_view_combo = QComboBox()
        self.oak_view_combo.addItems(["Smooth", "Show Boxes"])
        self.oak_view_combo.setToolTip("Smooth: native 640×360 camera video (480×270 with safe launcher). Show Boxes follows original analysed frames.")
        self.oak_view_combo.currentTextChanged.connect(lambda _: self.update_overlay_mode(self.overlay_mode_combo.currentText()))
        source_layout.addWidget(QLabel("OAK viewing mode"))
        source_layout.addWidget(self.oak_view_combo)
        source_layout.addWidget(QLabel("AI detection display (matched view)"))
        source_layout.addWidget(self.overlay_mode_combo)

        self.show_tyre_labels = QCheckBox("Show Tyre Labels")
        self.show_tyre_labels.setChecked(False)
        self.show_tyre_labels.setToolTip(
            "Display tyre classification labels and IDs."
        )
        source_layout.addWidget(self.show_tyre_labels)

        self.show_tyre_labels.toggled.connect(
            self.update_tyre_label_visibility
        )

        self.browse_btn = QPushButton(
            "Choose video file…"
        )
        self.browse_btn.clicked.connect(self.browse)
        source_layout.addWidget(self.browse_btn)

        self.file_lbl = QLabel(
            "No video selected"
        )
        self.file_lbl.setObjectName("helper")
        self.file_lbl.setWordWrap(True)
        source_layout.addWidget(self.file_lbl)

        camera2_card, camera2_layout = self.card("SECOND OAK-D · PREVIEW & COUNT POLICY")
        camera2_note=QLabel("Camera 2 runs a 480×270 preview at 5 fps with no AI inference, tracking, recording, or database writes. It verifies the second angle; Camera 1 remains the sole source of production counts until both views are physically calibrated.")
        camera2_note.setWordWrap(True);camera2_note.setObjectName("helper");camera2_layout.addWidget(camera2_note)
        self.camera2_devices=QComboBox();self.camera2_devices.setEditable(True);self.camera2_devices.setInsertPolicy(QComboBox.NoInsert)
        saved_mxid=get_state("secondary_oak_mxid","")
        if saved_mxid:self.camera2_devices.addItem(saved_mxid,saved_mxid)
        camera2_layout.addWidget(self.camera2_devices)
        camera2_buttons=QHBoxLayout()
        camera2_scan=QPushButton("Find OAK cameras")
        camera2_scan.clicked.connect(self.scan_secondary_cameras)
        self.camera2_connect_btn=QPushButton("Connect Camera 2")
        self.camera2_connect_btn.clicked.connect(self.connect_secondary_camera)
        camera2_disconnect=QPushButton("Disconnect")
        camera2_disconnect.clicked.connect(self.disconnect_secondary_camera)
        camera2_buttons.addWidget(camera2_scan);camera2_buttons.addWidget(self.camera2_connect_btn);camera2_buttons.addWidget(camera2_disconnect)
        camera2_layout.addLayout(camera2_buttons)
        source_tab.addWidget(source_card)
        source_tab.addWidget(camera2_card)
        source_tab.addStretch()

        foreign_card, foreign_layout = self.card("FOREIGN OBJECT DETECTOR · FOUR-CLASS OAK MODEL")
        alert_review_button=QPushButton('Review false alerts / confirmed foreign objects')
        alert_review_button.clicked.connect(self.open_classification_reviews)
        foreign_layout.addWidget(alert_review_button)
        self.foreign_switch=QCheckBox("Enable foreign detector")
        self.foreign_switch.setChecked(foreign_enabled_at_startup(DB))
        self.foreign_switch.toggled.connect(self.foreign_enabled_changed)
        foreign_layout.addWidget(self.foreign_switch)
        apply_camera = QPushButton("Apply camera settings / reconnect OAK")
        def reconnect_camera():
            self.foreign_recovery_hold = False
            if self.worker is not None:
                self.worker.stop()
            self.auto_retry_at = time.monotonic() + 2
        apply_camera.clicked.connect(reconnect_camera)
        foreign_layout.addWidget(apply_camera)
        self.conveyor_stop_status = QLabel("Conveyor stop: not armed")
        self.conveyor_stop_status.setWordWrap(True)
        self.conveyor_stop_result.connect(self.conveyor_stop_status.setText)
        foreign_layout.addWidget(self.conveyor_stop_status)
        self.conveyor_stop_arm = QCheckBox("Arm commissioned conveyor stop output")
        self.conveyor_stop_arm.setChecked(False)
        self.conveyor_stop_arm.toggled.connect(self.set_conveyor_stop_armed)
        foreign_layout.addWidget(self.conveyor_stop_arm)
        bench_demo=QPushButton("Simulate stop request (no relay output)")
        bench_demo.clicked.connect(lambda: self.conveyor_stop_status.setText(stop_request({"mode":"simulation"})))
        foreign_layout.addWidget(bench_demo)
        self.conveyor_stop_lock=threading.Lock()
        foreign_layout.addWidget(QLabel("Four-class OAK detector. Changes to enable/disable apply when the camera reconnects."))
        self.foreign_status_lbl=QLabel("Ready for next start" if self.foreign_switch.isChecked() else "Disabled")
        foreign_layout.addWidget(self.foreign_status_lbl)
        self.foreign_conf=QSlider(Qt.Horizontal);self.foreign_conf.setRange(30,95)
        self.foreign_conf.setValue(int(get_state("foreign_confidence","55")))
        self.foreign_conf_lbl=QLabel()
        self.foreign_every=QSlider(Qt.Horizontal);self.foreign_every.setRange(1,20)
        self.foreign_every.setValue(int(get_state("foreign_every","5")))
        self.foreign_every_lbl=QLabel()
        foreign_layout.addWidget(self.foreign_conf_lbl);foreign_layout.addWidget(self.foreign_conf)
        foreign_layout.addWidget(self.foreign_every_lbl);foreign_layout.addWidget(self.foreign_every)
        self.region_sliders=[]
        for key,title,default in [("top","Region top",3),("bottom","Region bottom",98),
                                  ("left","Region bottom-left",18),("right","Region bottom-right",82)]:
            label=QLabel();slider=QSlider(Qt.Horizontal);slider.setRange(0,100)
            slider.setValue(int(get_state("foreign_region_"+key,str(default))))
            self.region_sliders.append((key,title,label,slider))
            foreign_layout.addWidget(label);foreign_layout.addWidget(slider)
            slider.valueChanged.connect(self.save_foreign_settings)
        self.foreign_conf.valueChanged.connect(self.save_foreign_settings)
        self.foreign_every.valueChanged.connect(self.save_foreign_settings)
        self.foreign_roi_hint=QLabel()
        self.foreign_roi_hint.setWordWrap(True)
        foreign_layout.addWidget(self.foreign_roi_hint)
        self.save_foreign_settings()
        email_note=QLabel("Foreign alerts use the existing Gmail sender and recipient settings. Set foreign_alert_recipient in the app's email_config.ini; leave it blank to use recipient_email.")
        email_note.setWordWrap(True)
        foreign_layout.addWidget(email_note)
        admin_btn=QPushButton("Set / change admin password")
        admin_btn.clicked.connect(self.configure_alarm_admin);foreign_layout.addWidget(admin_btn)
        incidents_btn=QPushButton("Open incident records")
        incidents_btn.clicked.connect(lambda:os.startfile(str(DATA/"foreign_incidents")) if sys.platform=="win32" else None)
        (DATA/"foreign_incidents").mkdir(exist_ok=True)
        foreign_layout.addWidget(incidents_btn)
        foreign_tab.addWidget(foreign_card);foreign_tab.addStretch()

        line_card, line_layout = self.card(
            "02  COUNTING CONFIGURATION"
        )

        self.dir_combo = QComboBox()
        self.dir_combo.addItems(
            [
                "Bottom to Top",
                "Top to Bottom",
            ]
        )
        self.dir_combo.setCurrentText(
            "Bottom to Top"
        )
        line_layout.addWidget(
            QLabel("Crossing direction")
        )
        line_layout.addWidget(self.dir_combo)
        self.line_mode = QComboBox()
        self.line_mode.addItem("Diagonal · start left → end right", "zigzag")
        self.line_mode.addItem("Diagonal · end left → start right", "zigzag_reverse")
        self.line_mode.addItem("Three horizontal lines", "horizontal")
        self.line_mode.setCurrentIndex(max(0,self.line_mode.findData(get_state("count_geometry","zigzag"))))
        self.line_mode.currentIndexChanged.connect(self.count_geometry_changed)
        self.dir_combo.currentTextChanged.connect(self.count_geometry_changed)
        line_layout.addWidget(self.show_fixed_lines)
        self.show_fixed_lines.show()
        line_layout.addWidget(QLabel("Count geometry"))
        line_layout.addWidget(self.line_mode)
        self.top_line_slider=QSlider(Qt.Horizontal);self.top_line_slider.setRange(5,83)
        self.bottom_line_slider=QSlider(Qt.Horizontal);self.bottom_line_slider.setRange(17,95)
        try:
            top=round(float(get_state("top_line_ratio",".22"))*100)
            bottom=round(float(get_state("bottom_line_ratio",".78"))*100)
            if not 5<=top<=bottom-12<=83 or bottom>95:top,bottom=22,78
        except (ValueError,TypeError):top,bottom=22,78
        self.top_line_slider.setValue(top);self.bottom_line_slider.setValue(bottom)
        self.bounds_label=QLabel()
        line_layout.addWidget(self.bounds_label)
        line_layout.addWidget(QLabel("Top horizontal line"));line_layout.addWidget(self.top_line_slider)
        line_layout.addWidget(QLabel("Bottom horizontal line"));line_layout.addWidget(self.bottom_line_slider)
        self.top_line_slider.valueChanged.connect(self.count_bounds_changed)
        self.bottom_line_slider.valueChanged.connect(self.count_bounds_changed)
        self.left_span_slider=QSlider(Qt.Horizontal);self.left_span_slider.setRange(0,90)
        self.right_span_slider=QSlider(Qt.Horizontal);self.right_span_slider.setRange(10,100)
        try:
            left=round(float(get_state("line_left_ratio","0"))*100)
            right=round(float(get_state("line_right_ratio","1"))*100)
            if not 0<=left<=right-10<=90:left,right=0,100
        except (ValueError,TypeError):left,right=0,100
        self.left_span_slider.setValue(left);self.right_span_slider.setValue(right)
        self.span_label=QLabel()
        line_layout.addWidget(self.span_label)
        line_layout.addWidget(QLabel("Conveyor left edge"));line_layout.addWidget(self.left_span_slider)
        line_layout.addWidget(QLabel("Conveyor right edge"));line_layout.addWidget(self.right_span_slider)
        self.left_span_slider.valueChanged.connect(self.count_span_changed)
        self.right_span_slider.valueChanged.connect(self.count_span_changed)
        line_layout.addWidget(QLabel("Diagonal joins the horizontal start/end lines. Middle position applies only to horizontal mode. Changing geometry clears crossing positions, not committed counts."))

        conf_row = QHBoxLayout()
        conf_row.addWidget(
            QLabel("Detection sensitivity")
        )
        conf_row.addStretch()

        self.conf_lbl = QLabel("35%")
        self.conf_lbl.setObjectName("settingValue")
        conf_row.addWidget(self.conf_lbl)
        line_layout.addLayout(conf_row)

        self.conf = QSlider(Qt.Horizontal)
        self.conf.setRange(20, 80)
        self.conf.setValue(35)
        self.conf.valueChanged.connect(
            lambda value: self.conf_lbl.setText(
                f"{value}%"
            )
        )
        line_layout.addWidget(self.conf)
        self.size_trial_checkbox=QCheckBox("3-class OAK classifier · production trial")
        self.size_trial_checkbox.setChecked(get_state('three_class_size_trial','1')=='1')
        self.size_trial_checkbox.setToolTip('OAK MobileNetV2 classifier, trained on provisional 1180 mm belt size labels: Passenger below680 mm, SUV680–759 mm, Heavy4x4>=760 mm. Small tyres are Passenger. Two confident classifications required; otherwise Passenger. Original OAK vote and previous size-rule result retained observe-only in AI Review. No additional snapshots or PC AI inference. Disable to use original OAK labels for new counts.')
        def size_trial_change(checked):
            set_state('three_class_size_trial','1' if checked else '0')
            if getattr(self,'worker',None) is not None:
                self.worker.pending_size_trial=bool(checked and self.worker.source_kind=='oak')
        self.size_trial_checkbox.toggled.connect(size_trial_change)
        line_layout.addWidget(self.size_trial_checkbox)
        line_layout.addWidget(QLabel("Belt size assist · experimental"))
        self.belt_enabled = QCheckBox("Use belt-width size support (check camera calibration)")
        self.belt_enabled.setChecked(False)
        if get_state('classification_review_setup','0') != '1':
            self.belt_enabled.setChecked(False)
            set_state('belt_size_enabled','0');set_state('belt_size_observe','1')
            set_state('classification_review_setup','1')
        self.belt_enabled.hide()
        self.belt_observe = QCheckBox("Observe only: display estimates, keep visual classification")
        self.belt_observe.setChecked(get_state("belt_size_observe", "1") == "1")
        self.belt_observe.hide()
        self.belt_mode=QComboBox()
        self.belt_mode.addItem('Compare only (recommended)', 'compare')
        self.belt_mode.addItem('Use size assistance for weak votes', 'assist')
        self.belt_mode.addItem('Off — original classifier only', 'off')
        self.belt_mode.setEnabled(False)
        self.belt_mode.setToolTip('Live size classification retired to reduce background load; original OAK classification is used.')
        initial_mode='off' if not self.belt_enabled.isChecked() else 'compare' if self.belt_observe.isChecked() else 'assist'
        self.belt_mode.setCurrentIndex(self.belt_mode.findData(initial_mode));line_layout.addWidget(self.belt_mode)
        self.belt_mode.currentIndexChanged.connect(self.change_belt_review_mode)
        review_button=QPushButton('Open daily comparison and alert reviews')
        review_button.clicked.connect(self.open_classification_reviews);line_layout.addWidget(review_button)
        self.belt_edge_preview=QCheckBox('Show belt edges for setup')
        self.belt_edge_preview.toggled.connect(self.update_belt_edge_preview);line_layout.addWidget(self.belt_edge_preview)
        advanced_button=QPushButton('Advanced belt-edge setup')
        advanced_button.clicked.connect(self.open_belt_edge_setup);line_layout.addWidget(advanced_button)
        self.belt_width = QSpinBox(); self.belt_width.setRange(600,2000)
        self.belt_width.setSuffix(" mm")
        self.belt_width.setValue(confirmed_site_width(get_state, set_state))
        line_layout.addWidget(QLabel("Usable inside belt width"));line_layout.addWidget(self.belt_width)
        self.belt_edges = []
        for key,title,default in [("left_top","Left edge at picture top",44),
                ("right_top","Right edge at picture top",61),
                ("left_bottom","Left edge at picture bottom",21.5),
                ("right_bottom","Right edge at picture bottom",77.5)]:
            control=QSpinBox();control.setRange(0,1000);control.setSuffix(" / 1000 picture width")
            try: control.setValue(int(get_state("belt_size_"+key,str(round(default*10)))))
            except (ValueError,TypeError): control.setValue(round(default*10))
            control.hide()
            self.belt_edges.append((key,control))
        note=QLabel("Live belt-size trials are disabled to reduce PC load. Original OAK classification is used. The confirmed 1180 mm belt calibration is retained for offline tests and future review.")
        note.setWordWrap(True);line_layout.addWidget(note)
        for control in [self.belt_enabled,self.belt_observe]:
            control.toggled.connect(self.update_belt_size_settings)
        for control in [self.belt_width]+[c for _,c in self.belt_edges]:
            control.valueChanged.connect(self.update_belt_size_settings)


        try:
            saved_position = int(
                float(get_state("line_ratio", "0.59"))
                * 100
            )
        except (ValueError, TypeError):
            saved_position = 59

        try:
            saved_angle = int(
                get_state("line_angle", "0")
            )
        except (ValueError, TypeError):
            saved_angle = 0

        try:
            saved_length = round(
                float(
                    get_state("line_length", "1.0")
                ) * 100
            )
        except (ValueError, TypeError):
            saved_length = 100

        self.line_pos = QSlider(Qt.Horizontal)
        self.line_pos.setRange(26, 74)
        self.line_pos.setValue(
            max(10, min(90, saved_position))
        )

        self.line_angle = QSlider(Qt.Horizontal)
        self.line_angle.setRange(-30, 30)
        self.line_angle.setValue(0)
        self.line_angle.setRange(0, 0)

        self.line_length = QSlider(Qt.Horizontal)
        self.line_length.setRange(10, 100)
        self.line_length.setValue(100)
        self.line_length.setRange(100, 100)

        middle_control = QSlider(Qt.Horizontal)
        self.middle_control = middle_control
        middle_control.setRange(26,74)
        middle_control.setValue(self.line_pos.value())
        middle_control.setMaximumWidth(180)
        middle_control.valueChanged.connect(self.line_pos.setValue)
        self.line_pos.valueChanged.connect(middle_control.setValue)
        self.geometry_label=QLabel("Diagonal")
        self.geometry_label.setObjectName("geometryBadge")
        run_row.addStretch()
        run_row.addWidget(self.geometry_label)
        self.geometry_label.hide()
        self.video_test_stop_btn=QPushButton("Stop test")
        self.video_test_stop_btn.clicked.connect(self.stop_video_test)
        self.video_test_stop_btn.hide();run_row.addWidget(self.video_test_stop_btn)
        middle_control.hide()
        self.line_pos_lbl = QLabel()
        self.line_angle_lbl = QLabel()
        self.line_length_lbl = QLabel()

        for heading, slider, value_label in (
            (
                "Middle line — position",
                self.line_pos,
                self.line_pos_lbl,
            ),
            (
                "Count line — ANGLE",
                self.line_angle,
                self.line_angle_lbl,
            ),
            (
                "Count line — LENGTH",
                self.line_length,
                self.line_length_lbl,
            ),
        ):
            line_layout.addWidget(
                QLabel(heading)
            )
            line_layout.addWidget(slider)
            line_layout.addWidget(value_label)
            slider.valueChanged.connect(
                self.line_changed
            )

        line_buttons = QHBoxLayout()
        up = QPushButton("▲ UP")
        down = QPushButton("▼ DOWN")
        reset = QPushButton("RESET LINE")

        up.clicked.connect(
            lambda: self.line_pos.setValue(
                max(10, self.line_pos.value() - 1)
            )
        )
        down.clicked.connect(
            lambda: self.line_pos.setValue(
                min(90, self.line_pos.value() + 1)
            )
        )
        reset.clicked.connect(self.reset_line)

        self.line_buttons = [up, down, reset]
        for button in self.line_buttons:
            line_buttons.addWidget(button)

        line_layout.addLayout(line_buttons)
        line_tab.addWidget(line_card)

        hint = QLabel(
            "Stop counting to adjust the line. "
            "Drag the yellow count line to move it; drag either end "
            "to shorten or tilt it. Each tracked ID counts once when it crosses "
            "the line in the selected direction."
        )
        hint.setWordWrap(True)
        line_tab.addWidget(hint)
        line_tab.addStretch()

        reports_card, reports_layout = self.card(
            "3  RUN & REPORT"
        )

        export_btn = QPushButton(
            "Export today's results"
        )
        export_btn.clicked.connect(
            self.export_results
        )

        self.reset_btn = QPushButton(
            "Reset session totals"
        )
        self.reset_btn.clicked.connect(
            self.reset_session
        )

        recordings_btn = QPushButton(
            "Open OAK recordings folder"
        )
        recordings_btn.clicked.connect(
            self.open_oak_recordings
        )

        supervisor_btn = QPushButton("Supervisor No Count Reports")
        supervisor_btn.setToolTip("View supervisor replies, outstanding incidents and comments")
        supervisor_btn.clicked.connect(self.open_supervisor_reports)
        reports_layout.addWidget(supervisor_btn)
        self.backup_status=QLabel("Automatic local backups · Waiting for first check")
        self.backup_status.setWordWrap(True)
        reports_layout.addWidget(self.backup_status)
        backup_folder_btn=QPushButton("Open private backup folder")
        backup_folder_btn.clicked.connect(self.open_backup_folder)
        reports_layout.addWidget(backup_folder_btn)


        self.management_report_status=QLabel("Daily PDF + CSV emailed after 17:05; Friday adds the weekly briefing.")
        self.management_report_status.setWordWrap(True)
        self.management_report_ready.connect(self.management_report_finished)
        self.management_daily_btn=QPushButton("Export today's management PDF + CSV")
        self.management_weekly_btn=QPushButton("Export this week's management PDF + CSV")
        self.management_daily_btn.clicked.connect(lambda:self.export_management_report(False))
        self.management_weekly_btn.clicked.connect(lambda:self.export_management_report(True))
        reports_layout.addWidget(self.management_daily_btn)
        reports_layout.addWidget(self.management_weekly_btn)
        reports_layout.addWidget(self.management_report_status)
        from web_dashboard import Publisher
        self._web_publisher=Publisher(PRIVATE_CONFIG_DIR / "web_dashboard.json")
        self.web_connect_btn=QPushButton("Web dashboard: Load connection file")
        self.web_connect_btn.clicked.connect(self.load_web_connection)
        self.web_enabled=QCheckBox("Share view-only statistics online (every 10 seconds)")
        self.web_enabled.setChecked(bool(self._web_publisher.config and self._web_publisher.config['enabled']))
        self.web_enabled.toggled.connect(self.toggle_web_sharing)
        from web_dashboard import ImagePublisher
        self._web_image_publisher=ImagePublisher(self._web_publisher)
        self.web_image_enabled=QCheckBox("Share operator dashboard snapshot publicly (every 5 minutes)")
        self.web_image_enabled.setToolTip("Includes the conveyor preview and production figures. Admin panels are excluded. Anyone with the dashboard link can see it.")
        self.web_image_enabled.setChecked(bool(self._web_publisher.config and self._web_publisher.config.get('snapshot_enabled')))
        self.web_image_enabled.toggled.connect(self.toggle_web_snapshot)
        reports_layout.addWidget(self.web_image_enabled)
        self.web_image_status=QLabel(self._web_image_publisher.status)
        self.web_image_status.setWordWrap(True)
        reports_layout.addWidget(self.web_image_status)
        self.web_status=QLabel(self._web_publisher.status)
        self.web_status.setWordWrap(True)
        reports_layout.addWidget(self.web_connect_btn)
        reports_layout.addWidget(self.web_enabled)
        reports_layout.addWidget(self.web_status)
        web_link=QLabel('<a href="https://tyretrack-production-live.astute-loom-2153.chatgpt.site">Open web dashboard</a>')
        web_link.setOpenExternalLinks(True)
        reports_layout.addWidget(web_link)
        self._web_status_timer=QTimer(self)
        self._web_status_timer.timeout.connect(lambda:self.web_status.setText(self._web_publisher.status))
        self._web_status_timer.timeout.connect(lambda:self.web_image_status.setText(self._web_image_publisher.status))
        self._web_status_timer.start(2000)

        reports_layout.addWidget(export_btn)
        reports_layout.addWidget(
            self.reset_btn
        )
        reports_layout.addWidget(
            recordings_btn
        )

        reports_tab.addWidget(reports_card)
        reports_tab.addStretch()

        best_card, best_layout = self.card(
            "BEST COMPLETED PRODUCTION HOUR"
        )
        self.best_hour_period = QLabel()
        self.best_hour_total = QLabel()
        self.best_hour_types = QLabel(
            "OAK tyre counts only"
        )

        for label in (
            self.best_hour_period,
            self.best_hour_total,
            self.best_hour_types,
        ):
            label.setWordWrap(True)
            best_layout.addWidget(label)

        hours_tab.addWidget(best_card)

        lowest_card, lowest_layout = self.card(
            "LOWEST COMPLETED PRODUCTION HOUR"
        )
        self.lowest_hour_period = QLabel()
        self.lowest_hour_total = QLabel()
        self.lowest_hour_note = QLabel(
            "OAK tyre counts only; "
            "zero-count hours excluded"
        )

        for label in (
            self.lowest_hour_period,
            self.lowest_hour_total,
            self.lowest_hour_note,
        ):
            label.setWordWrap(True)
            lowest_layout.addWidget(label)

        hours_tab.addWidget(lowest_card)
        hours_tab.addStretch()

        # Wrap control descriptions and allow pages to fit their actual viewport.
        # Long text must not force an oversized page behind a hidden scrollbar.
        for page_index in range(tabs.count()):
            page_scroll = tabs.widget(page_index)
            host = page_scroll.widget()
            host.setMinimumWidth(0)
            host.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            for frame in host.findChildren(QFrame):
                frame.setMinimumWidth(0)
                frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            for label in host.findChildren(QLabel):
                label.setWordWrap(True)
                label.setMinimumWidth(0)
                label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            for control in host.findChildren(QComboBox) + host.findChildren(QPushButton) + host.findChildren(QCheckBox):
                control.setMinimumWidth(0)
                control.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.line_changed()
        self.count_geometry_changed()
        self.count_bounds_changed()
        self.count_span_changed()
        self.update_source_status()

        self.setStyleSheet(
            """
            QMainWindow,QWidget{
                background:#101b20;color:#f2f6f4;
                font-family:Segoe UI;font-size:14px
            }
            #brand{
                font-size:21px;font-weight:800;
                color:#ffffff;letter-spacing:1px
            }
            #subtitle,#helper,#footer{
                color:#a8bdb7;font-size:12px
            }
            #health{
                color:#8de2a4;font-weight:800;
                padding:9px 15px;background:#183c32;
                border:1px solid #36795d;
                border-radius:12px
            }
            #card{
                background:#1b2d32;
                border:1px solid #2d4050;
                border-radius:14px
            }
            #cardTitle{
                font-size:13px;font-weight:800;
                color:#a9bfd0
            }
            #metric{
                background:#172633;
                border:1px solid #38535a;
                border-radius:12px
            }
            #metricName{
                color:#c2d3ce;font-size:10px;
                font-weight:800
            }
            #metricValue{
                font-size:22px;font-weight:900;
                color:#f7fbff
            }
            #settingValue{
                color:#9ce6aa;font-weight:800
            }
            QPushButton{
                background:#284047;
                border:1px solid #45666a;
                border-radius:9px;padding:10px;
                font-weight:700;text-align:center
            }
            QPushButton:hover{background:#315066}
            QPushButton:disabled{
                color:#819793;background:#202f34;
                border-color:#34464b
            }
            #start{
                background:#287a49;
                border-color:#78c67e;
                color:white;font-size:17px;
                padding:8px
            }
            #start:hover{background:#35945a}
            #stop{
                background:#772f37;
                border-color:#a8535c;
                color:white;font-size:15px;
                padding:8px
            }
            QTabWidget::pane{
                border:1px solid #38535a;
                border-radius:8px
            }
            QTabBar::tab{
                background:#1b2d32;color:#c2d3ce;
                padding:4px 5px;
                font-size:10px;
                min-height:18px
            }
            QTabBar::tab:selected{
                background:#284047;
                color:#9ce6aa
            }
            QComboBox{
                background:#16282c;
                border:1px solid #45666a;
                border-radius:7px;padding:8px
            }
            QSlider::groove:horizontal{
                height:6px;background:#395458;
                border-radius:3px
            }
            QSlider::handle:horizontal{
                background:#9add8b;width:18px;
                margin:-6px 0;border-radius:9px
            }
            #status{
                background:#1b2d32;
                border:1px solid #38535a;
                border-radius:9px;padding:8px;
                color:#edf4f0;font-weight:600
            }
            """
        )

    def apply_2070_theme(self):
        self.setStyleSheet(self.styleSheet()+"""
            QMainWindow,QWidget {background:#0c0f13;color:#edf1f4;font-family:'Segoe UI';font-size:12px;}
            #brand {color:#f7f8fa;font-size:24px;font-weight:900;letter-spacing:3px;}
            #subtitle {color:#b0bbc4;font-size:10px;letter-spacing:2px;}
            #metricRail {background:transparent;border:none;}
            #railHeading {font-size:9px;letter-spacing:2px;color:#aab5be;padding:2px;}
            #metric {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #242c32,stop:1 #1b2228);border:1px solid #8a949e;border-radius:9px;}
            #metricName {font-size:11px;color:#f1f4f7;letter-spacing:1px;font-weight:800;background:transparent;}
            #metricValue {font:700 23px 'Consolas';color:#f7f8fa;background:transparent;}
            #cameraViewport {border:1px solid #58636c;border-radius:10px;background:#090c0f;}
            #transport {color:#e8edf1;letter-spacing:2px;font:700 10px 'Consolas';padding:3px 0;}
            #geometryBadge {color:#ad95ff;font:700 11px 'Consolas';padding:5px;}
            #status {background:#171c22;color:#d9e0e5;border:1px solid #56636d;border-radius:6px;font-size:11px;padding:5px;}
            #health {background:#17291e;border:1px solid #3ba95b;border-radius:7px;color:#76e48d;padding:7px 12px;font-size:11px;}
            QPushButton {background:#2b353d;color:#edf1f4;border:1px solid #687781;border-radius:6px;padding:7px 10px;font-size:12px;font-weight:700;}
            QPushButton:hover {background:#3a4851;border-color:#f1f4f7;color:#ffffff;}
            #start {background:#15863e;border:1px solid #53ce72;color:#ffffff;font-size:14px;padding:8px 12px;}
            #stop {background:#a3292e;border:1px solid #e25458;color:#ffffff;font-size:14px;padding:8px 12px;}
            QProgressBar {border:0;background:#252d33;border-radius:2px;}
            QProgressBar::chunk {background:#f1f4f7;border-radius:2px;}
            QLineEdit,QComboBox {background:#171c22;border:1px solid #66747e;border-radius:5px;padding:7px;color:#edf1f4;}
        """)

        self.counters_panel.setStyleSheet("""
            QFrame#metric {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #252b32,stop:1 #11151a);border:1px solid #8a949e;border-radius:9px;}
            QLabel {background:transparent;border:none;}
            QLabel#metricName {color:#f1f4f7;font-size:12px;letter-spacing:1px;font-weight:800;}
            QLabel#railHeading {color:#aab5be;font-size:9px;letter-spacing:2px;}
        """)
        self.stats_scroll.viewport().setStyleSheet("background:#0c0f13;")
        self.stats_scroll.setStyleSheet("""
            QScrollArea {border:none;background:#0c0f13;}
            #metricRail {background:#0c0f13;border:none;}
            QFrame#metric {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #252b32,stop:1 #11151a);border:1px solid #8a949e;border-radius:9px;}
            QLabel {background:transparent;border:none;color:#edf1f4;}
            #metricName {font-size:11px;color:#f1f4f7;letter-spacing:1px;font-weight:800;}
            #metricValue {font:700 23px 'Consolas';color:#f7f8fa;}
            #railHeading {font-size:9px;letter-spacing:2px;color:#aab5be;}
            QScrollBar:vertical {background:#171c22;width:9px;}
            QScrollBar::handle:vertical {background:#687781;min-height:24px;border-radius:4px;}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
        """)

    def count_geometry_changed(self, _index=None):
        mode=self.line_mode.currentData()
        set_state("count_geometry",mode)
        horizontal=mode=="horizontal"
        self.video.count_mode=mode;self.video.belt_direction=getattr(self,"_video_test_direction",self.dir_combo.currentText()) if self.offline_testing else self.dir_combo.currentText();self.video.update()
        self.geometry_label.setText("Middle" if horizontal else "Diagonal ↗" if mode=="zigzag" else "Diagonal ↘")
        self.line_pos.setEnabled(horizontal)
        self.middle_control.setEnabled(horizontal)
        self.middle_control.setToolTip("Only used for horizontal middle line" if not horizontal else "Adjust middle line")
        if self.worker is not None and self.worker.isRunning():
            self.worker.pending_line_mode=mode

    def toggle_bounds_edit(self, enabled):
        self.video.bounds_editable=enabled
        self.video.belt_direction=getattr(self,"_video_test_direction",self.dir_combo.currentText()) if self.offline_testing else self.dir_combo.currentText()
        self.video.count_mode=self.video_test_mode.currentData() if self.offline_testing and self.video_test_dialog is not None else self.line_mode.currentData()
        self.edit_bounds_btn.setText("Lock lines" if enabled else "Adjust lines")
        if enabled:
            self._fixed_visibility_before_edit=self.show_fixed_lines.isChecked()
            self.show_fixed_lines.setChecked(True)
        else:self.show_fixed_lines.setChecked(getattr(self,"_fixed_visibility_before_edit",False))
        self.video.update()

    def drag_bounds_changed(self, top, bottom):
        for slider in (self.top_line_slider,self.bottom_line_slider):slider.blockSignals(True)
        self.top_line_slider.setRange(5,round(bottom*100)-12)
        self.bottom_line_slider.setRange(round(top*100)+12,95)
        self.top_line_slider.setValue(round(top*100));self.bottom_line_slider.setValue(round(bottom*100))
        for slider in (self.top_line_slider,self.bottom_line_slider):slider.blockSignals(False)
        self.count_bounds_changed()

    def count_bounds_changed(self, _value=None):
        top=self.top_line_slider.value()/100;bottom=self.bottom_line_slider.value()/100
        self.top_line_slider.setMaximum(self.bottom_line_slider.value()-12)
        self.bottom_line_slider.setMinimum(self.top_line_slider.value()+12)
        self.bounds_label.setText(f"Top {top:.0%} · bottom {bottom:.0%} · diagonal stays connected")
        self.video.top_ratio=top;self.video.bottom_ratio=bottom;self.video.update()
        low,high=round(top*100)+4,round(bottom*100)-4
        middle=max(low,min(high,self.line_pos.value()))
        for slider in (self.line_pos,self.middle_control):
            slider.blockSignals(True);slider.setRange(low,high);slider.setValue(middle);slider.blockSignals(False)
        self.line_changed()
        if self.worker is not None and self.worker.isRunning():self.worker.pending_bounds=(top,bottom)
        set_state("top_line_ratio",top);set_state("bottom_line_ratio",bottom)
        self.write_replay_geometry_request()

    def drag_span_changed(self, left, right):
        for slider in (self.left_span_slider,self.right_span_slider):slider.blockSignals(True)
        self.left_span_slider.setRange(0,round(right*100)-10)
        self.right_span_slider.setRange(round(left*100)+10,100)
        self.left_span_slider.setValue(round(left*100));self.right_span_slider.setValue(round(right*100))
        for slider in (self.left_span_slider,self.right_span_slider):slider.blockSignals(False)
        self.count_span_changed()

    def count_span_changed(self, _value=None):
        left=self.left_span_slider.value()/100;right=self.right_span_slider.value()/100
        self.left_span_slider.setMaximum(self.right_span_slider.value()-10)
        self.right_span_slider.setMinimum(self.left_span_slider.value()+10)
        self.span_label.setText(f"Left {left:.0%} · right {right:.0%} · line length {right-left:.0%}")
        self.video.left_ratio=left;self.video.right_ratio=right;self.video.update()
        set_state("line_left_ratio",left);set_state("line_right_ratio",right)
        if self.worker is not None and self.worker.isRunning():self.worker.pending_span=(left,right)
        self.write_replay_geometry_request()

    def write_replay_geometry_request(self):
        output=getattr(self,"_replay_output",None);process=getattr(self,"_replay_process",None)
        if self.offline_testing and output is not None and process is not None and process.poll() is None:
            import json
            request=dict(top=self.top_line_slider.value()/100,bottom=self.bottom_line_slider.value()/100,
                         middle=self.line_pos.value()/100,left=self.left_span_slider.value()/100,right=self.right_span_slider.value()/100)
            try:
                temporary=output/"geometry.tmp";temporary.write_text(json.dumps(request),encoding="utf-8")
                os.replace(temporary,output/"geometry.request.json")
            except OSError:pass

    def start_logic_test(self):
        if self.worker is None or not self.worker.isRunning():
            QMessageBox.information(self,"Count test","Wait for the OAK connection first.")
            return
        self.logic_test_result = ThreeLineCounter(self.worker.direction,mode=self.worker.three_line.mode)
        self.logic_test_result.set_bounds(self.worker.three_line.top_ratio,self.worker.three_line.bottom_ratio)
        self.logic_test_result.set_span(self.worker.three_line.left_ratio,self.worker.three_line.right_ratio)
        self.logic_test_started = brisbane_now().isoformat()
        self.logic_test_finished = None
        self.worker.logic_test_counter = self.logic_test_result
        self.refresh_logic_test()

    def stop_logic_test(self):
        if self.worker is not None:
            self.worker.logic_test_counter = None
        if self.logic_test_result is not None:
            self.logic_test_finished = brisbane_now().isoformat()
        self.refresh_logic_test()

    def logic_test_report(self):
        c=self.logic_test_result
        if c is None:
            return None
        try:
            expected=int(self.hand_count.text())
            if expected < 0: expected=None
        except ValueError:
            expected=None
        return dict(started=self.logic_test_started,finished=self.logic_test_finished,
                    source="live OAK shadow test",production_totals_modified_by_test=False,
                    middle_ratio=self.line_pos.value()/100,
                    count_geometry=c.mode,top_ratio=c.top_ratio,bottom_ratio=c.bottom_ratio,left_ratio=c.left_ratio,right_ratio=c.right_ratio,
                    crossings=dict(zip(("start","middle","end"),c.crossings)),
                    recovered_middle=c.recoveries[1],recovered_end=c.recoveries[2],
                    final_unique_total=c.total,hand_count=expected,
                    difference=c.total-expected if expected is not None else None)

    def refresh_logic_test(self):
        process=getattr(self,"_replay_process",None)
        if process is not None and process.poll() is not None:
            output=self._replay_output
            summary=f"Video test {'completed' if process.returncode==0 else 'failed; inspect replay_log.txt'}. Results: {output}"
            if process.returncode==0 and (output/"mode_comparison.json").is_file():
                import json
                results=json.loads((output/"mode_comparison.json").read_text())["results"]
                summary += "\n"+"\n".join(f"{dict(horizontal='Horizontal',zigzag='Diagonal',zigzag_reverse='Mirrored diagonal').get(mode,mode)}: {row['final_unique_total']} tyres · difference {row['difference']}" for mode,row in results.items())
                if self.video_test_cancelled:summary += "\nStopped early: totals cover only the processed section; full-video hand count comparison is invalid."
            self.simulation_summary.setText(summary)
            if self.video_test_dialog is not None:self.video_test_status.setText(summary)
            self.poll_video_test_preview()
            self.test_transport.setText("VIDEO TEST / " + ("STOPPED EARLY" if self.video_test_cancelled else "COMPLETE" if process.returncode==0 else "FAILED") + " · open Video Test for comparison")
            self.video_test_stop_btn.hide()
            self.health.setText("● TEST COMPLETE" if process.returncode==0 else "● TEST FAILED")
            if process.returncode==0 and not self.video_test_cancelled:self.test_progress.setValue(1000)
            self.status_lbl.setText(summary.split("\n")[0])
            self._replay_process=None
        report=self.logic_test_report()
        if report is None:return
        cross=report['crossings']
        active=self.worker is not None and self.worker.isRunning() and self.worker.logic_test_counter is self.logic_test_result
        label="LIVE SHADOW TEST" if active else "STOPPED TEST"
        self.test_summary.setText(f"{label}\nStart: {cross['start']} · Middle: {cross['middle']} · End: {cross['end']}\nRecovered at middle: {report['recovered_middle']} · end: {report['recovered_end']}\nFINAL UNIQUE TOTAL: {report['final_unique_total']}\nHand count: {report['hand_count']} · Difference: {report['difference']}")

    def export_logic_test(self):
        report=self.logic_test_report()
        if report is None:return
        path,_=QFileDialog.getSaveFileName(self,"Save count-logic test",str(REPORTS/"count_logic_test.json"),"JSON (*.json)")
        if path:
            import json
            Path(path).write_text(json.dumps(report,indent=2),encoding="utf-8")

    def launch_offline_replay(self):
        self.open_video_test()

    def open_video_test(self):
        if self.video_test_dialog is not None:
            self.video_test_dialog.show();self.video_test_dialog.raise_();return
        dialog=QDialog(self);dialog.setWindowTitle("Video Upload Test · no OAK required")
        dialog.resize(620,440);layout=QVBoxLayout(dialog)
        note=QLabel("Choose a saved conveyor video. Testing pauses OAK connection attempts and counting; production totals and reports are not changed by video counts. All three geometries use the same detections.")
        note.setWordWrap(True);layout.addWidget(note)
        self.video_test_file=QLineEdit();self.video_test_file.setReadOnly(True)
        self.video_test_file.setPlaceholderText("No video selected")
        layout.addWidget(self.video_test_file)
        choose=QPushButton("Choose / upload video…")
        def browse_test():
            path,_=QFileDialog.getOpenFileName(dialog,"Choose conveyor test video","","Video (*.mp4 *.avi *.mov *.mkv)")
            if path:self.video_test_file.setText(path)
        choose.clicked.connect(browse_test);layout.addWidget(choose)
        replay_review=QPushButton('Open this video’s classification comparison')
        replay_review.clicked.connect(self.open_replay_classification_reviews);layout.addWidget(replay_review)
        self.video_test_mode=QComboBox()
        for label,mode in (("Diagonal","zigzag"),("Mirrored diagonal","zigzag_reverse"),("Horizontal","horizontal")):
            self.video_test_mode.addItem(label,mode)
        layout.addWidget(self.video_test_mode)
        self.video_test_hand=QLineEdit();self.video_test_hand.setPlaceholderText("Optional hand count for the complete video")
        layout.addWidget(self.video_test_hand)
        self.video_test_status=QLabel("Ready · no camera required")
        self.video_test_status.setWordWrap(True);layout.addWidget(self.video_test_status)
        for label,callback in (("Start video test",self.start_video_test),("Stop video test",self.stop_video_test),
                               ("Open annotated test video",self.open_test_video),("Open test results folder",self.open_test_results),
                               ("Return to live OAK mode",self.return_live_mode)):
            button=QPushButton(label);button.clicked.connect(callback);layout.addWidget(button)
        self.video_test_dialog=dialog;dialog.show()

    def start_video_test(self):
        if getattr(self,"_replay_process",None) is not None and self._replay_process.poll() is None:
            return
        if self.video_test_pending:return
        path=self.video_test_file.text()
        if not Path(path).is_file():
            self.video_test_status.setText("Choose an existing video first.");return
        raw=self.video_test_hand.text().strip()
        if raw and (not raw.isdigit()):
            self.video_test_status.setText("Hand count must be a non-negative whole number.");return
        self.offline_testing=True;self.video_test_pending=True;self.video_test_cancelled=False
        self.start_btn.setText("Test options");self.stop_btn.hide()
        self.health.setText("● VIDEO TEST")
        self.rail_heading.setText("PRODUCTION / SAVED TOTALS")
        self.test_transport.setText("VIDEO TEST / PREPARING · PRODUCTION TOTALS ISOLATED")
        self.test_progress.show();self.test_progress.setValue(0)
        self.video_test_stop_btn.show()
        self._preview_stamp=None
        self._replay_process=None
        self._replay_output=None
        self.video_test_dialog.hide()
        self._video_test_args=(path,self.video_test_mode.currentData(),raw)
        self._video_test_direction=self.dir_combo.currentText()
        self.video.belt_direction=self._video_test_direction
        self.video.count_mode=self.video_test_mode.currentData()
        if self.worker is not None:self.worker.stop()
        oak_stream_stopped()
        self.video_test_status.setText("Preparing offline test · stopping OAK worker…")
        self.status_lbl.setText("VIDEO TEST MODE · OAK reconnect paused · production counts isolated")
        self.try_start_video_test()

    def try_start_video_test(self):
        if not self.video_test_pending:return
        if self.worker is not None and self.worker.isRunning():
            QTimer.singleShot(250,self.try_start_video_test);return
        self.video_test_pending=False
        oak_stream_stopped()
        import subprocess
        path,mode,hand=self._video_test_args
        output=REPORTS/"count_logic_tests"/brisbane_now().strftime("video_%Y%m%d_%H%M%S_%f")
        output.mkdir(parents=True,exist_ok=True)
        command=[sys.executable]
        if not getattr(sys,"frozen",False):command.append(str(Path(__file__).resolve()))
        command += ["--replay-test","--video",path,"--output",str(output),"--middle",str(self.line_pos.value()/100),
                    "--direction",self._video_test_direction,"--mode",mode,"--compare-modes","--stop-file",str(output/"stop.request"),"--top",str(self.top_line_slider.value()/100),"--bottom",str(self.bottom_line_slider.value()/100),"--left",str(self.left_span_slider.value()/100),"--right",str(self.right_span_slider.value()/100)]
        belt_file=output/'belt_settings.json';belt_file.write_text(json.dumps(asdict(self.belt_size_settings())))
        command += ['--belt-settings',str(belt_file)]
        if hand:command += ["--hand-count",hand]
        try:
            with (output/"replay_log.txt").open("w",encoding="utf-8") as logfile:
                self._replay_process=subprocess.Popen(command,stdout=logfile,stderr=subprocess.STDOUT)
            self._replay_output=output
            self.video_test_status.setText(f"Processing video on PC… Results: {output}")
        except Exception as exc:
            self.video_test_status.setText(f"Unable to start test: {exc}")

    def poll_video_test_preview(self):
        if not self.offline_testing or self.closing:return
        output=getattr(self,"_replay_output",None)
        if output is None:return
        try:
            import json
            path=output/"preview.packet"
            if not path.is_file():return
            metadata,jpeg=path.read_bytes().split(b'\n',1)
            state=json.loads(metadata.decode('utf-8'))
            stamp=(str(output),state['frame'])
            if stamp==getattr(self,"_preview_stamp",None):return
            frame=cv2.imdecode(np.frombuffer(jpeg,dtype=np.uint8),cv2.IMREAD_COLOR)
            if frame is None:return
            self._preview_stamp=stamp
            self.display_frame(frame)
            percent=state.get('percent')
            if percent is not None:self.test_progress.setValue(round(percent*10))
            progress=f"{percent:.1f}%" if percent is not None else f"frame {state['frame']}"
            self.test_transport.setText(f"VIDEO TEST / {state['geometry'].upper().replace('ZIGZAG_REVERSE','DIAGONAL 2').replace('ZIGZAG','DIAGONAL')} · {progress} · UNIQUE {state['total']} · {state['processing_fps']:.1f} FPS")
            self.status_lbl.setText(f"Test only · S/M/E {state['crossings']} · recovered {state['recoveries']} · production totals unchanged")
        except (OSError,ValueError,KeyError):
            pass  # Atomic replacement may briefly conflict with a Windows reader; retry next tick.

    def stop_video_test(self):
        self.video_test_pending=False
        process=getattr(self,"_replay_process",None)
        if process is not None and process.poll() is None:
            self.video_test_cancelled=True
            (self._replay_output/"stop.request").touch()
            self.video_test_status.setText("Stopping after current frame; finalising test video…")

    def return_live_mode(self):
        process=getattr(self,"_replay_process",None)
        if process is not None and process.poll() is None:
            self.video_test_status.setText("Stop the video test and wait for finalisation before returning to live mode.");return
        self.video_test_pending=False;self.offline_testing=False;self.auto_retry_at=0
        self.status_lbl.setText("Live OAK mode · auto-connect resumed")
        self.start_btn.setText("Resume");self.stop_btn.show()
        self.video.count_mode=self.line_mode.currentData()
        self.health.setText("● CONNECTING")
        self.test_transport.setText("OAK CAMERA / LIVE VIEW")
        for view in (self.video,self.fullscreen_video):
            if view is not None:
                view._pix=None;view.setText("CONNECTING TO OAK-D S2…");view.update()
        self.test_progress.hide();self.video_test_stop_btn.hide()
        self.video_test_dialog.hide();self.schedule_tick()

    def open_test_results(self):
        output=getattr(self,"_replay_output",None)
        if output is not None:
            from PyQt5.QtGui import QDesktopServices
            from PyQt5.QtCore import QUrl
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(output)))

    def open_test_video(self):
        output=getattr(self,"_replay_output",None)
        process=getattr(self,"_replay_process",None)
        if output is not None and (process is None or process.poll() is not None):
            path=output/"annotated_test.mp4"
            if path.is_file():
                from PyQt5.QtGui import QDesktopServices
                from PyQt5.QtCore import QUrl
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def simulate_logic_test(self):
        results=simulation_checks(self.line_mode.currentData())
        self.simulation_summary.setText("\n".join(("PASS · " if ok else "FAIL · ")+name for name,ok in results)+"\nSynthetic checks validate logic only; hand-count a live conveyor run to assess accuracy.")

    def foreign_enabled_changed(self, enabled):
        set_state("foreign_enabled","1" if enabled else "0")
        if hasattr(self,"fod_badge"):
            self.fod_badge.setText("●  FOD: ON" if enabled else "●  FOD: OFF")
            self.fod_badge.setStyleSheet("background:#27301c;border:1px solid #657c39;border-radius:6px;color:#b8e879;font-weight:800;padding:7px 10px;" if enabled else "background:#172432;border:1px solid #405364;border-radius:6px;color:#bdc9d5;font-weight:800;padding:7px 10px;")
        self.on_foreign_status("Requested ON · reconnect to apply" if enabled else "Requested OFF · reconnect to apply")

    def foreign_region_values(self):
        return tuple(slider.value()/100 for _,_,_,slider in self.region_sliders)

    def save_foreign_settings(self):
        confidence = self.foreign_conf.value()
        self.foreign_conf_lbl.setText(f"Foreign confidence: {confidence}%")
        worker = getattr(self, "worker", None)
        if worker is not None:
            worker.foreign_confidence = confidence / 100
        self.foreign_every_lbl.setText(f"Check every {self.foreign_every.value()} processed frames")
        set_state("foreign_confidence",confidence)
        set_state("foreign_every",self.foreign_every.value())
        t,b,l,r=self.foreign_region_values()
        if t<b and l<r:
            if worker is not None:
                worker.foreign_region=(t,b,l,r)
            self.foreign_roi_hint.setText("ROI applies live. Enable Foreign Object and select Show Boxes to see the orange outline.")
        else:
            self.foreign_roi_hint.setText("Area not applied: top must be above bottom, and left must be left of right.")
        for key,title,label,slider in self.region_sliders:
            label.setText(f"{title}: {slider.value()}%")
            if t<b and l<r:
                set_state("foreign_region_"+key,slider.value())

    def update_alarm_banner(self):
        if self.alarm_state.get("active"):
            stamp=self.alarm_state.get("timestamp","")
            self.alarm_banner.setText(f"FOREIGN OBJECT ALARM — {self.alarm_state.get('object','Object detected')} | {stamp} | clears when area is clear")
            self.alarm_banner.setStyleSheet("background:#a51d2d;color:white;font-size:18px;font-weight:900;padding:10px;border:3px solid #ff6a6a;")
        elif self.foreign_fault:
            self.alarm_banner.setText("FOREIGN DETECTOR FAULT — " + self.foreign_fault)
            self.alarm_banner.setStyleSheet("background:#704800;color:#ffe4a6;font-weight:800;padding:8px;")
        else:
            requested = bool(getattr(self,"foreign_switch",None) and self.foreign_switch.isChecked())
            running = self.worker is not None and self.worker.isRunning()
            active = self.worker.foreign_enabled if running else requested
            pending = " · settings pending; reconnect to apply" if running and active != requested else ""
            self.alarm_banner.setText(("Foreign-object detection: ON · " + self.foreign_monitor_status if active else "Foreign-object detection: OFF") + pending)
            self.alarm_banner.setStyleSheet("background:#0b1725;color:#7295b3;font-size:10px;padding:3px;border-left:2px solid #27445c;")

    def on_foreign_status(self, text):
        self.foreign_monitor_status=text
        self.foreign_status_lbl.setText(text)
        self.foreign_fault=text if text.startswith("FAULT") else ""
        if hasattr(self,"fod_badge"):
            enabled=bool(getattr(self,"foreign_switch",None) and self.foreign_switch.isChecked())
            self.fod_badge.setText("●  FOD: ON" if enabled else "●  FOD: OFF")
            self.fod_badge.setStyleSheet("background:#27301c;border:1px solid #657c39;border-radius:6px;color:#b8e879;font-weight:800;padding:7px 10px;" if enabled else "background:#172432;border:1px solid #405364;border-radius:6px;color:#bdc9d5;font-weight:800;padding:7px 10px;")
        self.update_alarm_banner()

    def flash_foreign_dashboard(self):
        overlay=self.foreign_flash_overlay
        overlay.setGeometry(self.centralWidget().rect())
        overlay.raise_()
        overlay.setVisible(not overlay.isVisible())

    def on_foreign_presence(self, objects):
        objects=list(objects or [])
        active=bool(objects)
        labels=sorted(set(item.get("class_name","foreign_object") for item in objects))
        self.foreign_presence_objects=objects
        if active:
            current=self.alarm_state.get("active",False)
            self.alarm_state={"active":True,"object":", ".join(labels),
                              "timestamp":self.alarm_state.get("timestamp") if current else brisbane_now().isoformat()}
            self.alarm_tick()
            if not self.foreign_flash_timer.isActive():
                self.flash_foreign_dashboard()
                self.foreign_flash_timer.start()
        else:
            self.alarm_state={"active":False}
            self.foreign_flash_timer.stop()
            self.foreign_flash_overlay.hide()
            self.stop_alarm_sound()
        self.update_alarm_banner()

    def set_conveyor_stop_armed(self, armed):
        if not armed:
            self.conveyor_stop_config = None
            self.conveyor_stop_status.setText("Conveyor stop: not armed")
            return
        try:
            cfg=load_stop_config(PRIVATE_CONFIG_DIR/"conveyor_stop.json")
            if cfg["mode"] not in ("simulation","live"):
                raise ValueError("Configure conveyor_stop.json first")
            self.conveyor_stop_config = cfg
            self.conveyor_stop_status.setText("Conveyor stop armed: "+cfg["mode"].upper())
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.conveyor_stop_arm.setChecked(False)
            self.conveyor_stop_status.setText("Conveyor stop not armed: "+str(exc))

    def request_conveyor_stop(self, event):
        if not self.conveyor_stop_arm.isChecked() or event.get("source_kind")!="oak":
            return
        worker=self.worker
        if (getattr(self,"offline_testing",False) or worker is None or self.sender() is not worker
                or not worker.isRunning() or worker.manual_test
                or time.monotonic()-event.get("observed_monotonic",float("-inf"))>2):
            return
        cfg=self.conveyor_stop_config
        if cfg is None:return
        if not self.conveyor_stop_lock.acquire(blocking=False):
            return
        label=event.get("class_name","foreign object")
        def send():
            try:
                outcome=stop_request(cfg)
            except Exception as exc:
                outcome="STOP UNCONFIRMED: "+str(exc)
            finally:
                self.conveyor_stop_lock.release()
            log("Conveyor stop | "+label+" | "+outcome)
            self.conveyor_stop_result.emit(outcome)
        threading.Thread(target=send,name="conveyor-stop",daemon=True).start()

    def on_foreign_alarm(self, event):
        self.request_conveyor_stop(event)
        record={k:v for k,v in event.items() if k!='frame'}
        record['object']=event.get('class_name') or 'foreign_object'
        record['snapshot']="Not saved"
        record['active']=True
        incident=f"incident_{int(time.time()*1000)}"
        try:
            folder=DATA/"foreign_incidents";folder.mkdir(exist_ok=True)
            snapshot=folder/(incident+'.jpg')
            evidence=event['frame'].copy()
            x1,y1,x2,y2=map(int,event['box'])
            cv2.rectangle(evidence,(x1,y1),(x2,y2),(0,0,255),2)
            cv2.putText(evidence,record['object'],(x1,max(15,y1-5)),cv2.FONT_HERSHEY_SIMPLEX,.5,(0,0,255),1)
            saved=cv2.imwrite(str(snapshot),evidence)
            record['snapshot']=str(snapshot) if saved else "Snapshot write failed"
            write_json(folder/(incident+'.json'),record)
            logfile=folder/'incidents.csv';exists=logfile.exists()
            with logfile.open('a',newline='',encoding='utf-8') as f:
                writer=csv.writer(f)
                if not exists:writer.writerow(['Brisbane timestamp','source kind','source','object','confidence','snapshot'])
                writer.writerow([event['timestamp'],event['source_kind'],event['source'],record['object'],event['confidence'],record['snapshot']])
        except Exception:
            log("Incident persistence failed:\\n"+traceback.format_exc())
            self.foreign_status_lbl.setText("Foreign alert could not be saved — check disk")
        try:
            clean_record=dict(record)
            clean_record.update(timestamp=event.get('timestamp',brisbane_now().isoformat()),
                scope='test' if event.get('source_kind')=='oak_test' else 'production',
                predicted_class=record['object'],box=list(event['box']),
                clean_inference_image=True,legacy_incident=incident)
            self.get_review_store().submit('foreign',clean_record,event['frame'].copy(),key='foreign:'+incident)
        except Exception as exc:self.on_review_status('Foreign review evidence failed: '+str(exc))
        subject=f"TYRETRACK FOREIGN OBJECT — {record['object']} — {event.get('timestamp','')}"
        body=(f"Repeated foreign-object prediction detected on the TyreTrack conveyor; awaiting human review.\\n\\n"
              f"Object: {record['object']}\\n"
              f"Confidence: {float(event.get('confidence',0)):.1%}\\n"
              f"Detected: {event.get('timestamp','')} Brisbane time\\n"
              f"Source: {event.get('source_kind','')} {event.get('source','')}\\n"
              f"Track: {event.get('track_id','')}\\n\\n"
              "The audible alarm stays on while a confirmed foreign object remains visible and auto-stops after about 3 seconds of fresh clear detector observations.")
        snapshot=record.get('snapshot','')
        if snapshot=="Snapshot write failed" or not Path(snapshot).is_file():snapshot=None
        def send_alert():
            sent=send_message(subject,body,snapshot,recipient_override=foreign_alert_recipient())
            log(("Foreign-object email sent: " if sent else "Foreign-object email not sent: ")+subject)
        threading.Thread(target=send_alert,name="foreign-object-email",daemon=True).start()

    def refresh_comparison_dashboard(self):
        path=DATA/'classification_review'/'reviews.sqlite3'
        if self.closing or self._review_dashboard_busy:return
        self._review_dashboard_busy=True;now=brisbane_now();day=now.date().isoformat()
        store=self.get_review_store() if path.exists() else None  # Resolve on GUI thread before shutdown.
        def read():
            try:
                from classification_review import summary
                result=summary(store.rows(day,kind='overlap',scope='production',limit=1000000) if store is not None else [])
                from overlap_auto import corrections
                result['automatic_overlap_added']=sum(not r['reversed'] for r in corrections(DB,day)) if DB.exists() else 0
            except Exception as exc:result={'error':str(exc)}
            try:
                from machine_hours import latest
                result['machine_hours']=latest(DATA/'machine_hours',DB,OAK_NAME,now)
            except Exception as exc:result['machine_hours']={'status':'Shredder readings unavailable','error':str(exc)}
            try:
                from contextlib import closing
                from machine_hours import HoursStore
                from production_support import feed_oee_for_shift
                settings=HoursStore(DATA/'machine_hours').oee_settings()
                with closing(sqlite3.connect(DB,timeout=5)) as con:
                    result['feed_oee']=feed_oee_for_shift(con,DB,OAK_NAME,now,settings)
            except Exception:
                result['feed_oee']={'status':'Feed OEE unavailable; check camera history'}
                log("Feed OEE calculation failed:\n"+traceback.format_exc())
            if not self.closing:self.review_dashboard_ready.emit(result)
        self._review_dashboard_thread=threading.Thread(target=read,name='review-dashboard-read',daemon=True)
        self._review_dashboard_thread.start()

    def show_comparison_dashboard(self,result):
        if self.closing:return
        self._review_dashboard_busy=False
        self.review_cards.show_result(result)
        if 'machine_hours' in result:
            self.machine_hours_panel.show_result(result['machine_hours'])
            self.shift_close_card.show_result({**result['machine_hours'],'feed_oee':result.get('feed_oee')})
            self._web_oee_cache=(time.monotonic(),result['machine_hours'].get('dashboard_oee'))
        if self._shift_refresh_pending:
            self._shift_refresh_pending=False
            self.refresh_comparison_dashboard()

    def open_replay_classification_reviews(self):
        output=getattr(self,'_replay_output',None)
        if output is None:
            QMessageBox.information(self,'Video comparison','Run a video test first.');return
        from classification_review_ui import open_review
        open_review(self,ReviewStore(output/'classification_review'),datetime.now(timezone.utc).date().isoformat(),scope_default='replay')

    def get_review_store(self):
        if not hasattr(self,'_classification_review_store'):
            self._classification_review_store=ReviewStore(DATA/'classification_review',log)
        return self._classification_review_store

    def on_review_status(self,text):
        log(text)
        if hasattr(self,'review_status_label'):self.review_status_label.setText(text)
        if text.startswith('OVERLAP') and hasattr(self,'review_cards'):
            self.review_cards.show_status(text)

    def open_dashboard_oee_settings(self):
        if not self._confirm_admin_pin('change shredder OEE settings'):return
        from machine_hours_ui import open_oee_settings
        if open_oee_settings(self,DATA/'machine_hours'):
            if self._review_dashboard_busy:self._shift_refresh_pending=True
            else:self.refresh_comparison_dashboard()

    def open_no_count_reason(self):
        """Use the same pending incidents and reports as supervisor email replies."""
        try:
            with no_count_replies.db_connection(DB) as con:
                no_count_replies.ensure_table(con)
                since = (brisbane_now().date() - timedelta(days=6)).isoformat()
                incidents = con.execute(
                    "SELECT incident_id, started_brisbane FROM supervisor_no_count "
                    "WHERE status='AWAITING RESPONSE' AND started_brisbane>=? "
                    "ORDER BY started_brisbane DESC, incident_id DESC", (since,)
                ).fetchall()
        except sqlite3.Error:
            QMessageBox.warning(self, "No Count Reason", "Couldn't load alerts. Please try again.")
            return
        if not incidents:
            QMessageBox.information(self, "No Count Reason", "No alerts from the last 7 days need a reason.")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("No Count Reason")
        dialog.setMinimumWidth(380)
        layout = QVBoxLayout(dialog)
        intro = QLabel("Why did counting stop? Pick a reason to save it.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        choice = QComboBox()
        choice.setObjectName("noCountIncident")
        for incident, started in incidents:
            choice.addItem(f"{started} (Brisbane)", incident)
        layout.addWidget(choice)

        note = QLineEdit()
        note.setObjectName("noCountNote")
        note.setPlaceholderText("Optional note")
        note.setMaxLength(1000)
        layout.addWidget(note)
        status = QLabel("")
        status.setWordWrap(True)

        def save(reason):
            comment = note.text().strip()
            incident = choice.currentData()
            try:
                saved = no_count_replies.record_reply(
                    DB, incident, reason, "Dashboard entry", comment, f"dashboard:{incident}"
                )
            except sqlite3.Error:
                status.setText("Couldn't save. Your note is still here; please try again.")
                return
            if not saved:
                status.setText("This alert was already answered or is no longer available. Close and reopen to refresh.")
                return
            dialog.accept()

        reasons = QGridLayout()
        for idx, reason in enumerate(("Shredder stopped", "No tyres to feed", "Conveyor stopped",
                                      "Blockage", "Maintenance", "Scheduled break",
                                      "Camera issue", "Other / not sure")):
            button = QPushButton(reason)
            button.setAutoDefault(False)
            button.setMinimumHeight(37)
            button.clicked.connect(lambda checked=False, value=reason: save(value))
            reasons.addWidget(button, idx // 2, idx % 2)
        layout.addLayout(reasons)
        layout.addWidget(status)
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(dialog.reject)
        layout.addWidget(cancel)
        if dialog.exec_() == QDialog.Accepted:
            QToolTip.showText(self.no_count_reason_btn.mapToGlobal(QPoint(0, 0)),
                              "No-count reason saved", self.no_count_reason_btn)

    def open_quick_shift_entry(self):
        if not self._confirm_admin_pin('save shift-end meter reading'):return
        from machine_hours_ui import open_shift_entry,open_hours
        def advanced(dialog,day):
            return open_hours(dialog,DATA/'machine_hours',DB,OAK_NAME,allow_edit=True,start_day=day)
        if open_shift_entry(self,DATA/'machine_hours',open_advanced=advanced):
            if self._review_dashboard_busy:self._shift_refresh_pending=True
            else:self.refresh_comparison_dashboard()

    def open_machine_hours(self):
        if not self._confirm_admin_pin('shredder history and OEE settings'):return
        from machine_hours_ui import open_hours
        open_hours(self,DATA/'machine_hours',DB,OAK_NAME)
        self.refresh_comparison_dashboard()

    def open_candidate_reviews(self):
        from candidate_trial_ui import open_candidate_review
        open_candidate_review(self,DATA/'candidate_trial')
        self.refresh_comparison_dashboard()

    def open_overlap_reviews(self):
        from classification_review_ui import open_review
        open_review(self,self.get_review_store(),brisbane_now().date().isoformat(),kind_default='overlap')

    def open_classification_reviews(self):
        from classification_review_ui import open_review
        open_review(self,self.get_review_store(),brisbane_now().date().isoformat())

    def change_belt_review_mode(self,*_):
        mode=self.belt_mode.currentData()
        self.belt_enabled.blockSignals(True);self.belt_observe.blockSignals(True)
        self.belt_enabled.setChecked(mode!='off');self.belt_observe.setChecked(mode=='compare')
        self.belt_enabled.blockSignals(False);self.belt_observe.blockSignals(False)
        self.update_belt_size_settings()

    def update_belt_edge_preview(self,checked):
        worker=getattr(self,'worker',None)
        if worker is not None:worker.show_belt_edges=checked

    def open_belt_edge_setup(self):
        dialog=QDialog(self);dialog.setWindowTitle('Advanced belt-edge setup');layout=QVBoxLayout(dialog)
        note=QLabel('Camera-specific inside edges at top and bottom of the full image. Turn on Show belt edges, then align with the usable belt. Changes apply live.');note.setWordWrap(True);layout.addWidget(note)
        for key,control in self.belt_edges:
            layout.addWidget(QLabel(key.replace('_',' ').title()));layout.addWidget(control);control.show()
        done=QPushButton('Done');done.clicked.connect(dialog.accept);layout.addWidget(done);dialog.exec_()
        for _,control in self.belt_edges:control.setParent(self);control.hide()

    def belt_size_settings(self):
        return BeltSettings(enabled=False,
            observe_only=self.belt_observe.isChecked(),width_mm=self.belt_width.value(),
            **{key:control.value()/1000 for key,control in self.belt_edges})

    def update_belt_size_settings(self, *_):
        settings=self.belt_size_settings()
        set_state("belt_size_enabled","1" if settings.enabled else "0")
        set_state("belt_size_observe","1" if settings.observe_only else "0")
        set_state("belt_size_width",str(self.belt_width.value()))
        for key,control in self.belt_edges:set_state("belt_size_"+key,str(control.value()))
        worker=getattr(self,"worker",None)
        if worker is not None:worker.pending_belt_settings=settings

    def update_celebration_indicator(self, *_args):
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
                hourly_weight=tyre_weight.class_weight_summary(slot.get("types",{}))['total_kg']
                weight_text=(f"{hourly_weight/1000:.1f} t" if hourly_weight>=1000 else f"{hourly_weight:,} kg") if not test_mode and (completed or current) else "— kg"
                block.setText(f'<span style="font-size:10px;font-weight:700">{tile_period}</span><br><span style="font-size:16px;font-weight:900">{amount}</span><br><span style="font-size:12px;font-weight:900;color:#f1c568">{weight_text}</span>')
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
        oee_received,oee_item=getattr(self,"_web_oee_cache",(-1e9,None))
        if time.monotonic()-oee_received<=120:cache["public_shredder_oee"]=oee_item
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
        sample['feed_monitoring']=bool(running and getattr(worker,'counting_enabled',False)
                                       and not getattr(worker,'operator_paused',False))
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
            block.setFixedHeight(74 if expanded else 56)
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
