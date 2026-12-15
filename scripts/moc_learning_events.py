"""Hand successful learning commits to consolidation after the checkpoint is durable."""
import logging
import os


GENERATION_DIRECTORY = "consolidated-v1"


def before_commit(store):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1":
        # The rendering child has no scheduler. Its desktop owner reconciles durable commits.
        return
    from moc_auto_sleep import prepare
    try:
        prepare(store)
    except (OSError, RuntimeError, ValueError):
        logging.getLogger(__name__).exception("Could not initialize sleep tracking for %s", store)


def committed(store, reason, checkpoint):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1":
        # The rendering child has no scheduler. Its desktop owner reconciles durable commits.
        return
    from moc_auto_sleep import notify
    try:
        notify(store, reason, event_id=str(checkpoint))
    except (OSError, RuntimeError, ValueError):
        # Inference has already committed. Startup reconciliation can recover the change.
        logging.getLogger(__name__).exception("Could not enqueue consolidation for %s", checkpoint)


def resume_after_startup(store):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1":
        # The rendering child has no scheduler. Its desktop owner reconciles durable commits.
        return
    from moc_auto_sleep import resume
    try:
        resume(store)
    except (OSError, RuntimeError, ValueError):
        logging.getLogger(__name__).exception("Could not resume consolidation for %s", store)
