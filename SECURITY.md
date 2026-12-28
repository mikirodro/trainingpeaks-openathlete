# Seguridad

Solo tiene soporte la última release.

No publiques vulnerabilidades, credenciales ni datos de salud en Issues o PR. Informa en privado desde
**Security → Report a vulnerability** con impacto y reproducción mínima con datos inventados. No pruebes contra
cuentas o infraestructura de terceros.

- `.env`, `data/` y `data/.session.json` contienen credenciales, sesión activa, salud y ubicación. No los
  compartas; la herramienta crea sus archivos con permisos 0600/0700.
- HTTPS es obligatorio con OpenAthlete salvo `ALLOW_INSECURE_HTTP=true`; no se siguen redirecciones.
- Usa `TP_PASSWORD_FILE` y `OPENATHLETE_PASSWORD_FILE` cuando puedas.
