"""Descarga todos los datos propios a DATA_DIR. Reanudable."""
import json
import logging
import re
from datetime import date, timedelta

log = logging.getLogger("tp2oa.export")


def safe_name(name, fallback):
    return re.sub(r"[^\w.\-]", "_", name or str(fallback)).lstrip(".")[-120:] or str(fallback)


def save(root, name, obj):
    path = root / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False, indent=1).encode())
    tmp.replace(path)


def windows(start, end, days=90):
    while start <= end:
        stop = min(start + timedelta(days=days - 1), end)
        yield start.isoformat(), stop.isoformat()
        start = stop + timedelta(days=1)


def export(tp, root, since_year=2005, refresh_days=30):
    today = date.today()
    start, future = date(since_year, 1, 1), date(today.year + 1, 12, 31)

    def ranged(template, end):
        rows = []
        for a, b in windows(start, end):
            chunk = tp.get(template.format(a, b))
            if chunk is None and tp.errors:
                # Un hueco silencioso dejaría la exportación incompleta.
                raise RuntimeError(f"Fallo al leer {tp.errors[-1]['path']} (HTTP {tp.errors[-1]['status']})")
            rows += chunk or []
        return rows

    tp.login()
    user = (tp.get("users/v3/user") or {}).get("user")
    if not user:
        raise RuntimeError("No se pudo leer el perfil")
    athlete = user["athletes"][0]["athleteId"]
    save(root, "profile/user.json", user)
    f1, f6 = f"fitness/v1/athletes/{athlete}", f"fitness/v6/athletes/{athlete}"
    for name in ("settings", "equipment", "notes", "poollengthsettings", "coaches/primary", "coaches/shared", "goallists"):
        save(root, f"profile/{name.replace('/', '_')}.json", tp.get(f"{f1}/{name}"))

    workouts = {w["workoutId"]: w for w in ranged(f6 + "/workouts/{}/{}", future)}
    save(root, "workouts.json", sorted(workouts.values(), key=lambda w: w["workoutDay"]))
    log.info("entrenamientos: %d", len(workouts))

    for name, template, end in (
            ("metrics", f"metrics/v3/athletes/{athlete}/consolidatedtimedmetrics/{{}}/{{}}", today),
            ("nutrition", f1 + "/nutrition/{}/{}", future),
            ("events", f6 + "/events/{}/{}", future),
            ("calendar_notes", f1 + "/calendarNote/{}/{}", future),
            ("availability", f1 + "/availability/{}/{}", future)):
        rows = ranged(template, end)
        save(root, f"{name}.json", rows)
        log.info("%s: %d", name, len(rows))

    for note in json.loads((root / "calendar_notes.json").read_text()):
        for att in note.get("attachments") or []:
            target = f"notes/{note['id']}/{att['id']}_{safe_name(att.get('fileName'), att['id'])}"
            if not (root / target).exists():
                blob = tp.get(f"{f1}/calendarNote/{note['id']}/attachments/{att['id']}/raw", binary=True)
                if blob:
                    save(root, target, blob)

    libraries = tp.get("exerciselibrary/v2/libraries") or []
    for library in libraries:
        library["items"] = tp.get(f"exerciselibrary/v2/libraries/{library['exerciseLibraryId']}/items")
    save(root, "libraries.json", libraries)
    save(root, "plans.json", tp.get("plans/v1/plans"))

    recent = (today - timedelta(days=refresh_days)).isoformat()
    for i, (wid, workout) in enumerate(workouts.items(), 1):
        _workout(tp, root, f6, athlete, wid, workout, fresh=workout["workoutDay"][:10] >= recent)
        if i % 100 == 0:
            log.info("detalle %d/%d", i, len(workouts))
    save(root, "errors.json", tp.errors)
    return len(tp.errors)


def _workout(tp, root, f6, athlete, wid, workout, *, fresh):
    folder = f"workouts/{wid}"
    cache = root / folder / "details.json"
    details = json.loads(cache.read_text()) if cache.exists() and not fresh else tp.get(f"{f6}/workouts/{wid}/details")
    if details is None:
        return
    complete = True
    if workout.get("completed") or workout.get("totalTime"):
        if fresh or not (root / folder / "records.json").exists():
            records = tp.get(f"personalrecord/v2/athletes/{athlete}/workouts/{wid}?displayPeaksForBasic=true")
            if records is None:
                complete = False
            else:
                save(root, f"{folder}/records.json", records)
    for kind, route in (("workoutDeviceFileInfos", "rawfiledata/{}"), ("attachmentFileInfos", "attachments/{}/raw")):
        for info in details.get(kind) or []:
            fid = info.get("fileId") or info.get("fileSystemId")
            target = f"{folder}/files/{fid}_{safe_name(info.get('fileName'), fid)}"
            if not (root / target).exists():
                ref = info.get("fileSystemId") if kind == "workoutDeviceFileInfos" else fid
                blob = tp.get(f"{f6}/workouts/{wid}/" + route.format(ref), binary=True)
                if blob:
                    save(root, target, blob)
                else:
                    complete = False
    if complete:
        save(root, f"{folder}/details.json", details)  # al final: marca el entrenamiento como completo
