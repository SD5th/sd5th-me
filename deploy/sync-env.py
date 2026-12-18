#!/usr/bin/env python3
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / ".env.example"
OUTPUT = ROOT / ".env"
PLACEHOLDER = "FROM_INFISICAL"
INFISICAL_TIMEOUT = 60
INFISICAL_LOGIN_TIMEOUT = 300


def write_env(content):
    descriptor, temporary_path = tempfile.mkstemp(prefix=".env.", dir=ROOT, text=True)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(content)
        os.replace(temporary_path, OUTPUT)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def run_infisical(args, *, input_text=None, operation, check=True):
    command = ["infisical", *args]
    options = {
        "cwd": ROOT,
        "check": check,
        "capture_output": True,
        "text": True,
        "timeout": INFISICAL_TIMEOUT,
    }
    if input_text is None:
        options["stdin"] = subprocess.DEVNULL
    else:
        options["input"] = input_text

    try:
        return subprocess.run(command, **options)
    except FileNotFoundError:
        raise SystemExit("infisical CLI is not installed")
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"{operation} timed out after {INFISICAL_TIMEOUT} seconds"
        )
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"{operation} failed with exit code {error.returncode}")


def ensure_infisical_login():
    print("Checking Infisical login...", file=sys.stderr, flush=True)
    result = run_infisical(
        ["login", "status"],
        operation="checking Infisical login",
        check=False,
    )
    if not result.returncode:
        return

    print(
        "No active Infisical session; starting browser login. Complete it to continue.",
        file=sys.stderr,
        flush=True,
    )
    try:
        subprocess.run(
            ["infisical", "login"],
            cwd=ROOT,
            check=True,
            timeout=INFISICAL_LOGIN_TIMEOUT,
        )
    except FileNotFoundError:
        raise SystemExit("infisical CLI is not installed")
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"Infisical login timed out after {INFISICAL_LOGIN_TIMEOUT} seconds"
        )
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"Infisical login failed with exit code {error.returncode}")

    result = run_infisical(
        ["login", "status"],
        operation="checking Infisical login",
        check=False,
    )
    if result.returncode:
        raise SystemExit("Infisical login completed without creating a valid session")


def parse_template(template):
    secret_keys = []
    seen_keys = set()

    for line_number, line in enumerate(template.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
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

        if key in seen_keys:
            raise SystemExit(f"duplicate key {key} in .env.example")
        seen_keys.add(key)

        if parsed_values[0] == PLACEHOLDER:
            secret_keys.append(key)

    return secret_keys


def export_secrets():
    print("Exporting secrets from Infisical...", file=sys.stderr, flush=True)
    result = run_infisical(
        ["export", "--format=json"],
        operation="infisical export",
    )
    secrets = json.loads(result.stdout)
    if isinstance(secrets, list):
        parsed_secrets = {}
        for secret in secrets:
            if not isinstance(secret, dict) or not isinstance(
                secret.get("key"), str
            ):
                raise SystemExit("infisical export returned an invalid secret entry")
            key = secret["key"]
            if key in parsed_secrets:
                raise SystemExit("infisical export returned duplicate secret keys")
            parsed_secrets[key] = secret.get("value")
        return parsed_secrets
    if not isinstance(secrets, dict):
        raise SystemExit("infisical export did not return a JSON object or array")
    return secrets


def create_missing_secrets(keys):
    payload = "".join(f'{key}="CHANGE_ME"\n' for key in keys)
    print("Creating missing keys in Infisical...", file=sys.stderr, flush=True)
    run_infisical(
        ["secrets", "set", "--file", "/dev/stdin"],
        input_text=payload,
        operation="creating missing Infisical keys",
    )


def render_env(template, secrets):
    rendered = []
    for line in template.splitlines():
        match = re.fullmatch(r"([A-Z_][A-Z0-9_]*)=(.*)", line)
        if not match:
            rendered.append(line)
            continue

        key, raw_value = match.groups()
        value = shlex.split(raw_value, comments=False, posix=True)[0]
        if value == PLACEHOLDER:
            rendered.append(f"{key}={shlex.quote(secrets[key])}")
        else:
            rendered.append(line)
    return "\n".join(rendered) + "\n"


def generate():
    template = TEMPLATE.read_text(encoding="utf-8")
    secret_keys = parse_template(template)
    ensure_infisical_login()
    secrets = export_secrets()

    missing = [key for key in secret_keys if key not in secrets]
    unfilled = [
        key
        for key in secret_keys
        if key in secrets
        and (
            not isinstance(secrets[key], str)
            or not secrets[key]
            or secrets[key] == "CHANGE_ME"
        )
    ]

    if missing:
        create_missing_secrets(missing)

    if missing or unfilled:
        if not OUTPUT.exists():
            write_env(template)
        if missing:
            print(
                "Created Infisical keys with CHANGE_ME: " + ", ".join(missing),
                file=sys.stderr,
            )
        if unfilled:
            print(
                "Fill these existing Infisical keys: " + ", ".join(unfilled),
                file=sys.stderr,
            )
        raise SystemExit("Fill the listed keys in Infisical, then rerun make sync-env")

    write_env(render_env(template, secrets))


if __name__ == "__main__":
    try:
        generate()
    except json.JSONDecodeError:
        raise SystemExit("infisical export returned invalid JSON")
    print("Generated deploy/.env from .env.example and Infisical")
