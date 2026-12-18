#!/usr/bin/env python3
import json
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / ".env.example"
OUTPUT = ROOT / ".env"
PLACEHOLDER = "FROM_INFISICAL"


def export_secrets():
    try:
        result = subprocess.run(
            ["infisical", "export", "--format=json"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise SystemExit("infisical CLI is not installed")
    except subprocess.CalledProcessError as error:
        raise SystemExit(
            f"infisical export failed with exit code {error.returncode}"
        )

    secrets = json.loads(result.stdout)
    if not isinstance(secrets, dict):
        raise SystemExit("infisical export did not return a JSON object")
    return secrets


def generate():
    secrets = export_secrets()
    rendered = []
    missing = []

    for line_number, line in enumerate(
        TEMPLATE.read_text(encoding="utf-8").splitlines(), start=1
    ):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            rendered.append(line)
            continue

        match = re.fullmatch(r"([A-Z_][A-Z0-9_]*)=(.*)", line)
        if not match:
            raise SystemExit(f"invalid .env.example entry at line {line_number}")

        key, raw_value = match.groups()
        try:
            parsed_values = shlex.split(raw_value, comments=False, posix=True)
        except ValueError:
            raise SystemExit(f"invalid value for {key} in .env.example")
        if len(parsed_values) != 1:
            raise SystemExit(f"invalid value for {key} in .env.example")

        value = parsed_values[0]
        if value == PLACEHOLDER:
            value = secrets.get(key)
            if not isinstance(value, str) or not value or value == "CHANGE_ME":
                missing.append(key)
                continue
        rendered.append(f"{key}={shlex.quote(value)}")

    if missing:
        raise SystemExit(
            "missing or unfilled Infisical secrets: " + ", ".join(missing)
        )

    descriptor, temporary_path = tempfile.mkstemp(prefix=".env.", dir=ROOT, text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write("\n".join(rendered) + "\n")
        os.replace(temporary_path, OUTPUT)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


if __name__ == "__main__":
    try:
        generate()
    except json.JSONDecodeError:
        raise SystemExit("infisical export returned invalid JSON")
    print("Generated deploy/.env from .env.example and Infisical")
