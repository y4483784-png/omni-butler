"""Background tasks.

``celery_app`` is loaded only when something asks for it, so an in-process
desktop process can import a task body without installing Celery.
"""

from __future__ import annotations


def __getattr__(name: str):
    if name == "celery_app":
        from app.tasks.celery_app import celery_app

        return celery_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
