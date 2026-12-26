# Security Policy

## Supported versions

Security fixes are applied to the latest version on the `main` branch. There are currently no separately maintained release branches.

## Reporting a vulnerability

Please do not report exploitable vulnerabilities in public GitHub issues or pull requests.

Use GitHub's **Report a vulnerability** feature on this repository's Security tab to submit a private vulnerability report. Include:

- A concise description and affected component or commit.
- Reproduction steps or a proof of concept that does not access other people's data.
- The potential impact and any known mitigations.
- Your preferred contact details for follow-up.

Do not include real API keys, passwords, private user data, or production logs containing secrets. Redact sensitive values before submitting evidence.

## Response expectations

The maintainers will acknowledge a report as soon as reasonably possible, assess severity and reproducibility, and coordinate a fix and disclosure timeline with the reporter. Please allow time for remediation before public disclosure.

## Deployment security notes

- Never commit `.env`, provider credentials, Redis passwords, or generated production secrets.
- Keep the app behind HTTPS and a trusted reverse proxy; do not expose the stdlib development server directly to the internet.
- The assistant endpoint currently has rate limiting but no end-user authentication. Put an identity-aware gateway in front of public deployments.
- Keep dependencies and container base images updated, review automated dependency alerts, and monitor provider usage.
- Treat logs and backups as sensitive operational data; restrict access and test restores.
