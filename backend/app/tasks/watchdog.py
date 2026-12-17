"""Celery adapter for the watchdog body.

Importing this module loads Celery. In-process mode imports ``app.tasks.watchdog_body``.
"""

from __future__ import annotations

from app.tasks import watchdog_body as _body
from app.tasks.celery_app import celery_app

for _name, _value in list(vars(_body).items()):
    if _name.startswith("__"):
        continue
    globals()[_name] = _value
del _name, _value


@celery_app.task(name="app.tasks.watchdog.sweep_task", queue="maintenance")
def sweep_task() -> None:
    _body.sweep_task()
