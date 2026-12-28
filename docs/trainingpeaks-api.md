# API interna de TrainingPeaks

No documentada; observada en diciembre de 2026. Solo se usan lecturas.

## Autenticación

1. `GET https://home.trainingpeaks.com/login` → campo `__RequestVerificationToken`
2. `POST` al mismo URL → cookie `Production_tpAuth`
3. `GET https://tpapi.trainingpeaks.com/users/v3/token` → `Authorization: Bearer …`

## Endpoints usados (base `https://tpapi.trainingpeaks.com`, `{a}` = athleteId)

| Datos | Ruta |
|---|---|
| Perfil | `users/v3/user` |
| Zonas, material, notas, piscinas, entrenadores, objetivos | `fitness/v1/athletes/{a}/{settings,equipment,notes,poollengthsettings,coaches/primary,coaches/shared,goallists}` |
| Entrenamientos | `fitness/v6/athletes/{a}/workouts/{desde}/{hasta}` |
| Detalle, zonas y curvas | `fitness/v6/athletes/{a}/workouts/{w}/details` |
| Archivos originales | `…/workouts/{w}/rawfiledata/{id}`, `…/attachments/{id}/raw` |
| Récords por sesión | `personalrecord/v2/athletes/{a}/workouts/{w}` |
| Salud diaria | `metrics/v3/athletes/{a}/consolidatedtimedmetrics/{desde}/{hasta}` |
| Nutrición, notas, disponibilidad | `fitness/v1/athletes/{a}/{nutrition,calendarNote,availability}/{desde}/{hasta}` |
| Adjuntos de notas | `fitness/v1/athletes/{a}/calendarNote/{n}/attachments/{id}/raw` |
| Eventos | `fitness/v6/athletes/{a}/events/{desde}/{hasta}` |
| Bibliotecas y planes | `exerciselibrary/v2/libraries`, `plans/v1/plans` |

Con cuenta sin Premium devuelven `402`: `atp` y los informes `performancedata`, `timeinzones`, `meanmaxbests`,
`powerprofile`. `analyze.py` calcula equivalentes aproximados (CTL 42 días, ATL 7 días, partiendo de cero).

