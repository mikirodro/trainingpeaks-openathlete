import argparse
import logging
import os
import sys

from . import __version__
from .config import Config, load_env_file
from .export import export
from .openathlete import ApiError, OpenAthleteClient
from .report import report
from .state import State
from .trainingpeaks import LoginError, TrainingPeaksClient
from .upload import SECTIONS, Uploader


def parser():
    p = argparse.ArgumentParser(prog="tp2oa", description="TrainingPeaks → OpenAthlete")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--env-file", action="append", default=[], help="archivo de variables (repetible)")
    sub = p.add_subparsers(dest="command", required=True)
    e = sub.add_parser("export", help="descarga TrainingPeaks a DATA_DIR")
    u = sub.add_parser("upload", help="sube a OpenAthlete (simulación salvo --apply)")
    s = sub.add_parser("sync", help="export + upload")
    sub.add_parser("report", help="genera CSV en DATA_DIR/derived")
    for q in (e, s):
        q.add_argument("--since-year", type=int, default=2005)
    for q in (u, s):
        q.add_argument("--apply", action="store_true", help="escribe en OpenAthlete")
        q.add_argument("--only", default=",".join(SECTIONS), help="secciones separadas por comas")
        q.add_argument("--since", help="solo desde esta fecha (AAAA-MM-DD)")
        q.add_argument("--limit", type=int, help="máximo de elementos nuevos por sección")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.umask(0o077)
    try:
        for path in args.env_file or ([".env"] if os.path.exists(".env") else []):
            load_env_file(path)
        config = Config.from_env()
        only = ()
        if args.command in ("upload", "sync"):
            only = tuple(x.strip() for x in args.only.split(",") if x.strip())
            if set(only) - set(SECTIONS):
                raise ValueError("--only admite: " + ", ".join(SECTIONS))
            config.require("oa")
        status = 0
        if args.command in ("export", "sync"):
            config.require("tp")
            tp = TrainingPeaksClient(config.tp_user, config.tp_password, config.data_dir / ".session.json")
            errors = export(tp, config.data_dir, args.since_year)
            logging.info("exportación terminada; errores: %d", errors)
            status = 1 if errors else 0
        if args.command in ("upload", "sync"):
            if not (config.data_dir / "workouts.json").exists():
                raise ValueError("No hay exportación en DATA_DIR: ejecuta primero `tp2oa export`")
            oa = OpenAthleteClient(config.oa_url, config.oa_email, config.oa_password,
                                   allow_insecure_http=config.allow_insecure_http)
            uploader = Uploader(oa, State(config.data_dir / "upload.sqlite3"), config.data_dir, config.tz,
                                apply=args.apply, since=args.since, limit=args.limit)
            stats = uploader.run(only)
            print("RESULTADO" if args.apply else "SIMULACIÓN (nada escrito; usa --apply)")
            for key, value in stats.items():
                print(f"  {key}: {value}")
            status = status or (1 if any(k.endswith(":error") for k in stats) else 0)
        if args.command == "report":
            report(config.data_dir)
        return status
    except (ValueError, LoginError, ApiError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
