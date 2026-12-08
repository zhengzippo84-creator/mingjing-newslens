# Security Policy

## Scope

明镜 NewsLens is a **local-first** application.

- Data is stored locally in `data/newslens.db`.
- The HTTP service binds to `127.0.0.1`.
- No telemetry, crash upload or analytics is included.
- Public RSS feeds and public discussion APIs are fetched for news content.
- The optional machine translation feature sends article title/summary text to
  MyMemory's public endpoint.

## Reporting

If you find a security issue, please open a GitHub issue and clearly mark it as
`security`.  Include:

1. Reproduction steps.
2. Affected version / platform.
3. Whether the issue affects source mode, packaged mode, or both.

Please do not include secrets or personal data in public issues.

## Notes

This is a news triage tool, not a security appliance.  Credibility scores are
algorithmic screening and must not be treated as authoritative fact checking.
