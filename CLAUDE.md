# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

`nscomponents` is an Python utility library for commonly used helper functions. It provides configuration management, logging, credential handling, notifications (email/Slack/SMS), and SQL key-value storage.

## Commands

### Install dependencies
```bash
uv sync
```

### Run tests
```bash
uv run pytest                    # runs all tests except externaldependencies-marked tests
uv run pytest -v --junitxml=test-results.xml   # CI-style run with JUnit output
uv run pytest -k test_name       # run a single test by name
uv run pytest -m externaldependencies  # run only tests requiring AWS/network
```

### Build package
```bash
uv build
```
Version must be incremented in `pyproject.toml` before building — pip won't pick up updates from git URLs otherwise. Delete old artifacts from `dist/` before building.

## Architecture

All modules live in a flat structure under `nscomponents/`. The package exports key classes from `__init__.py`.

### SettingsBase (SettingsBase.py)
Central configuration system built on Pydantic `BaseModel`. Loads settings via `from_toml()` from multiple TOML sources with deep merging in this precedence order (later wins):
1. `settings.toml` (base, with `[default]` and `[Environment]` sections)
2. AWS SSM Parameter Store (if `ssm_prefix` key exists in base settings; uses `{environment}` placeholder in path)
3. `secrets.toml`
4. `settings.local.toml`

Environment is read from `ASPNETCORE_ENVIRONMENT` env var (default: `Development`). Environment names are normalized for SSM paths (e.g., `dev`→`development`, `prd`→`production`, `qa`→`staging`).

### Other Components
- **nscredentials.py** — retrieves passwords from system keyring
- **emailer_graph.py** — sends email via Microsoft Graph API (supports refresh token or username/password auth)
- **slack_notifier.py** — posts messages via Slack webhooks
- **twilio_notifier.py** — sends SMS via Twilio
- **key_value_pair.py** — SQL Server key-value store with TTL/expiration via SQLAlchemy

## Testing

Tests are in `tests/`. The `externaldependencies` pytest marker is used for tests requiring AWS or network access — these are excluded by default via `pytest.ini` `addopts`.

## git
- make commit messages as brief as possible, ideally one line.  Add bulleted points for additional one line details if necessary.
- use Conventional Commits formatting

## claude behavior
- spec and feature documents are stored in `docs/agent/specs`
- implementation plan documents are stored in `docs/agent/plans`
- If a plan file is provided, write a summary of the implementation in the plan upon completion    of  implementation.

## Memory
- create notes and lessons learned in the `docs/agent/memory/` directory.  Use MEMORY.md as the    main file.
- notes in this file should be very short and concise, capturing only the essential information    and key takeaways.
- Larger notes or explanations should be stored in separate files within the `docs/agent/memory/`  directory, and referenced from MEMORY.md as needed.

