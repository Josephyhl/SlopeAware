"""Backend start-up and responses (Phase 12F)."""

import threading

import pytest
from fastapi.testclient import TestClient

from slopeaware.api import app as api
from slopeaware.api import workers
from slopeaware.api.config import Settings
from slopeaware.ml import frozen
from tests.test_api import A, ApiClient, B, wait
from tests.test_model_integration import needs_release
from tests.test_pipeline import NOW, dem  # noqa: F401


@pytest.fixture
def finished(dem, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr("slopeaware.pipeline.run.pd.Timestamp.now", lambda tz=None: NOW)
    settings = Settings(data_dir=tmp_path / "api", dem_cache=tmp_path / "dem", workers=1)
    with TestClient(api.create_app(settings, ApiClient(dem))) as c:
        route = c.post("/api/routes", json={"origin": A, "destination": B}).json()["routes"][0]
        body = {"route_id": route["id"], "departure_utc": "2026-12-26T12:00Z"}
        id = c.post("/api/analysis", json=body).json()["id"]
        assert wait(c, id)["status"] in ("completed", "partial")
        yield c, id


def test_large_responses_are_compressed_only_for_clients_that_accept_it(finished):
    c, id = finished
    url = f"/api/analysis/{id}"
    packed = c.get(url, headers={"Accept-Encoding": "gzip"})
    plain = c.get(url, headers={"Accept-Encoding": "identity"})
    assert packed.headers["content-encoding"] == "gzip" and "content-encoding" not in plain.headers
    assert packed.json() == plain.json()
    assert int(packed.headers["content-length"]) < 0.4 * int(plain.headers["content-length"])
    status = c.get(url + "/status", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in status.headers


@pytest.mark.parametrize("warm", [True, False])
def test_the_model_loads_with_the_server_when_asked(tmp_path, monkeypatch, warm):
    loaded = threading.Event()
    monkeypatch.setattr(api, "load_model", loaded.set)
    settings = Settings(data_dir=tmp_path, workers=1, warm_start=warm)
    with TestClient(api.create_app(settings, client=object())):
        assert loaded.wait(5 if warm else 0.2) == warm


def test_a_missing_model_does_not_stop_the_server(monkeypatch, caplog):
    def missing():
        raise frozen.ModelUnavailable("Model release not found")

    monkeypatch.setattr(frozen, "release", missing)
    workers.load_model()
    assert "could not be loaded" in caplog.text


@needs_release
def test_requests_during_the_load_wait_for_one_load(monkeypatch):
    calls, real = [], frozen.load_release

    def slow(folder):
        calls.append(folder)
        return real(folder)

    monkeypatch.setattr(frozen, "load_release", slow)
    frozen.release.cache_clear()
    out, threads = [], []
    for _ in range(4):
        threads.append(threading.Thread(target=lambda: out.append(frozen.release())))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1 and all(o is out[0] for o in out)
