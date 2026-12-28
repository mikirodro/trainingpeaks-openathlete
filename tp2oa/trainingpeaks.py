"""Cliente de solo lectura de la API interna (no documentada) de TrainingPeaks."""
import json
import os
import re
import time

import requests

HOME = "https://home.trainingpeaks.com"
API = "https://tpapi.trainingpeaks.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36"


class LoginError(RuntimeError):
    pass


class TrainingPeaksClient:
    def __init__(self, user, password, session_file, *, pause=0.25):
        self.user, self.password, self.session_file, self.pause = user, password, session_file, pause
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Origin": "https://app.trainingpeaks.com"})
        self.errors = []

    def login(self):
        if self.session_file.exists():
            self.s.cookies.update(json.loads(self.session_file.read_text()))
            if self._token():
                return
        self.s.cookies.clear()
        self._form_login()
        if not self._token():
            raise LoginError("Login correcto pero sin token de API")
        self.session_file.touch(mode=0o600)
        os.chmod(self.session_file, 0o600)
        self.session_file.write_text(json.dumps(requests.utils.dict_from_cookiejar(self.s.cookies)))

    def _form_login(self):
        page = self.s.get(f"{HOME}/login", timeout=30).text
        csrf = re.search(r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"', page)
        if not csrf:
            raise LoginError("El formulario de login ha cambiado")
        self.s.post(f"{HOME}/login", timeout=30, data={
            "__RequestVerificationToken": csrf[1], "Username": self.user, "Password": self.password,
            "CaptchaHidden": "true", "CaptchaToken": "", "Attempts": "", "SelectedMfaMethod": ""})
        if "Production_tpAuth" not in self.s.cookies:
            # No se reintenta: varios fallos pueden activar el captcha o bloquear la cuenta.
            raise LoginError("Login rechazado: revisa las credenciales o entra por el navegador (captcha/MFA)")

    def _token(self):
        self.s.headers.pop("Authorization", None)
        r = self.s.get(f"{API}/users/v3/token", timeout=30)
        if not (r.ok and r.headers.get("content-type", "").startswith("application/json")):
            return False
        token = (r.json().get("token") or {}).get("access_token")
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"
        return bool(token)

    def get(self, path, *, binary=False):
        """GET con renovación de token y reintentos. Devuelve None si falla y lo anota."""
        for attempt in range(4):
            r = self.s.get(f"{API}/{path}", timeout=120)
            time.sleep(self.pause)
            if r.status_code == 401:
                self.login()
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(min(60, int(r.headers.get("Retry-After") or 5 * (attempt + 1))))
                continue
            break
        if not r.ok:
            self.errors.append({"status": r.status_code, "path": path})
            return None
        return r.content if binary else (r.json() if r.content else None)
