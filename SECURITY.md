# Security policy

## Supported versions

Security fixes go into the latest release. Run the newest `ghcr.io/lobojoel2003/unrenewed`
image or package version.

## Reporting a vulnerability

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/lobojoel2003/Unrenewed/security/advisories/new),
not in public issues. Include what you found, how to reproduce it and its impact. You will get
an acknowledgement within a week.

## Scope notes

- The website accepts anonymous corrections; they change nothing until a reviewer holding
  `UNRENEWED_REVIEW_TOKEN` accepts them. Abuse of the correction form (spam) is a moderation
  issue, but bypassing review is a security issue.
- Operators must set `UNRENEWED_SECRET_KEY` and a strong `UNRENEWED_REVIEW_TOKEN` and serve the
  site over HTTPS.
