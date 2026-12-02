"""Bounded five-minute annotated OAK review capture for isolated manual tests."""
import json
import os
import queue
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2


class FiveMinuteReviewRecorder:
    """Write analysed preview frames off the UI/counting thread."""

    def __init__(self, folder, fps=15.0, duration_seconds=300, queue_size=16):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.fps = float(fps)
        self.duration_seconds = int(duration_seconds)
        self.started_monotonic = time.monotonic()
        self.started_at = datetime.now().astimezone()
        stamp = self.started_at.strftime("%Y%m%d_%H%M%S")
        self.path = self.folder / f"TyreTrack_OAK_5min_Review_{stamp}.mp4"
        self.partial_path = self.path.with_name(self.path.stem + ".partial.mp4")
        self.summary_path = self.path.with_suffix(".json")
        self._queue = queue.Queue(maxsize=int(queue_size))
        self._stop = threading.Event()
        self._finished = threading.Event()
        self._lock = threading.Lock()
        self.state = "recording"
        self.error = None
        self.frames_written = 0
        self.source_frames_queued = 0
        self.late_source_frames = 0
        self.dropped_frames = 0
        self.last_summary = {}
        self._thread = threading.Thread(target=self._write_loop, name="TyreTrack five-minute review writer", daemon=True)
        self._thread.start()

    @property
    def elapsed_seconds(self):
        return min(float(self.duration_seconds), max(0.0, time.monotonic() - self.started_monotonic))

    @property
    def remaining_seconds(self):
        return max(0, self.duration_seconds - self.elapsed_seconds)

    def submit(self, frame, summary):
        if self.state != "recording":
            return False
        if self.elapsed_seconds >= self.duration_seconds:
            self.stop()
            return False
        try:
            self._queue.put_nowait((frame.copy(), dict(summary), time.monotonic()))
            self.source_frames_queued += 1
            return True
        except queue.Full:
            with self._lock:
                self.dropped_frames += 1
            return False

    def stop(self):
        if self.state == "recording":
            self.state = "finalizing"
        self._stop.set()

    def join(self, timeout=None):
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _write_loop(self):
        writer = None
        width = height = 0
        last_frame = None
        output_index = 0
        try:
            while True:
                if self.elapsed_seconds >= self.duration_seconds:
                    self.stop()
                if self._stop.is_set() and self._queue.empty():
                    break
                try:
                    frame, summary, captured_at = self._queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                if writer is None:
                    height, width = frame.shape[:2]
                    writer = cv2.VideoWriter(str(self.partial_path),
                        cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (width, height))
                    if not writer.isOpened():
                        raise RuntimeError("Could not open MP4 writer; check codec support and free disk space.")
                target_index = max(0, int((captured_at - self.started_monotonic) * self.fps))
                if last_frame is None:
                    last_frame = frame
                    while output_index < target_index:
                        writer.write(last_frame)
                        output_index += 1
                    writer.write(frame)
                    output_index += 1
                elif target_index < output_index:
                    self.late_source_frames += 1
                else:
                    while output_index < target_index:
                        writer.write(last_frame)
                        output_index += 1
                    writer.write(frame)
                    output_index += 1
                    last_frame = frame
                self.frames_written = output_index
                self.last_summary = summary
                self._queue.task_done()
        except Exception as exc:
            self.error = str(exc)
            self._stop.set()
        finally:
            if writer is not None:
                writer.release()

        if self.error is None and writer is not None and last_frame is not None:
            desired_frames = max(1, int(self.elapsed_seconds * self.fps))
            while output_index < desired_frames:
                writer.write(last_frame)
                output_index += 1
            self.frames_written = output_index
        ended_at = datetime.now().astimezone()
        if self.error is None and self.frames_written:
            try:
                os.replace(self.partial_path, self.path)
                record = {
                    "video": self.path.name,
                    "started_at": self.started_at.isoformat(),
                    "ended_at": ended_at.isoformat(),
                    "duration_seconds": round(min(self.duration_seconds, (ended_at - self.started_at).total_seconds()), 2),
                    "video_fps": self.fps,
                    "video_frames": self.frames_written,
                    "analysed_preview_frames_queued": self.source_frames_queued,
                    "dropped_preview_frames": self.dropped_frames,
                    "late_preview_frames": self.late_source_frames,
                    "frame_size": [width, height],
                    "final_count_snapshot": self.last_summary,
                    "purpose": "manual OAK count and class review; review overlay is diagnostic, not a production count record",
                }
                temporary = self.summary_path.with_suffix(".json.tmp")
                temporary.write_text(json.dumps(record, indent=2, allow_nan=False), encoding="utf-8")
                os.replace(temporary, self.summary_path)
                self.state = "saved"
            except Exception as exc:
                self.error = str(exc)
                self.state = "error"
        elif self.error is None:
            self.error = "No analysed frames arrived during the recording."
            self.state = "error"
        if self.error is not None:
            self.partial_path.unlink(missing_ok=True)
            self.state = "error"
        self._finished.set()


def annotate_review_summary(frame, summary):
    """Add committed class totals and crossing-stage counters to an analysed frame."""
    height, width = frame.shape[:2]
    classes = summary.get("classes", {})
    total = int(summary.get("total_count", 0))
    elapsed = int(summary.get("elapsed_seconds", 0))
    line_crossings = summary.get("line_crossings", [0, 0, 0])
    recovered = summary.get("line_recoveries", [0, 0, 0])

    cv2.rectangle(frame, (0, 0), (width - 1, min(height - 1, 57)), (0, 0, 0), -1)
    cv2.putText(frame, f"5-MIN REVIEW {elapsed // 60:02d}:{elapsed % 60:02d} / 05:00  |  TOTAL COUNT {total}",
        (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (255, 255, 255), 1, cv2.LINE_AA)
    class_text = (
        f"P:{int(classes.get('passenger', 0))}  "
        f"STD SUV:{int(classes.get('standard_suv', 0))}  "
        f"H4X4:{int(classes.get('heavy_4x4', 0))}  "
        f"4X4:{int(classes.get('4x4', 0))}  "
        f"TRUCK:{int(classes.get('truck', 0))}  "
        f"UNKNOWN:{int(classes.get('unknown', 0))}"
    )
    cv2.putText(frame, class_text, (8, 43), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (190, 230, 255), 1, cv2.LINE_AA)
    start = int(line_crossings[0]) if len(line_crossings) > 0 else 0
    middle = int(line_crossings[1]) if len(line_crossings) > 1 else 0
    end = int(line_crossings[2]) if len(line_crossings) > 2 else 0
    recovered_middle = int(recovered[1]) if len(recovered) > 1 else 0
    recovered_end = int(recovered[2]) if len(recovered) > 2 else 0
    cv2.putText(frame, f"LINE EVENTS  START:{start}  MIDDLE:{middle}  END:{end}  RECOVERED M:{recovered_middle} E:{recovered_end}",
        (8, height - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (255, 255, 255), 1, cv2.LINE_AA)
    return frame
