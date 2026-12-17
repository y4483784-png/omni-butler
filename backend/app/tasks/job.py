"""Celery adapter for the job body.

Importing this module loads Celery. In-process mode imports ``app.tasks.job_body``.
"""

from __future__ import annotations

import os

from app.core.config import settings
from app.core.db import SessionLocal
from app.tasks import job_body as _body
from app.tasks.celery_app import celery_app

for _name, _value in list(vars(_body).items()):
    if _name.startswith("__"):
        continue
    globals()[_name] = _value
del _name, _value


@celery_app.task(name="app.tasks.job.run_job", queue="loop")
def run_job(
    task_run_id: int,
    dispatch_token: str,
    dispatch_epoch: int,
    intent_version: int,
) -> None:
    if not settings.celery_task_always_eager:
        from app.services.delivery_bind import claim_mailbox

        claim_db = SessionLocal()
        try:
            claimed = claim_mailbox(claim_db, str(run_job.request.id), os.getpid())
        finally:
            claim_db.close()
        if claimed is None:
            from celery.exceptions import Reject

            raise Reject("delivery mailbox was not claimed", requeue=True)
    _body.execute_job(
        int(task_run_id),
        str(dispatch_token),
        int(dispatch_epoch),
        int(intent_version),
    )
