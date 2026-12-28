"""Conversiones puras TrainingPeaks → OpenAthlete (sin red ni disco)."""
import json
import unicodedata
from datetime import datetime, timedelta

SPORTS = {1: "SWIMMING", 2: "CYCLING", 3: "RUNNING", 4: "DUATHLON", 5: "WORKOUT", 8: "MOUNTAIN_BIKE_RIDE",
          9: "STRENGTH", 10: "WORKOUT", 11: "NORDIC_SKI", 12: "ROWING", 13: "WALK", 100: "OTHER"}
REST_DAY = 7
EVENT_SPORTS = {"RunningRoad": "RUNNING", "RunningTrail": "TRAIL_RUNNING", "RunningTrack": "RUNNING",
                "CyclingRoad": "CYCLING", "CyclingMountain": "MOUNTAIN_BIKE_RIDE", "MultisportTriathlon": "TRIATHLON",
                "MultisportDuathlon": "DUATHLON", "SwimmingOpenWater": "SWIMMING"}
STEP_TYPES = {"warmUp": "WARMUP", "coolDown": "COOLDOWN", "active": "INTERVAL_ACTIVE",
              "rest": "INTERVAL_REST", "recovery": "INTERVAL_REST"}
# etiqueta de TrainingPeaks -> (tipo de OpenAthlete, índice si el valor es [mín, máx, media])
METRICS = {"Weight": ("WEIGHT", None), "BMI": ("BMI", None), "Percent Fat": ("BODY_FAT", None),
           "Muscle Mass": ("MUSCLE_MASS", None), "Water Percent": ("BODY_WATER", None), "Pulse": ("HR_REST", None),
           "HRV": ("HRV_LAST_NIGHT_AVG", None), "Sleep Hours": ("SLEEP_DURATION", None),
           "Time in Deep Sleep": ("SLEEP_DEEP_DURATION", None), "Time in Light Sleep": ("SLEEP_LIGHT_DURATION", None),
           "Time in REM Sleep": ("SLEEP_REM_DURATION", None), "Time Awake": ("SLEEP_AWAKE_DURATION", None)}
STRESS = (("STRESS_MAX", 1), ("STRESS_AVERAGE", 2))


def sport_of(workout):
    return SPORTS.get(workout.get("workoutTypeValueId"), "OTHER")


def normalize(name):
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return " ".join(plain.casefold().split())


def local_time(value, tz):
    stamp = datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=tz)


def is_completed(workout):
    return bool(workout.get("totalTime") or workout.get("distance"))


def has_plan(workout):
    return bool(workout.get("structure") or workout.get("totalTimePlanned") or workout.get("distancePlanned")
                or (workout.get("description") or "").strip() or (workout.get("coachComments") or "").strip())


def _target(target, metric, sport):
    low, high = target.get("minValue"), target.get("maxValue")
    if low is None and high is None:
        return None
    percent = {"percentOfFtp": ("POWER", "FTP_RUNNING" if "RUN" in sport else "FTP_CYCLING"),
               "percentOfThresholdPace": ("PACE", "PACE_THRESHOLD"),
               "percentOfThresholdHr": ("HEARTRATE", "HR_THRESHOLD"),
               "percentOfMaxHr": ("HEARTRATE", "HR_MAX")}
    if target.get("unit") == "roundOrStridePerMinute":
        kind, reference, scale = "CADENCE", None, 1
    elif metric in percent:
        (kind, reference), scale = percent[metric], 0.01
    elif metric == "rpe":
        kind, reference, scale = "RPE", None, 1
    else:
        return None
    out = {"targetType": kind}
    if reference:
        out["metricType"] = reference
    if low is not None and high is not None and low != high:
        out.update(targetMin=round(min(low, high) * scale, 4), targetMax=round(max(low, high) * scale, 4))
    else:
        out["targetValue"] = round((low if low is not None else high) * scale, 4)
    return out


def _step(step, metric, sport):
    length = step.get("length") or {}
    unit, value = length.get("unit"), length.get("value")
    scales = {"second": ("TIME", 1), "minute": ("TIME", 60), "hour": ("TIME", 3600), "meter": ("DISTANCE", 1),
              "kilometer": ("DISTANCE", 1000), "mile": ("DISTANCE", 1609.344)}
    out = {"stepType": STEP_TYPES.get(step.get("intensityClass"), "STEADY"), "durationType": "OPEN",
           "targets": [t for t in (_target(x, metric, sport) for x in step.get("targets") or []) if t]}
    if not step.get("openDuration") and unit in scales and value:
        out["durationType"], scale = scales[unit]
        out["durationValue"] = round(value * scale)
    elif unit == "repetition" and value:
        out.update(durationType="REPS", durationValue=value)
    if step.get("name"):
        out["name"] = step["name"]
    if step.get("notes"):
        out["notes"] = step["notes"]
    return out


def steps(structure, sport):
    """Bloques de la sesión. OpenAthlete admite un solo nivel de repetición, igual que TrainingPeaks."""
    if isinstance(structure, str):
        structure = json.loads(structure)
    if not structure:
        return []
    metric = structure.get("primaryIntensityMetric")
    out = []
    for block in structure.get("structure") or []:
        children = [_step(s, metric, sport) for s in block.get("steps") or []]
        length = block.get("length") or {}
        times = int(length.get("value") or 1) if length.get("unit") == "repetition" else 1
        if block.get("type") == "repetition" and times > 1 and children:
            out.append({"stepType": "REPEAT", "targets": [],
                        "repeatBlock": {"repetitions": min(times, 99), "childSteps": children}})
        else:
            out.extend(children)
    return out


def marker(kind, ident):
    return f"Ref TrainingPeaks: {kind}-{ident}"


def training_event(workout, tz, extra_text=""):
    sport = sport_of(workout)
    start = local_time(workout.get("startTimePlanned") or workout.get("startTime") or workout["workoutDay"], tz)
    duration = round(workout["totalTimePlanned"] * 3600) if workout.get("totalTimePlanned") else None
    parts = [(workout.get("description") or "").strip()]
    if (workout.get("coachComments") or "").strip():
        parts.append("Comentarios del entrenador:\n" + workout["coachComments"].strip())
    parts += [extra_text.strip(), marker("sesion", workout["workoutId"])]
    payload = {"type": "TRAINING", "sport": sport, "name": (workout.get("title") or "Entrenamiento")[:100],
               "startDate": start.isoformat(), "endDate": (start + timedelta(seconds=duration or 0)).isoformat(),
               "description": "\n\n".join(p for p in parts if p),
               "goalDuration": duration, "goalDistance": workout.get("distancePlanned") or None,
               "goalElevationGain": workout.get("elevationGainPlanned") or None}
    blocks = steps(workout.get("structure"), sport)
    if blocks:
        payload["workout"] = {"steps": blocks}
    return payload


def manual_activity(workout, tz):
    """Para sesiones hechas sin archivo importable."""
    start = local_time(workout.get("startTime") or workout["workoutDay"], tz)
    payload = {"type": "ACTIVITY", "sport": sport_of(workout), "name": (workout.get("title") or "Actividad")[:100],
               "startDate": start.isoformat(),
               "endDate": (start + timedelta(hours=workout.get("totalTime") or 0)).isoformat(),
               "description": marker("actividad", workout["workoutId"])}
    if workout.get("distance"):
        payload["distance"] = min(workout["distance"], 1_000_000)
    if workout.get("elevationGain"):
        payload["elevationGain"] = min(workout["elevationGain"], 30_000)
    return payload


def competition_event(event, tz):
    start = local_time(event["eventDate"], tz)
    goal = (((event.get("goals") or {}).get("time") or {}).get("value"))
    text = [event.get("description"), event.get("comment"), marker("evento", event["id"])]
    priority = event.get("atpPriority")
    payload = {"type": "COMPETITION", "name": (event.get("name") or "Competición")[:100],
               "sport": EVENT_SPORTS.get(event.get("eventType"), "OTHER"),
               "startDate": start.isoformat(), "endDate": start.isoformat(),
               "description": "\n\n".join(t for t in text if t),
               "goalDistance": event.get("distance") if event.get("distanceUnits") == "Meters" else None,
               "goalDuration": round(goal * 3600) if goal else None}
    if priority in ("A", "B", "C"):
        payload["priority"] = priority
    return payload


def note_event(kind, ident, name, description, day, tz, last_day=None):
    start, end = local_time(day, tz), local_time(last_day or day, tz)
    text = "\n\n".join(t for t in ((description or "").strip(), marker(kind, ident)) if t)
    return {"type": "NOTE", "name": (name or "Nota")[:100], "startDate": start.isoformat(),
            "endDate": end.isoformat(), "description": text}


def metrics(rows):
    """Una medida por tipo y día (la última registrada)."""
    out = {}
    for row in sorted(rows, key=lambda r: r["timeStamp"]):
        day = row["timeStamp"][:10]
        for detail in row.get("details") or []:
            label, value = detail.get("label"), detail.get("value")
            pairs = []
            if label in METRICS:
                pairs = [(METRICS[label][0], value)]
            elif label == "Stress Level" and isinstance(value, list) and len(value) == 3:
                pairs = [(kind, value[i]) for kind, i in STRESS]
            for kind, number in pairs:
                if isinstance(number, (int, float)) and number > 0:
                    out[(day, kind)] = {"type": kind, "date": day, "value": round(number, 3),
                                        "notes": "TrainingPeaks"}
    return [out[key] for key in sorted(out)]


def thresholds(settings, day):
    """Umbrales actuales, necesarios para que los objetivos en % tengan valor."""
    def zone(name, sport=0):
        return next((z for z in settings.get(name) or [] if z.get("workoutTypeId") == sport), {})

    run_speed = zone("speedZones", 3).get("threshold")
    values = {"FTP_CYCLING": zone("powerZones").get("threshold"),
              "HR_THRESHOLD": zone("heartRateZones").get("threshold"),
              "HR_MAX": zone("heartRateZones").get("maximumHeartRate"),
              "PACE_THRESHOLD": run_speed * 3.6 if run_speed else None}  # km/h en OpenAthlete
    return [{"type": k, "date": day, "value": round(v, 2), "notes": "TrainingPeaks"} for k, v in values.items() if v]


def equipment(item):
    kind = {1: "BIKE", 2: "SHOE"}.get(item.get("type"))
    if not kind:
        return None
    payload = {"name": (item.get("name") or item.get("model") or kind)[:100], "type": kind, "isDefault": False,
               "sports": ["CYCLING"] if kind == "BIKE" else ["RUNNING"]}
    if item.get("startingDistance"):
        payload["distanceOffset"] = max(0, item["startingDistance"])
    return payload
