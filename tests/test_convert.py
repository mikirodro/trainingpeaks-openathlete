from zoneinfo import ZoneInfo

from tp2oa import convert

TZ = ZoneInfo("Europe/Madrid")


def step(cls="active", seconds=60, low=90, high=100):
    return {
        "intensityClass": cls,
        "length": {"value": seconds, "unit": "second"},
        "targets": [{"minValue": low, "maxValue": high}],
    }


def block(kind, times, *children):
    return {"type": kind, "length": {"value": times, "unit": "repetition"}, "steps": list(children)}


def test_repeat_block_and_percent_of_threshold_pace():
    structure = {
        "primaryIntensityMetric": "percentOfThresholdPace",
        "structure": [block("step", 1, step("warmUp", 900, 60, 70)), block("repetition", 4, step(), step("rest"))],
    }
    warmup, repeat = convert.steps(structure, "RUNNING")
    assert warmup["stepType"] == "WARMUP" and warmup["durationValue"] == 900
    assert repeat["repeatBlock"]["repetitions"] == 4
    assert repeat["repeatBlock"]["childSteps"][0]["targets"] == [
        {"targetType": "PACE", "metricType": "PACE_THRESHOLD", "targetMin": 0.9, "targetMax": 1.0}
    ]


def test_power_reference_depends_on_sport():
    structure = {"primaryIntensityMetric": "percentOfFtp", "structure": [block("step", 1, step())]}
    assert convert.steps(structure, "CYCLING")[0]["targets"][0]["metricType"] == "FTP_CYCLING"
    assert convert.steps(structure, "RUNNING")[0]["targets"][0]["metricType"] == "FTP_RUNNING"


def test_training_event_keeps_marker_and_local_offset():
    event = convert.training_event(
        {
            "workoutId": 7,
            "workoutDay": "2027-01-02T00:00:00",
            "workoutTypeValueId": 9,
            "title": "Circuito",
            "totalTimePlanned": 1,
            "description": "x",
        },
        TZ,
    )
    assert event["startDate"] == "2027-01-02T00:00:00+01:00" and event["goalDuration"] == 3600
    assert event["description"].splitlines()[-1] == "Ref TrainingPeaks: sesion-7"


def test_metrics_ignore_zero_and_split_stress():
    rows = [
        {
            "timeStamp": "2026-01-01T07:00:00",
            "details": [
                {"label": "Weight", "value": 74},
                {"label": "Pulse", "value": 0},
                {"label": "Stress Level", "value": [None, 90, 30]},
                {"label": "Body Battery", "value": [1, 2, 3]},
            ],
        }
    ]
    assert {(m["type"], m["value"]) for m in convert.metrics(rows)} == {
        ("WEIGHT", 74),
        ("STRESS_MAX", 90),
        ("STRESS_AVERAGE", 30),
    }


def test_thresholds_convert_speed_to_kmh():
    out = convert.thresholds({"speedZones": [{"workoutTypeId": 3, "threshold": 4.0}]}, "2026-01-01")
    assert out == [{"type": "PACE_THRESHOLD", "date": "2026-01-01", "value": 14.4, "notes": "TrainingPeaks"}]
