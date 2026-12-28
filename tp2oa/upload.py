"""Sube la exportación a OpenAthlete rellenando huecos: nunca modifica ni borra lo que ya hay."""
import collections
import gzip
import json
import logging
from datetime import date, datetime, timedelta

from . import attachments, convert
from .openathlete import ApiError

log = logging.getLogger("tp2oa.upload")
SECTIONS = ("metrics", "equipment", "activities", "planned", "events", "notes", "attachments")
SAME_START = timedelta(minutes=3)


def _when(event):
    return datetime.fromisoformat(event["startDate"].replace("Z", "+00:00"))


def _find_key(obj, key):
    if isinstance(obj, dict):
        if isinstance(obj.get(key), int):
            return obj[key]
        obj = list(obj.values())
    for value in obj if isinstance(obj, list) else []:
        found = _find_key(value, key)
        if found:
            return found
    return None


class Uploader:
    def __init__(self, oa, state, root, tz, *, apply=False, since=None, limit=None, today=None):
        self.oa, self.state, self.root, self.tz = oa, state, root, tz
        self.apply, self.since, self.limit = apply, since, limit
        self.today = today or date.today()
        self.target = f"{oa.base_url}|{oa.email.lower()}"
        self.stats = collections.Counter()
        self.workouts = self._load("workouts.json")
        self.existing = []

    def _load(self, name):
        path = self.root / name
        return (json.loads(path.read_text(encoding="utf-8")) or []) if path.exists() else []

    def _selected(self, day):
        return not self.since or day[:10] >= self.since

    def _room(self, section):
        return self.limit is None or self.stats[f"{section}:nuevo"] < self.limit

    def _done(self, key):
        return self.state.get(self.target, key)

    def _remember(self, key, oa_id=""):
        if self.apply:
            self.state.put(self.target, key, oa_id)

    def _create(self, section, key, action):
        """Ejecuta `action` solo con --apply; en simulación únicamente cuenta."""
        if not self._room(section):
            self.stats[f"{section}:pendiente_por_limite"] += 1
            return None
        if not self.apply:
            self.stats[f"{section}:nuevo"] += 1
            return None
        try:
            result = action()
        except ApiError as error:
            self.stats[f"{section}:error"] += 1
            log.warning("%s %s: %s", section, key, error)
            if error.status in (401, 403, 503):
                raise
            return None
        if isinstance(result, dict) and result.get("duplicate"):
            self.stats[f"{section}:ya_existe"] += 1
        else:
            self.stats[f"{section}:nuevo"] += 1
        oa_id = result.get("eventId", "") if isinstance(result, dict) else ""
        self._remember(key, oa_id)
        if oa_id and isinstance(result, dict) and "startDate" in result:
            self.existing.append({"type": "ACTIVITY", **result} if section == "activities" else result)
        return result

    def run(self, only=SECTIONS):
        days = [w["workoutDay"][:10] for w in self.workouts]
        days += [e["eventDate"][:10] for e in self._load("events.json")]
        days += [n["noteDate"][:10] for n in self._load("calendar_notes.json")]
        if days:
            first = date.fromisoformat(min(days)) - timedelta(days=2)
            last = date.fromisoformat(max(days)) + timedelta(days=2)
            while first <= last:  # por tramos, para no pedir años de golpe
                stop = min(first + timedelta(days=180), last)
                self.existing += self.oa.events(f"{first}T00:00:00.000Z", f"{stop}T23:59:59.999Z")
                first = stop + timedelta(days=1)
            self.existing = list({e["eventId"]: e for e in self.existing}.values())
        for section in SECTIONS:
            if section in only:
                getattr(self, "_" + section)()
        return dict(sorted(self.stats.items()))

    # --- búsquedas en lo que ya existe -------------------------------------------------
    def _marked(self, marker):
        return next((e for e in self.existing if marker in (e.get("description") or "").splitlines()), None)

    def _activity_at(self, start):
        return next((e for e in self.existing
                     if e.get("type") == "ACTIVITY" and abs(_when(e) - start) <= SAME_START), None)

    def _same_day(self, kind, day, name=None, sport=None):
        claimed = self.state.claimed(self.target)
        matches = [e for e in self.existing
                   if e.get("type") == kind and _when(e).astimezone(self.tz).date().isoformat() == day
                   and str(e["eventId"]) not in claimed]
        by_name = [e for e in matches if convert.normalize(e.get("name")) == convert.normalize(name)]
        return next(iter(by_name or [e for e in matches if sport and e.get("sport") == sport]), None)

    # --- secciones ---------------------------------------------------------------------
    def _metrics(self):
        current = self.oa.metrics()
        existing = {(m["date"][:10], m["type"]) for m in current}
        kinds = {m["type"] for m in current}
        settings = self._load("profile/settings.json") or {}
        # Los umbrales solo se añaden si no hay ninguno de ese tipo.
        rows = [t for t in convert.thresholds(settings, self.today.isoformat()) if t["type"] not in kinds]
        rows += [m for m in convert.metrics(self._load("metrics.json")) if self._selected(m["date"])]
        for row in rows:
            key = f"metric:{row['type']}:{row['date']}"
            if (row["date"], row["type"]) in existing or self._done(key) is not None:
                self.stats["metrics:ya_existe"] += 1
                continue
            self._create("metrics", key, lambda row=row: self.oa.create_metric(row))

    def _equipment(self):
        items = self._load("profile/equipment.json")
        if not items:
            return
        have = {convert.normalize(e.get("name")) for e in self.oa.equipment()}
        for item in items:
            payload, key = convert.equipment(item), f"equipment:{item['equipmentId']}"
            if not payload:
                continue
            if self._done(key) is not None or convert.normalize(payload["name"]) in have:
                self.stats["equipment:ya_existe"] += 1
                continue

            retired = bool(item.get("retired"))

            def action(payload=payload, retired=retired):
                created = self.oa.create_equipment(payload)
                if retired:
                    self.oa.update_equipment(created.get("equipmentId") or created.get("id"), {"retired": True})
                return {}
            self._create("equipment", key, action)

    def _activity_file(self, workout_id):
        for path in sorted((self.root / f"workouts/{workout_id}/files").glob("*")):
            name = path.name.lower().removesuffix(".gz")
            kind = name.rsplit(".", 1)[-1]
            if kind in ("fit", "gpx", "tcx"):
                data = path.read_bytes()
                if path.name.lower().endswith(".gz"):
                    data = gzip.decompress(data)
                return kind, name, data
        return None

    def _activities(self):
        for workout in self.workouts:
            day = workout["workoutDay"][:10]
            if not (convert.is_completed(workout) and self._selected(day)) or day > self.today.isoformat():
                continue
            key = f"activity:{workout['workoutId']}"
            if self._done(key) is not None:
                self.stats["activities:ya_existe"] += 1
                continue
            start = convert.local_time(workout.get("startTime") or workout["workoutDay"], self.tz)
            found = self._marked(convert.marker("actividad", workout["workoutId"])) or (
                self._activity_at(start) if workout.get("startTime")
                else self._same_day("ACTIVITY", day, workout.get("title"), convert.sport_of(workout)))
            if found:
                self.stats["activities:ya_existe"] += 1
                self._remember(key, found["eventId"])
                continue
            file = self._activity_file(workout["workoutId"])
            self._create("activities", key, lambda w=workout, f=file: self._import(w, f))

    def _import(self, workout, file):
        if file:
            kind, name, data = file
            try:
                return self.oa.import_file(kind, name, data, workout.get("title") or "TrainingPeaks",
                                           convert.sport_of(workout))
            except ApiError as error:
                if error.status == 409:  # ya está, llegó por otra vía
                    return {"duplicate": True}
                if error.status not in (400, 413):
                    raise
                log.warning("actividad %s: archivo rechazado (%s); se crea manual", workout["workoutId"], error.code)
        return self.oa.create_event(convert.manual_activity(workout, self.tz))

    def _attachment_paths(self, workout_id):
        details = self._load(f"workouts/{workout_id}/details.json") or {}
        files = self.root / f"workouts/{workout_id}/files"
        return [p for info in details.get("attachmentFileInfos") or []
                for p in sorted(files.glob(f"{info['fileId']}_*"))]

    def _planned(self):
        for workout in self.workouts:
            day = workout["workoutDay"][:10]
            future = day >= self.today.isoformat()
            files = self._attachment_paths(workout["workoutId"])
            text = (workout.get("description") or "").strip() or (workout.get("coachComments") or "").strip()
            # Lo hecho sin plan escrito queda solo como actividad.
            relevant = future or not convert.is_completed(workout) or files or workout.get("structure") or text
            if not (self._selected(day) and (convert.has_plan(workout) or files) and relevant):
                continue
            if workout.get("workoutTypeValueId") == convert.REST_DAY:
                self._note("descanso", workout["workoutId"], workout.get("title") or "Descanso",
                           workout.get("description"), workout["workoutDay"])
                continue
            key = f"planned:{workout['workoutId']}"
            if self._done(key) is not None:
                self.stats["planned:ya_existe"] += 1
                self._link(workout)
                continue
            found = self._marked(convert.marker("sesion", workout["workoutId"])) or self._same_day(
                "TRAINING", day, workout.get("title"), convert.sport_of(workout))
            if found:  # p. ej. creada desde Garmin: se respeta tal cual
                self.stats["planned:ya_existe"] += 1
                self._remember(key, found["eventId"])
            else:
                text = "\n\n".join(f"Adjunto {p.name.split('_', 1)[1]}:\n{attachments.text(p)}" for p in files
                                   if p.suffix.lower() == ".pdf")
                self._create("planned", key,
                             lambda w=workout, t=text: self.oa.create_event(convert.training_event(w, self.tz, t)))
            self._link(workout)

    def _link(self, workout):
        """Une la sesión planificada con su actividad, si ambas están y aún no lo están."""
        wid = workout["workoutId"]
        planned, done = self._done(f"planned:{wid}"), self._done(f"activity:{wid}")
        if not (self.apply and planned and done and self._done(f"link:{wid}") is None):
            return
        try:
            self.oa.link_activity(int(planned), int(done))
            self.stats["planned:enlazada"] += 1
        except ApiError as error:  # ya enlazada por OpenAthlete o por otra actividad
            if error.status not in (400, 404, 409):
                raise
        self._remember(f"link:{wid}")

    def _note(self, kind, ident, name, description, day, last_day=None):
        key = f"note:{kind}:{ident}"
        if self._done(key) is not None:
            self.stats["notes:ya_existe"] += 1
            return
        found = self._marked(convert.marker(kind, ident))
        if found:
            self.stats["notes:ya_existe"] += 1
            self._remember(key, found["eventId"])
            return
        payload = convert.note_event(kind, ident, name, description, day, self.tz, last_day)
        self._create("notes", key, lambda: self.oa.create_event(payload))

    def _notes(self):
        for note in self._load("calendar_notes.json"):
            if self._selected(note["noteDate"]):
                self._note("nota", note["id"], note.get("title"), note.get("description"), note["noteDate"])
        for row in self._load("availability.json"):
            if self._selected(row["startDate"]):
                self._note("disponibilidad", row["id"], "No disponible: " + (row.get("reason") or ""),
                           row.get("description"), row["startDate"], row.get("endDate"))

    def _events(self):
        for event in self._load("events.json"):
            day = event["eventDate"][:10]
            if not self._selected(day):
                continue
            key = f"event:{event['id']}"
            found = self._marked(convert.marker("evento", event["id"])) or self._same_day(
                "COMPETITION", day, event.get("name"), convert.competition_event(event, self.tz)["sport"])
            if self._done(key) is not None or found:
                self.stats["events:ya_existe"] += 1
                if found:
                    self._remember(key, found["eventId"])
                continue
            self._create("events", key, lambda e=event: self.oa.create_event(convert.competition_event(e, self.tz)))

    # --- adjuntos ----------------------------------------------------------------------
    def _attachments(self):
        for workout in self.workouts:
            wid = workout["workoutId"]
            if not self._selected(workout["workoutDay"]):
                continue
            files = self._attachment_paths(wid)
            if not files:
                continue
            event_id = self._done(f"planned:{wid}") or self._done(f"activity:{wid}")
            pending = [p for p in files if self._done(f"attachment:{wid}:{p.name}") is None]
            self.stats["attachments:ya_existe"] += len(files) - len(pending)
            for path in pending:
                if not self.apply:
                    self.stats["attachments:nuevo"] += 1
                elif not event_id:
                    self.stats["attachments:sin_sesion"] += 1
                else:
                    self._create("attachments", f"attachment:{wid}:{path.name}",
                                 lambda p=path, e=int(event_id): self._comment_file(e, p))
        for note in self._load("calendar_notes.json"):
            if not (note.get("attachments") and self._selected(note["noteDate"])):
                continue
            for path in sorted((self.root / f"notes/{note['id']}").glob("*")):
                key = f"attachment:note{note['id']}:{path.name}"
                if self._done(key) is not None:
                    self.stats["attachments:ya_existe"] += 1
                    continue
                self._create("attachments", key, lambda n=note, p=path: self._notebook(n, p))

    def _comment_file(self, event_id, path):
        name = path.name.split("_", 1)[1]
        title = f"📎 {name}"
        posted = [c["content"] for c in self.oa.comments(event_id)]
        if any(c.startswith(title) and "](file:" in c for c in posted):
            return {}
        pages = attachments.images(path)
        if not pages:
            raise ApiError(415, "UNSUPPORTED_ATTACHMENT", name)
        # El primer comentario crea el hilo que las imágenes necesitan.
        if title not in posted:
            self.oa.comment(event_id, title)
        thread = _find_key(self.oa.event(event_id), "messageThreadId")
        if not thread:
            raise ApiError(500, "NO_COMMENT_THREAD", f"/event/{event_id}")
        refs = [f"![{i}](file:{self.oa.upload_image(f'{i}.jpg', page, 'MESSAGE', thread)})"
                for i, page in enumerate(pages, 1)]
        self.oa.comment(event_id, title + "\n" + "\n".join(refs))
        return {}

    def _notebook(self, note, path):
        """Las notas de calendario no admiten comentarios: la imagen va a una nota privada."""
        title = (note.get("title") or "Adjunto")[:120]
        refs = [f"![{i}](file:{self.oa.upload_image(f'{i}.jpg', page, 'COACH_NOTE')})"
                for i, page in enumerate(attachments.images(path), 1)]
        if refs:
            self.oa.create_coach_note({"title": title, "content": f"{note['noteDate'][:10]}\n" + "\n".join(refs),
                                       "pinned": False})
        return {}
