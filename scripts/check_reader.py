"""Run the same offline reader checks from CI or any local working directory."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    env = dict(os.environ)
    env.update(
        DJANGO_SECRET_KEY=secrets.token_urlsafe(50),
        DB_PASSWORD=secrets.token_hex(16),
        DB_NAME="reader_offline",
        TEST_DB_NAME="reader_offline_test",
        AI_ENABLED="false",
        SCHEDULER_ENABLED="false",
        DEBUG="true",
    )
    sys.exit(
        subprocess.call(
            [
                sys.executable,
                "-m",
                "pytest",
                "--tb=short",
                "backend/tests/test_copy_contract.py",
                "backend/tests/test_plain.py",
                "backend/tests/test_reader_regression.py",
            ],
            env=env,
            cwd=Path(__file__).resolve().parents[1],
        )
    )
