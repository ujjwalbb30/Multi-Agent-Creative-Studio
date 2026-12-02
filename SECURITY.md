# Security Policy

## Reporting a vulnerability

If you find a security issue in this repository (for example, a leaked credential, an unsafe default in the deploy scripts, or a vulnerable dependency), please report it privately rather than opening a public issue.

- Preferred: use GitHub's private vulnerability reporting on this repository (the "Report a vulnerability" button under the Security tab).
- Alternative: open a minimal issue that says only that you have found a security concern and asks for a private channel, without disclosing details publicly.

Please include enough detail to reproduce the issue and, if possible, a suggested fix. You can expect an acknowledgement within a few days.

## Scope and good practices

This is an educational workshop project. A few things to keep in mind when running it:

- Secrets (such as `NOTION_TOKEN`) belong in Google Cloud Secret Manager or a local, git-ignored `.env`, never in committed files. Only `.env.example` with placeholder values is tracked.
- The specialist services are deployed IAM-only (`--no-allow-unauthenticated`), each with its own service account; only the orchestrator's service account may invoke them, and it sends a Google ID token with every A2A call. (The original upstream workshop used `--allow-unauthenticated` for convenience; this fork does not.)
- Use Application Default Credentials (`gcloud auth application-default login`) rather than long-lived service-account keys.
- Generated image URLs are short-lived signed URLs (one hour by default).

## Supported versions

This repository tracks a single main branch. Fixes are applied to `main`; there are no long-term support branches.
