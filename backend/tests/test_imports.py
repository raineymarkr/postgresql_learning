import os
from pathlib import Path
import subprocess
import sys
import unittest


class BackendImportTest(unittest.TestCase):
    def test_import_does_not_load_configuration_or_connect(self):
        backend = Path(__file__).resolve().parents[1]
        env = {key: value for key, value in os.environ.items() if not key.startswith("DB_")}
        subprocess.run(
            [
                sys.executable, "-c",
                "from unittest.mock import patch\n"
                "with patch('psycopg.connect') as connect, patch('dotenv.load_dotenv') as load:\n"
                "    import main\n"
                "    connect.assert_not_called()\n"
                "    load.assert_not_called()\n",
            ],
            cwd=backend,
            env=env,
            check=True,
        )
