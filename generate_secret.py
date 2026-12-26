#!/usr/bin/env python3
"""Print a cryptographically random NavCore server-side secret."""
import secrets

if __name__ == "__main__":
    print(secrets.token_urlsafe(48))
