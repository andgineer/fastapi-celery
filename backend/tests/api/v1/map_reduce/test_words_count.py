import pytest
from app.controllers import tasks
from app.tasks import words
from celery import Celery
from celery.contrib.testing.app import setup_default_app
from celery.contrib.testing.worker import start_worker
from fastapi import status
from requests import Response
from tests.api.wait_for_http_status import wait_for_http_status


@pytest.mark.parametrize("data_path", [("../map_reduce_data")], indirect=["data_path"])
def test_words_count(data_path, client, celery_worker, celery_app):
    words_file_path = data_path / "words.txt"
    assert _word_count(client, words_file_path.read_text()) == 69


@pytest.mark.testcontainers
@pytest.mark.unittest
def test_words_count_with_redis(client, monkeypatch):
    from testcontainers.community.redis import RedisContainer

    with RedisContainer("redis:7.4-alpine") as container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(6379)
        broker_url = f"redis://{host}:{port}/0"
        worker_app = Celery(
            "redis-integration",
            broker=broker_url,
            backend=broker_url,
            include=[words.__name__],
            set_as_current=False,
        )
        with (
            setup_default_app(worker_app),
            container.get_client(db=1) as task_registry,
            monkeypatch.context() as patch,
        ):
            patch.setattr(tasks, "celery_app", worker_app)
            patch.setattr(tasks.tasks_db, "redis", task_registry)
            with start_worker(worker_app, perform_ping_check=False):
                assert _word_count(client, "one two three") == 3


def _word_count(client, text):
    response: Response = client.post(
        "/api/words",
        files={"text": ("text.txt", text)},
        follow_redirects=False,
    )
    assert response.status_code == status.HTTP_303_SEE_OTHER
    uri = response.headers["Location"]
    assert len(uri) > 20
    assert uri.startswith("/api/words/")
    response = wait_for_http_status(
        lambda: client.get(uri),
        max_wait_seconds=100,
    )
    print(response.status_code)
    print(response.text)
    return response.json()["count"]
