"""Convert the videos uploaded in the backstage: `manage.py media_worker [--once]`.

A long-running loop (its own container in production, built with ffmpeg): claim the oldest due job,
convert it, record the result, and sleep a few seconds with jitter when the queue is empty. SIGTERM
and SIGINT stop it after the job in hand. While alive it touches a heartbeat file the container
healthcheck reads (`media_worker --healthy`).
"""

from __future__ import annotations

import logging
import os
import secrets
import signal
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.projects import video, worker

log = logging.getLogger("apps.projects.worker")

HEARTBEAT = Path(os.environ.get("MEDIA_WORKER_HEARTBEAT") or Path(tempfile.gettempdir()) / "media-worker.alive")
#: The heartbeat goes stale (unhealthy) when the loop has not turned for this long: the longest job
#: plus a margin, so a long conversion is not mistaken for a hang.
HEALTHY_WITHIN = worker.uploads.TRANSCODE_TIMEOUT + 120


class Command(BaseCommand):
    help = "Convert uploaded videos (needs ffmpeg). --once handles at most one job and exits."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--once", action="store_true", help="Handle at most one job, then exit.")
        parser.add_argument("--sleep", type=float, default=5.0, help="Seconds between polls of an empty queue.")
        parser.add_argument("--healthy", action="store_true", help="Exit 0 if a worker loop turned recently.")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["healthy"]:
            age = time.time() - HEARTBEAT.stat().st_mtime if HEARTBEAT.exists() else float("inf")
            if age > HEALTHY_WITHIN:
                raise CommandError(f"No worker heartbeat for {age:.0f} s.")
            return
        if not video.available():
            log.error("media_worker: ffmpeg and ffprobe are not installed; videos cannot be converted.")
            raise CommandError("ffmpeg and ffprobe are not installed: the media worker cannot convert videos.")
        if options["once"]:
            job = worker.claim()
            if job is not None:
                self.stdout.write(f"job {job.pk}: {worker.run(job) or 'gone'}")
            return
        self.loop(options["sleep"])

    def loop(self, pause: float) -> None:
        stop = threading.Event()
        last_turn = [time.monotonic()]

        def on_signal(signum, frame) -> None:
            log.info("media_worker: signal %s, stopping after the current job", signum)
            stop.set()

        signal.signal(signal.SIGTERM, on_signal)
        signal.signal(signal.SIGINT, on_signal)

        def beat() -> None:
            # Touched from a thread so a long conversion still counts as alive, but only while the
            # main loop keeps turning within the job time limit.
            while not stop.is_set():
                if time.monotonic() - last_turn[0] < HEALTHY_WITHIN:
                    HEARTBEAT.touch()
                stop.wait(20)

        threading.Thread(target=beat, name="media-worker-heartbeat", daemon=True).start()
        log.info("media_worker: started")
        while not stop.is_set():
            last_turn[0] = time.monotonic()
            close_old_connections()
            job = worker.claim()
            if job is not None:
                log.info("media_worker: job %s (attempt %s)", job.pk, job.attempts)
                worker.run(job)
                continue
            stop.wait(pause + secrets.randbelow(2000) / 1000)  # jitter: workers do not poll in step
        HEARTBEAT.unlink(missing_ok=True)
        log.info("media_worker: stopped")
