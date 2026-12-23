"""DB-free unit tests for automation Celery task routing."""

from app.platform.worker.celery_app import celery_app


def test_automations_dispatch_due_routed_to_deepspace_queue():
    route = celery_app.amqp.router.route({}, "automations.dispatch_due", args=(), kwargs={})
    assert route["queue"].name == "deepspace"


def test_automations_run_routed_to_deepspace_queue():
    route = celery_app.amqp.router.route({}, "automations.run", args=(), kwargs={})
    assert route["queue"].name == "deepspace"


def test_automations_dispatch_due_in_beat_schedule():
    schedule = celery_app.conf.beat_schedule
    assert "automations-dispatch-due" in schedule
    entry = schedule["automations-dispatch-due"]
    assert entry["task"] == "automations.dispatch_due"
