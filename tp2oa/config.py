import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


def load_env_file(path):
    """Carga NOMBRE=valor sin pisar lo que ya esté en el entorno."""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def secret(name):
    path = os.getenv(name + "_FILE")
    return Path(path).read_text(encoding="utf-8").strip() if path else os.getenv(name, "")


def validate_base_url(value, allow_insecure_http=False):
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("OPENATHLETE_BASE_URL debe ser una URL HTTP(S) sin credenciales")
    if url.scheme == "http" and not allow_insecure_http:
        raise ValueError("Se exige HTTPS; ALLOW_INSECURE_HTTP=true solo en redes locales de confianza")


@dataclass(frozen=True)
class Config:
    data_dir: Path
    tz: ZoneInfo
    tp_user: str = ""
    tp_password: str = field(default="", repr=False)
    oa_url: str = ""
    oa_email: str = ""
    oa_password: str = field(default="", repr=False)
    allow_insecure_http: bool = False

    @classmethod
    def from_env(cls):
        data = Path(os.getenv("DATA_DIR", "./data"))
        data.mkdir(mode=0o700, parents=True, exist_ok=True)
        return cls(
            data_dir=data, tz=ZoneInfo(os.getenv("TZ") or "Europe/Madrid"),
            tp_user=os.getenv("TP_USER", ""), tp_password=secret("TP_PASSWORD"),
            oa_url=os.getenv("OPENATHLETE_BASE_URL", "").rstrip("/"),
            oa_email=os.getenv("OPENATHLETE_EMAIL", ""), oa_password=secret("OPENATHLETE_PASSWORD"),
            allow_insecure_http=os.getenv("ALLOW_INSECURE_HTTP", "false").lower() == "true")

    def require(self, target):
        names = {"tp": {"TP_USER": self.tp_user, "TP_PASSWORD": self.tp_password},
                 "oa": {"OPENATHLETE_BASE_URL": self.oa_url, "OPENATHLETE_EMAIL": self.oa_email,
                        "OPENATHLETE_PASSWORD": self.oa_password}}[target]
        missing = [k for k, v in names.items() if not v]
        if missing:
            raise ValueError("Falta configuración: " + ", ".join(missing))
        if target == "oa":
            validate_base_url(self.oa_url, self.allow_insecure_http)
