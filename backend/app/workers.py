from celery import Celery

from app.config import settings

if settings.redis_url:
    celery_app = Celery("fairflow", broker=settings.redis_url, backend=settings.redis_url)
else:
    celery_app = Celery("fairflow")
    celery_app.conf.task_always_eager = True  # no Redis: .delay() runs the task immediately


@celery_app.task
def ping() -> str:
    return "pong"
