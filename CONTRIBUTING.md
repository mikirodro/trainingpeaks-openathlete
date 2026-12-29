# Contribuir

1. Abre un issue antes de cambios grandes.
2. Crea una rama desde `main` y añade una prueba para cada cambio de comportamiento.
3. `ruff check .` y `python -m pytest` deben pasar.
4. Usa siempre datos inventados: nunca subas exportaciones, capturas ni tokens.

Las dependencias se fijan con hashes:
`uv pip compile --generate-hashes --universal --python-version 3.12 requirements.in -o requirements.lock`

## Versiones

[Versionado Semántico](https://semver.org/lang/es/): MAYOR si cambia de forma incompatible la CLI, la configuración o el
estado local; MENOR si se añaden funciones; PARCHE para correcciones. Mientras sea 0.x, una MENOR puede romper compatibilidad.

Anota cada cambio visible en `CHANGELOG.md`, bajo `[Sin publicar]`. Para publicar `X.Y.Z`:

1. Cambia `__version__` en `tp2oa/__init__.py` (es la única fuente de la versión).
2. En `CHANGELOG.md`, mueve las notas a `## [X.Y.Z] - AAAA-MM-DD` y actualiza los enlaces del final.
3. Haz commit, intégralo en `main` y comprueba que la CI pasa.
4. `git tag -a vX.Y.Z -m "vX.Y.Z" && git push origin vX.Y.Z`

La etiqueta lanza `release.yml`, que repite la CI, comprueba la versión y publica la release con sus notas y el paquete.
No muevas ni reutilices una etiqueta publicada: si algo sale mal, publica un PARCHE.
