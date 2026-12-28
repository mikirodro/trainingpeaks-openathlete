# TrainingPeaks → OpenAthlete

Descarga tu cuenta de [TrainingPeaks](https://www.trainingpeaks.com) y súbela a
[OpenAthlete](https://github.com/openathleteorg/openathlete): historial, sesiones planificadas con sus bloques,
competiciones, notas, métricas de salud, material y **adjuntos**.

> [!WARNING]
> **Proyecto no oficial**, sin relación con TrainingPeaks ni OpenAthlete. Usa la API **no documentada** de
> TrainingPeaks: sus términos de servicio pueden no permitirlo, puede dejar de funcionar sin aviso y podrían
> limitar tu cuenta. Úsalo solo con **tu propia cuenta** y bajo tu responsabilidad. Maneja datos de salud y
> ubicación: ejecútalo en equipos que controles.

## Inicio rápido

Requiere Python 3.12 o posterior.

```sh
python -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements.lock && pip install --no-deps -e .
cp .env.example .env        # y complétalo
chmod 600 .env

tp2oa export                # descarga todo a ./data (reanudable)
tp2oa upload                # SIMULACIÓN: dice qué se subiría
tp2oa upload --apply --since 2026-12-01 --limit 3    # prueba pequeña; revísala en OpenAthlete
tp2oa upload --apply        # todo
```

Con Docker: `docker compose run --rm tp2oa export` y `docker compose run --rm tp2oa upload`.
En Linux crea antes la carpeta: `mkdir -p data && sudo chown 10001:10001 data`.

`tp2oa sync` encadena descarga y subida; `tp2oa report` genera tablas CSV (incluido un PMC propio) en
`data/derived/`. `--env-file` (repetible, antes del comando) lee variables de otros archivos; no pisa las ya
definidas: `tp2oa --env-file .env --env-file ../otro/.env upload`.

## Qué se sube y cómo

| TrainingPeaks | OpenAthlete |
|---|---|
| Actividad con archivo FIT, GPX o TCX | Actividad importada del archivo |
| Actividad sin archivo importable (p. ej. PWX) | Actividad manual: duración, distancia y desnivel |
| Sesión planificada | Entrenamiento con bloques y objetivos en % de umbral, enlazado con su actividad |
| Umbrales actuales | Métricas de umbral, solo si no existe ninguna de ese tipo |
| Competición | Competición con prioridad, distancia y tiempo objetivo |
| Nota, disponibilidad, día de descanso | Nota |
| Peso, composición, pulso en reposo, HRV, sueño, estrés | Métricas diarias |
| Bicicletas y zapatillas | Material (sin asignar actividades) |
| Adjunto de entrenamiento | Imágenes en un comentario de la sesión; texto del PDF en la descripción |
| Adjunto de nota de calendario | Imágenes en una nota privada |

**No se sube:** nutrición, récords, curvas y PMC (OpenAthlete los calcula o no tiene equivalente), Body Battery,
bibliotecas de ejercicios ni planes. Todo ello sí queda descargado en `data/`.

### Sin duplicados y sin tocar lo existente

La herramienta solo crea; no edita ni borra lo que ya había (salvo enlazar una sesión con su actividad y añadir
comentarios con adjuntos).

- Actividades: si hay una que empieza a ±3 minutos, se da por existente.
- Sesiones y competiciones: si ese día hay una con el mismo nombre o deporte (por ejemplo creada desde Garmin),
  se respeta y solo se le añaden los adjuntos.
- Métricas: no se sobrescribe ningún tipo y fecha ya presentes.
- Lo subido se anota en `data/upload.sqlite3`; además cada evento lleva una línea `Ref TrainingPeaks: …`.

La otra cara: los cambios posteriores en TrainingPeaks de una sesión **ya subida no se propagan**. Los duplicados
que no coincidan en hora o deporte pueden colarse: revisa la simulación y la prueba pequeña.

### Adjuntos

OpenAthlete no admite adjuntar archivos, así que cada página de PDF se convierte en imagen (máximo 20). Las
imágenes necesitan almacenamiento S3 en tu instancia (variables `S3_*`); en la nube oficial son una ventaja de
pago. Los comentarios notifican a los entrenadores vinculados.

## Limitaciones conocidas

- Si TrainingPeaks pide captcha o MFA, el login falla y no se reintenta.
- Las horas se interpretan en `TZ`; si entrenaste en otra zona, las de actividades manuales pueden desviarse.
- ATP, PMC, zonas agregadas y curvas de TrainingPeaks requieren Premium y no se descargan.
- En carreras con potencia, el TSS de TrainingPeaks usa el umbral de potencia general; `report` añade columnas
  ajustadas por ritmo.
- La exportación vuelve a pedir lo planificado y los últimos 30 días; para refrescar algo anterior borra
  `data/workouts/<id>/`.

## Desarrollo

```sh
pip install --require-hashes -r requirements.lock && pip install -r requirements-dev.txt
ruff check . && python -m pytest
```

Las pruebas usan datos inventados y no contactan con ningún servicio. Ver [CONTRIBUTING.md](CONTRIBUTING.md),
[SECURITY.md](SECURITY.md) y [docs/trainingpeaks-api.md](docs/trainingpeaks-api.md). El método de investigación es
el de [reverse-api-engineer](https://github.com/kalil0321/reverse-api-engineer): peticiones simples y lectura del
JavaScript de la web.

## Licencia

MIT.
