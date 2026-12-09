"""Product jobs must land on a queue the started worker consumes."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.tasks.celery_app import celery_app

ROOT = Path(__file__).resolve().parents[2]
WORKER_STARTUP = (
    ROOT / "backend" / "Dockerfile",
    ROOT / "backend" / "entrypoint.sh",
    ROOT / "docs" / "dev-setup.md",
    ROOT / "docs" / "architecture.md",
)
QUEUE_FLAG = re.compile(r"worker -Q\s+(\S+)")


def _routed_queues() -> set[str]:
    queues = {route["queue"] for route in celery_app.conf.task_routes.values()}
    for entry in celery_app.conf.beat_schedule.values():
        queue = (entry.get("options") or {}).get("queue")
        if queue:
            queues.add(queue)
    for name, task in celery_app.tasks.items():
        if name.startswith("celery."):
            continue
        queue = getattr(task, "queue", None)
        if queue:
            queues.add(queue)
    return queues


@pytest.mark.unit
def test_worker_startup_consumes_every_queue_product_jobs_use():
    routed = _routed_queues()
    assert routed
    assert "default" not in routed
    for path in WORKER_STARTUP:
        flags = QUEUE_FLAG.findall(path.read_text(encoding="utf-8"))
        assert flags, f"{path} does not start a worker"
        for flag in flags:
            consumed = set(flag.split(","))
            missing = routed - consumed
            assert not missing, f"{path} leaves {sorted(missing)} with no consumer"
            assert "default" not in consumed
