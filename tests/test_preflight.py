import os
import tempfile
import unittest
from pathlib import Path

from scripts.preflight import read_env_file, validate


class PreflightTests(unittest.TestCase):
    def valid_values(self):
        return {
            "NAVCORE_DOMAIN": "navcore.net",
            "NAVCORE_RATE_LIMIT_SECRET": "a" * 48,
            "OPENAI_API_KEY": "",
            "REDIS_URL": "",
            "REDIS_PASSWORD": "",
        }

    def test_valid_minimal_configuration(self):
        errors, warnings = validate(self.valid_values())
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_rejects_example_domain_and_placeholder_secret(self):
        values = self.valid_values()
        values["NAVCORE_DOMAIN"] = "example.com"
        values["NAVCORE_RATE_LIMIT_SECRET"] = "replace-with-a-random-secret"
        errors, _ = validate(values)
        self.assertEqual(len(errors), 2)

    def test_rejects_reserved_example_subdomain(self):
        values = self.valid_values()
        values["NAVCORE_DOMAIN"] = "navcore.example.com"
        errors, _ = validate(values)
        self.assertTrue(any("NAVCORE_DOMAIN" in error for error in errors))

    def test_redis_url_requires_matching_strong_password(self):
        values = self.valid_values()
        values["REDIS_URL"] = "redis://:incorrect-password@redis:6379/0"
        values["REDIS_PASSWORD"] = "a-different-password-that-is-long"
        errors, _ = validate(values)
        self.assertTrue(any("must match" in error for error in errors))

    def test_redis_password_without_url_warns(self):
        values = self.valid_values()
        values["REDIS_PASSWORD"] = "a" * 32
        errors, warnings = validate(values)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)

    def test_rejects_placeholder_provider_key(self):
        values = self.valid_values()
        values["OPENAI_API_KEY"] = "replace-with-your-key"
        errors, _ = validate(values)
        self.assertTrue(any("OPENAI_API_KEY" in error for error in errors))

    def test_env_file_permissions_must_be_private(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("NAVCORE_DOMAIN=navcore.net\n", encoding="utf-8")
            path.chmod(0o644)
            errors, _ = validate(self.valid_values(), path)
            self.assertTrue(any("permissions" in error for error in errors))

    def test_reads_quoted_dotenv_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text('NAVCORE_DOMAIN="navcore.net"\n# comment\n', encoding="utf-8")
            self.assertEqual(read_env_file(path)["NAVCORE_DOMAIN"], "navcore.net")


if __name__ == "__main__":
    unittest.main()
