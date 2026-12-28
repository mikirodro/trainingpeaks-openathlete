# Contribuir

1. Abre un issue antes de cambios grandes.
2. Crea una rama desde `main` y añade una prueba para cada cambio de comportamiento.
3. `ruff check .` y `python -m pytest` deben pasar.
4. Usa siempre datos inventados: nunca subas exportaciones, capturas ni tokens.

Las dependencias se fijan con hashes:
`uv pip compile --generate-hashes --universal --python-version 3.12 requirements.in -o requirements.lock`
