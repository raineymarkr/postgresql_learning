from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db import get_connection
from production import configure, waitress_settings
from web import create_app


class ProductionConfigTests(TestCase):
    def test_config_ignores_inherited_development_and_libpq_settings(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {
            "DB_NAME": "seedbank_dev", "SEEDBANK_LOCAL_HTTP": "1",
            "PGHOSTADDR": "192.0.2.10", "PGOPTIONS": "-c search_path=public",
            "SEEDBANK_ACCOUNTS_FILE": "users.json",
        }):
            config = Path(directory) / "production.env"
            config.write_text(
                "DB_HOST=localhost\nDB_PORT=5432\nDB_NAME=seedbank_prod\nDB_USER=seedbank_prod_app\n"
                "DB_PASSWORD='test${UNCHANGED}'\nSEEDBANK_SESSION_KEY=12345678901234567890123456789012\n"
                "DEOWNING_PUBLIC_HOST=www.example.org\nDEOWNING_URL_PREFIX=/community\n",
                encoding="utf-8",
            )
            host, mount = configure(config)
            self.assertEqual((host, mount), ("www.example.org", "/community"))
            self.assertEqual(os.environ["DB_PASSWORD"], "test${UNCHANGED}")
            for name in ("PGHOSTADDR", "PGOPTIONS", "SEEDBANK_LOCAL_HTTP", "SEEDBANK_ACCOUNTS_FILE"):
                self.assertNotIn(name, os.environ)
            with patch("db.load_dotenv") as dotenv, patch("db.psycopg.connect") as connect:
                get_connection()
                dotenv.assert_not_called()
                self.assertEqual(connect.call_args.kwargs["dbname"], "seedbank_prod")
            self.assertNotIn("trusted_proxy", waitress_settings(host, mount, 5090))
            self.assertEqual(waitress_settings(host, mount, 5090)["url_prefix"], "/community")
            config.write_text("DB_NAME=seedbank_dev\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Missing production settings"):
                configure(config)

    def test_production_prefix_requires_an_explicit_assignment(self):
        settings = (
            "DB_HOST=127.0.0.1\nDB_PORT=5432\nDB_NAME=seedbank_prod\nDB_USER=seedbank_prod_app\n"
            "DB_PASSWORD=test-only\nSEEDBANK_SESSION_KEY=12345678901234567890123456789012\n"
            "DEOWNING_PUBLIC_HOST=deowning.org\n"
        )
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"DEOWNING_URL_PREFIX": "/inherited"}):
            config = Path(directory) / "production.env"
            for setting in ("", "DEOWNING_URL_PREFIX\n"):
                with self.subTest(setting=setting):
                    config.write_text(settings + setting, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Missing production settings: DEOWNING_URL_PREFIX"):
                        configure(config)
            for setting in ("/", "/deowning/", "deowning", "' '"):
                with self.subTest(setting=setting):
                    config.write_text(settings + f"DEOWNING_URL_PREFIX={setting}\n", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "DEOWNING_URL_PREFIX must be empty or"):
                        configure(config)
            config.write_text(settings + "DEOWNING_URL_PREFIX=\n", encoding="utf-8")
            host, mount = configure(config)
            self.assertEqual((host, mount), ("deowning.org", ""))
            self.assertEqual(waitress_settings(host, mount, 5090)["url_prefix"], "")

    def test_development_keeps_root_cookie_and_ignores_forwarded_prefix(self):
        with patch.dict(os.environ, {"SEEDBANK_SESSION_KEY": "local-test-secret-12345678901234567890",
                                     "SEEDBANK_LOCAL_HTTP": "1"}), patch("web.bootstrap_accounts"):
            client = create_app().test_client()
            result = client.get("/login", headers={"X-Forwarded-Prefix": "/deowning"})
            self.assertEqual(result.status_code, 200)
            self.assertIn(b'action="/login"', result.data)
            self.assertIn(b'/static/intake.js', result.data)
            self.assertNotIn(b'/deowning/', result.data)
            self.assertIn("session=", result.headers["Set-Cookie"])
            self.assertIn("Path=/", result.headers["Set-Cookie"])
