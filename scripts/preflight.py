#!/usr/bin/env python3
"""Fail-fast checks for production NavCore environment configuration."""
import argparse
import os
import re
import stat
import sys
from pathlib import Path
from urllib.parse import urlsplit


PLACEHOLDERS = ("replace-with", "your_", "example", "changeme", "password")
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$")


def read_env_file(path):
    """Read simple KEY=VALUE dotenv entries without shell expansion."""
    values = {}
    for line_number, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"{path}:{line_number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"{path}:{line_number}: invalid variable name")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def validate(values, env_path=None):
    errors = []
    warnings = []
    domain = values.get("NAVCORE_DOMAIN", "").strip()
    if (
        not domain
        or not DOMAIN_RE.fullmatch(domain)
        or domain.lower() in {"example.com", "example.org", "localhost"}
        or domain.lower().endswith((".example", ".example.com", ".example.org"))
    ):
        errors.append("NAVCORE_DOMAIN must be a real fully-qualified domain (not an example or localhost value).")

    secret = values.get("NAVCORE_RATE_LIMIT_SECRET", "")
    if len(secret) < 32 or any(token in secret.lower() for token in PLACEHOLDERS):
        errors.append("NAVCORE_RATE_LIMIT_SECRET must be a generated, non-placeholder secret of at least 32 characters.")

    api_key = values.get("OPENAI_API_KEY", "").strip()
    if api_key and any(token in api_key.lower() for token in PLACEHOLDERS):
        errors.append("OPENAI_API_KEY contains a placeholder; provide a real provider-issued key or leave it empty.")

    redis_url = values.get("REDIS_URL", "").strip()
    redis_password = values.get("REDIS_PASSWORD", "")
    if redis_url:
        parsed = urlsplit(redis_url)
        if parsed.scheme not in ("redis", "rediss") or not parsed.hostname:
            errors.append("REDIS_URL must be a valid redis:// or rediss:// URL with a hostname.")
        elif not redis_password or len(redis_password) < 24:
            errors.append("When REDIS_URL is set, REDIS_PASSWORD must contain at least 24 characters.")
        elif parsed.password != redis_password:
            errors.append("The password embedded in REDIS_URL must match REDIS_PASSWORD.")
    elif redis_password:
        warnings.append("REDIS_PASSWORD is set but REDIS_URL is empty; the app will use its in-memory limiter.")

    if env_path and Path(env_path).exists() and hasattr(os, "stat"):
        mode = stat.S_IMODE(Path(env_path).stat().st_mode)
        if mode & 0o077:
            errors.append(f"{env_path} permissions are too broad; restrict it with chmod 600.")

    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".env", help="dotenv file to validate (default: .env)")
    args = parser.parse_args(argv)
    try:
        values = read_env_file(args.env_file)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    errors, warnings = validate(values, args.env_file)
    for warning in warnings:
        print(f"WARNING: {warning}")
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        print(f"Deployment preflight failed with {len(errors)} error(s).", file=sys.stderr)
        return 1
    print("Deployment environment preflight passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
