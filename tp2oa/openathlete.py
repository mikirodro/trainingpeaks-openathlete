"""Cliente mínimo de la API de OpenAthlete."""
import re
import time

import requests

from .config import validate_base_url

CODE = re.compile(r"[A-Z][A-Z0-9_]{2,63}")


class ApiError(RuntimeError):
    """Solo estado y código de la API: los cuerpos pueden llevar datos personales."""

    def __init__(self, status, code, path):
        super().__init__(f"HTTP {status} {code or ''} en {path}".strip())
        self.status, self.code = status, code


def _code(response):
    try:
        data = response.json()
    except ValueError:
        return None
    for key in ("code", "errorCode", "message", "error"):
        value = data.get(key) if isinstance(data, dict) else None
        if isinstance(value, str) and CODE.fullmatch(value):
            return value
    return None


class OpenAthleteClient:
    def __init__(self, base_url, email, password, *, allow_insecure_http=False, pause=0.12):
        validate_base_url(base_url, allow_insecure_http)
        self.base_url, self.email, self.password, self.pause = base_url.rstrip("/"), email, password, pause
        self.s = requests.Session()
        self.token = ""

    def login(self):
        r = self.s.post(self.base_url + "/auth/login", json={"email": self.email, "password": self.password},
                        allow_redirects=False, timeout=30)
        if r.status_code >= 300:
            raise ApiError(r.status_code, _code(r), "/auth/login")
        self.token = r.json()["accessToken"]

    def request(self, method, path, **kwargs):
        if not self.token:
            self.login()
        renewed = False
        for attempt in range(7):
            r = self.s.request(method, self.base_url + path, headers={"Authorization": "Bearer " + self.token},
                               allow_redirects=False, timeout=120, **kwargs)
            time.sleep(self.pause)
            if r.status_code == 401 and not renewed:
                renewed = True
                self.login()
            elif r.status_code == 429 and attempt < 6:
                time.sleep(min(60, float(r.headers.get("Retry-After") or 2 ** attempt)))
            else:
                break
        if r.status_code >= 300:
            raise ApiError(r.status_code, _code(r), path)
        return r.json() if r.content else None

    def events(self, start, end):
        return self.request("GET", "/event", params={"startDate": start, "endDate": end, "calendarSummary": "true"})

    def event(self, event_id):
        return self.request("GET", f"/event/{event_id}")

    def create_event(self, payload):
        return self.request("POST", "/event", json=payload)

    def link_activity(self, training_id, activity_id):
        return self.request("POST", f"/event/{training_id}/related-activity/{activity_id}")

    def import_file(self, kind, filename, content, name, sport=None):
        data = {"name": name[:100] or "TrainingPeaks"}
        if sport and kind != "fit":
            data["sport"] = sport
        return self.request("POST", f"/activity-import/{kind}", data=data,
                            files={"file": (filename, content, "application/octet-stream")})

    def comments(self, event_id):
        return self.request("GET", f"/messages/events/{event_id}/comments")["comments"]

    def comment(self, event_id, content):
        return self.request("POST", f"/messages/events/{event_id}/comments", json={"content": content})

    def upload_image(self, filename, content, purpose, thread_id=None):
        data = {"purpose": purpose}
        if thread_id:
            data["messageThreadId"] = str(thread_id)
        return self.request("POST", "/files/images", data=data,
                            files={"file": (filename, content, "image/jpeg")})["fileId"]

    def coach_notes(self):
        return self.request("GET", "/coach-notes")

    def create_coach_note(self, payload):
        return self.request("POST", "/coach-notes", json=payload)

    def metrics(self):
        return self.request("GET", "/metric")

    def create_metric(self, payload):
        return self.request("POST", "/metric", json=payload)

    def equipment(self):
        return self.request("GET", "/equipment")

    def create_equipment(self, payload):
        return self.request("POST", "/equipment", json=payload)

    def update_equipment(self, equipment_id, payload):
        return self.request("PATCH", f"/equipment/{equipment_id}", json=payload)
