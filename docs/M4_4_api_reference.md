# M4.4 API Reference — BugSense

Base URL: `http://127.0.0.1:8000` (FastAPI auto-docs at `/docs`)

## Core

| Method | Path | Description |
|---|---|---|
| GET | `/` | Serve frontend dashboard |
| GET | `/health` | Health check |
| POST | `/bugs` | Submit bug report (multipart form) |
| GET | `/bugs` | List all bug reports |

## Triage Agent (`/triage`)

| Method | Path | Description |
|---|---|---|
| POST | `/triage/` | Classify bug (severity, priority, component) |
| GET | `/triage/{bug_id}` | Retrieve stored triage result |
| GET | `/triage/` | List recent triage results |

## Log Analysis Agent (`/log-analysis`)

| Method | Path | Description |
|---|---|---|
| POST | `/log-analysis/` | Analyze error log/stack trace |
| GET | `/log-analysis/{bug_id}` | Retrieve stored log analysis |
| GET | `/log-analysis/` | List recent log analysis results |

## Orchestration (`/orchestrate`, `/bug-context`)

| Method | Path | Description |
|---|---|---|
| POST | `/orchestrate/{bug_id}` | (Re)run orchestration for existing bug |
| GET | `/bug-context/{bug_id}` | Retrieve combined bug context |

## Duplicate Detection (`/duplicate-detection`)

| Method | Path | Description |
|---|---|---|
| POST | `/duplicate-detection/` | Detect duplicate bugs |
| GET | `/duplicate-detection/{bug_id}` | Retrieve stored result |

## Root Cause (`/root-cause`)

| Method | Path | Description |
|---|---|---|
| POST | `/root-cause/` | Analyze root cause |
| GET | `/root-cause/{bug_id}` | Retrieve stored result |
| GET | `/root-cause/` | List recent results |

## Remediation (`/remediation`)

| Method | Path | Description |
|---|---|---|
| POST | `/remediation/` | Generate fix recommendations |
| GET | `/remediation/{bug_id}` | Retrieve stored result |
| GET | `/remediation/` | List recent results |

## Analytics (`/analytics`)

| Method | Path | Description |
|---|---|---|
| GET | `/analytics/overview` | Overview counts (historical/submitted/combined) |
| GET | `/analytics/distributions` | Severity/priority/resolution distributions |
| GET | `/analytics/trends` | Monthly/weekly trends |

## Knowledge Base (`/knowledge`)

| Method | Path | Description |
|---|---|---|
| POST | `/knowledge/validate` | Validate a knowledge record for ingestion |
| POST | `/knowledge/ingest` | Ingest an approved resolved bug |
| GET | `/knowledge/records` | List ingested records |

**Total: 26 endpoints across 9 router tags.**