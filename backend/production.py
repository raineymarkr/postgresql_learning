"""Production entry point: Waitress owns the WSGI mount and scheme."""

import argparse
import os
from pathlib import Path
import re

from dotenv import dotenv_values
from psycopg import Error
from waitress import serve

def configure(config: Path):
    config = config.resolve(strict=True)
    release = Path(__file__).resolve().parents[1]
    if config.is_relative_to(release):
        raise ValueError("The production config must be outside the release directory.")
    settings = dotenv_values(config, encoding="utf-8-sig", interpolate=False)
    required = {"DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD",
                "SEEDBANK_SESSION_KEY", "DEOWNING_PUBLIC_HOST", "DEOWNING_URL_PREFIX"}
    optional = {"SEEDBANK_ACCOUNTS_FILE"}
    missing = sorted(
        name for name in required
        if settings.get(name) is None
        or (name != "DEOWNING_URL_PREFIX" and not settings[name].strip())
    )
    if missing:
        raise ValueError("Missing production settings: " + ", ".join(missing))
    if settings.keys() - required - optional:
        raise ValueError("Production config contains unsupported settings.")
    if (settings["DB_HOST"] not in {"localhost", "127.0.0.1", "::1"}
            or settings["DB_PORT"] != "5432" or settings["DB_NAME"] != "seedbank_prod"
            or settings["DB_USER"] != "seedbank_prod_app"):
        raise ValueError("Use the dedicated seedbank_prod database and seedbank_prod_app on loopback port 5432.")
    if len(settings["SEEDBANK_SESSION_KEY"]) < 32:
        raise ValueError("Set a private random signing key of at least 32 characters.")
    host = settings["DEOWNING_PUBLIC_HOST"]
    mount = settings["DEOWNING_URL_PREFIX"]
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
        raise ValueError("DEOWNING_PUBLIC_HOST must be a lowercase DNS hostname without a scheme or port.")
    if mount != "" and not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)+", mount):
        raise ValueError("DEOWNING_URL_PREFIX must be empty or start with / and have no trailing slash.")
    if settings.get("SEEDBANK_ACCOUNTS_FILE"):
        bootstrap = Path(settings["SEEDBANK_ACCOUNTS_FILE"])
        if not bootstrap.is_absolute():
            bootstrap = config.parent / bootstrap
        bootstrap = bootstrap.resolve(strict=True)
        if (not bootstrap.is_relative_to(config.parent) or bootstrap.is_relative_to(release)
                or bootstrap.name.lower() == "users.json"):
            raise ValueError("Use a private steward bootstrap file alongside the production config, not users.json.")
        settings["SEEDBANK_ACCOUNTS_FILE"] = str(bootstrap)
    else:
        os.environ.pop("SEEDBANK_ACCOUNTS_FILE", None)
        settings.pop("SEEDBANK_ACCOUNTS_FILE", None)
    for name in list(os.environ):
        if name.upper().startswith("PG") or name.upper() == "SEEDBANK_LOCAL_HTTP":
            del os.environ[name]
    os.environ.update(settings)
    os.environ.update(SEEDBANK_PRODUCTION="1", DB_SSLMODE="prefer")
    return host, mount


def waitress_settings(host, mount, port):
    return dict(host="127.0.0.1", port=port, server_name=host,
                url_prefix=mount, url_scheme="https", clear_untrusted_proxy_headers=True,
                max_request_body_size=3 * 1024 * 1024)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--port", type=int, default=5090)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        host, mount = configure(args.config)
        from web import create_app

        app = create_app(production_host=host, mount=mount)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Deowning startup: {exc}\n")
    except Error:
        parser.exit(1, "Deowning startup: PostgreSQL initialization failed. Check the production connection, schema, grants and bootstrap file.\n")
    serve(app, **waitress_settings(host, mount, args.port))


if __name__ == "__main__":
    main()
