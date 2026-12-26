---
name: ablesci-mail-download
description: Download responded/completed PDFs from AbleSci (科研通) email notifications using the user's persistent browser session and deliver validated PDFs to the configured inbox directory (DOWNLOAD ONLY).
---
# AbleSci (科研通) Auto-Download Workflow (Download Only)

Use `modules/mail_watch/mail_watcher.py` (configured via `config.local.json`).

## Hard Safety Rules
1. **DOWNLOAD ONLY**: Only click PDF download buttons/links. **NEVER** click confirm/accept/reject/appeal buttons that change request or points state.
2. **NO CREDENTIALS / NO CAPTCHA BYPASS**: Reuse the user's existing logged-in browser profile. If redirected to login or challenged by CAPTCHA, stop immediately and ask the user to sign in manually.
3. **DELIVER TO INBOX ONLY**: After downloading a PDF, run `python3 modules/mail_watch/mail_watcher.py accept-download <assist_id> "<path>" --title-hint "<title>"` to validate (`%PDF-` header + SHA-256 dedup) and place it in `inbox_dir`.
