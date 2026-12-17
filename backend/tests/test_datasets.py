import json
import zipfile

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.datasets import import_loghub, import_rcaeval, metric_summary, postmortem_reference
from backend.app.main import create_app


def test_public_report_is_retrievable_but_not_verified(tmp_path):
    app = create_app(Settings(database=str(tmp_path / "workspace.db")))
    record = postmortem_reference(
        {
            "Title": "Database connection pool failure",
            "Company": "Example",
            "Summary": "Replica scaling exhausted database connections.",
            "URL": "https://example.org/report",
        },
        "https://www.postmortems.app/output/test.json",
    )
    assert app.state.store.import_reference(*record)
    assert not app.state.store.import_reference(*record)
    with TestClient(app) as client:
        stats = client.get("/api/stats").json()
        assert stats["external_references"] == 1
        assert stats["resolved"] == stats["duration_sample_size"] == 0
        assert client.post("/api/memories/sync").json()["pending"] == 0
        incident = client.post(
            "/api/incidents",
            json={
                "title": "Database connection pool exhausted",
                "service": "checkout",
                "description": "Database connection pool exhausted after replica scaling",
            },
        ).json()
        result = client.post(f"/api/incidents/{incident['id']}/investigate").json()
        evidence = result["analysis"]["evidence"][0]
        assert evidence["reference"] is True
        assert "External reference" in evidence["text"]
        assert "example.org/report" in evidence["text"]


def test_rcaeval_label_is_held_out(tmp_path):
    app = create_app(Settings(database=str(tmp_path / "workspace.db")))
    with zipfile.ZipFile(tmp_path / "RE1-OB.zip", "w") as archive:
        archive.writestr(
            "RE1-OB/secret-fault_cpu/1/data.csv", "time,frontend_cpu,backend_cpu\n1,1,2\n2,1,2\n3,8,2\n4,8,2\n"
        )
    assert import_rcaeval(app.state.store, tmp_path, 1) == 1
    assert import_rcaeval(app.state.store, tmp_path, 1) == 0
    case = app.state.store.list_incidents()[0]
    assert "secret-fault" not in json.dumps(case)
    assert "frontend_cpu" in case["logs"]
    assert case["feedback"] is None
    assert app.state.store.memories() == []
    assert "secret-fault" in (tmp_path / "rcaeval-answer-key.json").read_text()


def test_metric_summary_excludes_labels_and_time():
    result = metric_summary(b"time,label,service_cpu\n1,0,1\n2,0,1\n3,1,3\n4,1,3\n")
    assert result == "service_cpu: first-half mean=1; second-half mean=3"


def test_loghub_case_is_open_and_idempotent(tmp_path):
    store = create_app(Settings(database=str(tmp_path / "workspace.db"))).state.store
    (tmp_path / "HDFS_2k.log").write_text("WARN HDFS connection interrupted\nINFO healthy", encoding="utf-8")
    assert import_loghub(store, tmp_path)
    assert not import_loghub(store, tmp_path)
    case = store.list_incidents()[0]
    assert case["status"] == "open"
    assert case["feedback"] is None
    assert "LogHub" in case["description"]
    assert "WARN HDFS" in case["logs"]
    assert not store.memories()


def test_public_dataset_status_excludes_private_records_and_answers(tmp_path):
    app = create_app(Settings(database=str(tmp_path / "workspace.db"), api_key="a" * 32))
    store = app.state.store
    record = postmortem_reference(
        {"Title": "Database outage", "Company": "Example", "Summary": "Pool exhausted"},
        "https://www.postmortems.app/output/test.json",
    )
    assert store.import_reference(*record)
    (tmp_path / "HDFS_2k.log").write_text("WARN HDFS connection interrupted", encoding="utf-8")
    assert import_loghub(store, tmp_path)
    store.create({"title": "Private incident", "service": "internal"})
    with TestClient(app) as client:
        response = client.get("/api/datasets/status")
        assert response.status_code == 200
        status = response.json()
        assert status["postmortems"] == {"references": 1, "hindsight_synced": 0}
        assert status["loghub"] == {"cases": 1}
        assert status["rcaeval"]["model_accuracy_measured"] is False
        assert "Private incident" not in response.text
        assert "Pool exhausted" not in response.text
        assert "WARN HDFS" not in response.text
        assert "answer_key" not in response.text
        assert client.get("/api/memories").status_code == 401
        assert client.get("/api/incidents").status_code == 401
