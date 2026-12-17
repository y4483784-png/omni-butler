"""Celery adapter for the schedule pulse body.

Importing this module loads Celery. In-process mode imports ``app.tasks.pulse_body``.
"""

from __future__ import annotations

from app.tasks import pulse_body as _body
from app.tasks.celery_app import celery_app

for _name, _value in list(vars(_body).items()):
    if _name.startswith("__"):
        continue
    globals()[_name] = _value
del _name, _value


@celery_app.task(name="app.tasks.pulse.run_pulse", queue="maintenance")
def run_pulse() -> None:
    _body.run_pulse()
