"""Genera tablas CSV en data/derived/ a partir de la exportación (sin conexión).

PMC, zonas y curvas se calculan aquí con los datos propios; no son los informes Premium de TrainingPeaks.
"""

import collections
import csv
import glob
import json
from datetime import date, timedelta
from pathlib import Path

SPORT = {
    1: "Natacion",
    2: "Bici",
    3: "Carrera",
    4: "Brick",
    5: "Cross",
    6: "Carrera intervalos",
    7: "Descanso",
    8: "MTB",
    9: "Fuerza",
    10: "Personalizado",
    11: "Esqui fondo",
    12: "Remo",
    13: "Caminar",
    100: "Otro",
}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def report(D):
    out = D / "derived"
    out.mkdir(mode=0o700, exist_ok=True)

    def table(name, header, rows):
        rows = list(rows)
        with open(out / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
        print(f"{name}: {len(rows)} filas")

    today = date.today()
    workouts = load(D / "workouts.json")
    info = {
        w["workoutId"]: (w["workoutDay"][:10], SPORT.get(w["workoutTypeValueId"], str(w["workoutTypeValueId"]))) for w in workouts
    }

    cols = [
        "workoutId",
        "workoutDay",
        "sport",
        "title",
        "totalTime",
        "totalTimePlanned",
        "distance",
        "distancePlanned",
        "tssActual",
        "tssPlanned",
        "if",
        "heartRateAverage",
        "powerAverage",
        "normalizedPowerActual",
        "velocityAverage",
        "elevationGain",
        "calories",
        "rpe",
        "feeling",
    ]
    table("entrenamientos.csv", cols, ([info[w["workoutId"]][1] if c == "sport" else w.get(c) for c in cols] for w in workouts))

    # El TSS de TrainingPeaks en carrera con potencia se calcula contra el umbral de potencia general (de bici).
    # La versión "ajustada" estima esas sesiones por ritmo, con el umbral de carrera actual para todo el histórico.
    zones = load(D / "profile/settings.json").get("speedZones") or []
    threshold = next((z["threshold"] for z in zones if z.get("workoutTypeId") == 3), None)

    def adjusted(w):
        ngp = w.get("normalizedSpeedActual")
        if w["workoutTypeValueId"] == 3 and w.get("tssSource") == 1 and ngp and threshold and w.get("totalTime"):
            return w["totalTime"] * (ngp / threshold) ** 2 * 100
        return w.get("tssActual") or 0

    def pmc(value):
        tss = collections.defaultdict(float)
        for w in workouts:
            day = date.fromisoformat(w["workoutDay"][:10])
            if day <= today:
                tss[day] += value(w)
        ctl, atl, day = 0.0, 0.0, min(tss)
        while day <= today:
            tsb, t = ctl - atl, tss.get(day, 0)
            ctl += (t - ctl) / 42
            atl += (t - atl) / 7
            yield [day, round(t, 1), round(ctl, 1), round(atl, 1), round(tsb, 1)]
            day += timedelta(days=1)

    table(
        "pmc.csv",
        [
            "fecha",
            "tss",
            "ctl_forma",
            "atl_fatiga",
            "tsb_frescura",
            "tss_ajustado",
            "ctl_ajustado",
            "atl_ajustado",
            "tsb_ajustado",
        ],
        (x + y[1:] for x, y in zip(pmc(lambda w: w.get("tssActual") or 0), pmc(adjusted))),
    )

    year = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for w in workouts:
        if w.get("totalTime"):
            y = year[(w["workoutDay"][:4], info[w["workoutId"]][1])]
            y[0] += 1
            y[1] += w["totalTime"]
            y[2] += (w.get("distance") or 0) / 1000
            y[3] += w.get("tssActual") or 0
    table(
        "resumen_anual.csv",
        ["año", "deporte", "sesiones", "horas", "km", "tss"],
        ([*k, v[0], round(v[1], 1), round(v[2], 1), round(v[3])] for k, v in sorted(year.items())),
    )

    zones, curves = collections.defaultdict(float), {}
    kinds = {"timeInHeartRateZones": "pulso", "timeInPowerZones": "potencia", "timeInSpeedZones": "ritmo"}
    series = {
        "meanMaxPowers": "potencia_w",
        "meanMaxHeartRates": "pulso_ppm",
        "meanMaxSpeeds": "velocidad_ms",
        "meanMaxCadences": "cadencia",
        "meanMaxSpeedsByDistance": "velocidad_por_distancia_ms",
    }
    recent = (today - timedelta(days=90)).isoformat()
    for p in glob.glob(str(D / "workouts/*/details.json")):
        d = load(p)
        day, sport = info[d["workoutId"]]
        for key, kind in kinds.items():
            for z in (d.get(key) or {}).get("timeInZones") or []:
                zones[(day[:7], sport, kind, z["label"])] += z["seconds"] or 0
        for key, kind in series.items():
            for m in (d.get(key) or {}).get("meanMaxes") or []:
                if m.get("value") is None:
                    continue
                for period in ["historico"] + (["90_dias"] if day >= recent else []):
                    k = (sport, kind, m["label"], period)
                    if k not in curves or m["value"] > curves[k][0]:
                        curves[k] = (m["value"], day, d["workoutId"])
    table(
        "zonas_por_mes.csv",
        ["mes", "deporte", "tipo", "zona", "minutos"],
        ([*k, round(v / 60, 1)] for k, v in sorted(zones.items())),
    )
    table(
        "curvas_maximas.csv",
        ["deporte", "metrica", "intervalo", "periodo", "valor", "fecha", "workoutId"],
        ([*k, *v] for k, v in sorted(curves.items())),
    )

    prs = []
    for p in glob.glob(str(D / "workouts/*/records.json")):
        for r in load(p).get("personalRecords") or []:
            prs.append(
                [
                    info.get(r["workoutId"], ("", "?"))[1],
                    r["class"],
                    r["type"],
                    (r.get("timeFrame") or {}).get("name"),
                    r["rank"],
                    r["value"],
                    r["workoutDate"][:10],
                    r["workoutId"],
                ]
            )
    table("records.csv", ["deporte", "clase", "tipo", "periodo", "puesto", "valor", "fecha", "workoutId"], sorted(prs, key=str))

    daily = collections.defaultdict(dict)
    for m in load(D / "metrics.json"):
        for x in m["details"]:
            v = x.get("value")
            daily[m["timeStamp"][:10]][x["label"]] = json.dumps(v) if isinstance(v, (list, dict)) else v
    labels = sorted({k for v in daily.values() for k in v})
    table("metricas_diarias.csv", ["fecha", *labels], ([d, *[v.get(k) for k in labels]] for d, v in sorted(daily.items())))
