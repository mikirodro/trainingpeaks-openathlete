import gzip
import json
from datetime import date
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from tp2oa.openathlete import ApiError
from tp2oa.state import State
from tp2oa.upload import Uploader

TODAY = date(2026, 1, 10)


class FakeOpenAthlete:
    base_url, email = "https://oa.example.invalid", "a@example.invalid"

    def __init__(self):
        self.store, self.posted, self.images, self.links, self.writes, self.next = [], {}, [], [], 0, 0

    def _event(self, **data):
        self.next += 1
        self.writes += 1
        self.store.append({"eventId": self.next, **data})
        return self.store[-1]

    def events(self, start, end):
        return [e for e in self.store if start[:10] <= e["startDate"][:10] <= end[:10]]

    def event(self, event_id):
        return {"eventId": event_id, "training": {"messageThreadId": 500 + event_id}}

    def create_event(self, payload):
        return self._event(**payload)

    def import_file(self, kind, filename, content, name, sport=None):
        assert content == b"FITDATA" and kind == "fit"
        return {
            k: v for k, v in self._event(type="ACTIVITY", name=name, startDate="2026-01-05T07:00:00+01:00").items() if k != "type"
        }

    def link_activity(self, training, activity):
        self.links.append((training, activity))

    def comments(self, event_id):
        return [{"content": c} for c in self.posted.get(event_id, [])]

    def comment(self, event_id, content):
        self.writes += 1
        self.posted.setdefault(event_id, []).append(content)

    def upload_image(self, filename, content, purpose, thread_id=None):
        self.images.append((purpose, thread_id))
        return f"00000000-0000-0000-0000-{len(self.images):012d}"

    def metrics(self):
        return [{"type": "WEIGHT", "date": "2026-01-05T00:00:00.000Z", "value": 80}]

    def create_metric(self, payload):
        self.writes += 1
        assert payload["type"] != "WEIGHT"
        return {}

    def equipment(self):
        return []


@pytest.fixture
def export_dir(tmp_path):
    workout = {
        "workoutId": 1,
        "workoutDay": "2026-01-05T00:00:00",
        "startTime": "2026-01-05T07:00:00",
        "workoutTypeValueId": 3,
        "title": "Rodaje",
        "totalTime": 1.0,
        "description": "Plan",
    }
    files = tmp_path / "workouts/1/files"
    files.mkdir(parents=True)
    (files / "9_ride.fit.gz").write_bytes(gzip.compress(b"FITDATA"))
    Image.new("RGB", (10, 10)).save(files / "3_plan.png")
    (tmp_path / "workouts/1/details.json").write_text(json.dumps({"attachmentFileInfos": [{"fileId": 3}]}))
    (tmp_path / "workouts.json").write_text(json.dumps([workout]))
    (tmp_path / "metrics.json").write_text(
        json.dumps(
            [{"timeStamp": "2026-01-05T06:00:00", "details": [{"label": "Weight", "value": 74}, {"label": "Pulse", "value": 45}]}]
        )
    )
    return tmp_path


def run(oa, root, **kwargs):
    return Uploader(oa, State(root / "upload.sqlite3"), root, ZoneInfo("Europe/Madrid"), today=TODAY, **kwargs).run()


def test_dry_run_writes_nothing(export_dir):
    oa = FakeOpenAthlete()
    stats = run(oa, export_dir)
    assert oa.writes == 0 and not oa.images
    assert stats["activities:nuevo"] == 1 and stats["planned:nuevo"] == 1 and stats["attachments:nuevo"] == 1


def test_apply_uploads_links_and_is_idempotent(export_dir):
    oa = FakeOpenAthlete()
    run(oa, export_dir, apply=True)
    assert len(oa.store) == 2 and oa.links == [(2, 1)]
    assert oa.images == [("MESSAGE", 502)]
    assert "](file:" in oa.posted[2][-1]
    writes = oa.writes
    stats = run(oa, export_dir, apply=True)
    assert oa.writes == writes and not any(k.endswith(":nuevo") for k in stats)


def test_existing_remote_events_are_respected(export_dir):
    oa = FakeOpenAthlete()
    oa._event(type="ACTIVITY", name="Garmin", startDate="2026-01-05T06:01:00.000Z")
    oa._event(type="TRAINING", name="Rodaje", sport="RUNNING", startDate="2026-01-04T23:00:00.000Z")
    stats = run(oa, export_dir, apply=True)
    assert len(oa.store) == 2
    assert stats["activities:ya_existe"] == 1 and stats["planned:ya_existe"] == 1
    assert oa.posted[2], "los adjuntos llegan también a la sesión ya existente"


def test_lost_state_does_not_duplicate_planned(export_dir):
    oa = FakeOpenAthlete()
    run(oa, export_dir, apply=True)
    (export_dir / "upload.sqlite3").unlink()
    run(oa, export_dir, apply=True)
    assert len(oa.store) == 2


def test_limit(export_dir):
    stats = run(FakeOpenAthlete(), export_dir, limit=0)
    assert stats["activities:pendiente_por_limite"] == 1


def test_auth_errors_stop_the_run(export_dir):
    oa = FakeOpenAthlete()

    def forbidden(*args, **kwargs):
        raise ApiError(403, None, "/metric")

    oa.create_metric = forbidden
    with pytest.raises(ApiError):
        run(oa, export_dir, apply=True)
