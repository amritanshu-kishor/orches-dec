# Security & AI Safety Architecture

This repository processes read-only marketing analytics databases, campaign briefs, local creative media, and optional browser CSV uploads with deterministic verification and AI safety controls.

## 1. Data & Storage Isolation

- **Read-only SQLite access**: Connections open in `?mode=ro` URI mode with `PRAGMA query_only=ON`, `PRAGMA trusted_schema=OFF`, parameterized SQL (`?` placeholders), and fixed model-to-table allowlists (`code/backend/store.py`).
- **Path-traversal prevention**: Media paths require relative `media/...` roots below the resolved `dataset/media/` directory, reject drive letters/backslashes/`..`/alternate streams, and restrict extensions to `.jpg` / `.mp4` within configurable size bounds.
- **Atomic artifact publication**: Runs write via temp-file swap (`code/backend/output.py`) and bind `output.csv`, `trace.jsonl`, and `evaluation.md` using SHA-256 manifests and request/run correlation IDs.

## 2. API & Frontend Security Controls

- **HTTP hardening (`code/backend/api.py`)**: Responses emit `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`, and `Cache-Control: no-store` on decision, batch, evaluation, and error routes.
- **Strict CORS & bounded concurrency**: `CORSMiddleware` enforces an explicit origin list (`CDA_CORS_ORIGINS`, never wildcard `*` with credentials), alongside configurable upload size caps and bounded concurrency semaphores (`code/backend/settings.py`).
- **Error & log secret redaction**: `SecretRedactingFilter` and `redact_secrets()` (`code/backend/security.py`) strip Bearer headers, `sk-`/`rk-`/`pk-` tokens, and `api_key=` patterns from logs, while HTTP error handlers suppress internal stack traces and filesystem paths.
- **XSS-safe Markdown (`code/frontend/src/components/shared/SafeMarkdown.tsx`)**: Untrusted campaign briefs and reports render with `skipHtml`, a strict `http:`/`https:`/`mailto:` link transform (stripping `javascript:` and `data:` URIs), and `rel="noopener noreferrer"`.

## 3. AI / VLM Guardrails

- **Prompt-injection isolation (`code/backend/security.py`, `code/backend/provider.py`)**: Campaign copy, user questions, and CSV inputs are scanned (`detect_prompt_injection`), stripped of invisible/control characters, and passed as inert JSON payloads inside a `user` turn separated from an immutable `system` instruction hierarchy.
- **Structured output & bounded authority**: Optional vision calls enforce `response_format={"type": "json_object"}`, strict `Choice` schema (`extra="forbid"`), token/response-byte caps, and range validation (`0 <= cue < len(observations)`). AI output cannot alter budgets, eligibility, cutoff filtering, or evidence citations—every plan still passes deterministic `verify()` and independent `evaluation.checks.check()`.
- **SSRF defense**: Remote provider URLs require `https://`, disallow embedded URL credentials/query parameters, and block link-local/private/cloud-metadata hosts (`169.254.0.0/16`, `metadata.google.internal`, RFC1918/loopback) unless `CDA_ALLOW_LOCAL_PROVIDER=true` is set for explicit loopback testing.
