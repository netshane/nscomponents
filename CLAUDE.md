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

### Optional extras
Core deps are only `keyring`, `loguru`, `toml`, `pydantic`. Everything else is an extra in `pyproject.toml` (`aws`, `twilio`, `msgraph`, `slack`, `sql`, `ses`, `all`); the `dev` group installs `nscomponents[all]` + pytest.
- Guard optional imports with `_optional.require(module, extra, feature)` so a missing extra raises a helpful `ImportError`. Never import an optional dep at the top of a core module (`boto3` is imported lazily inside `SettingsBase._get_ssm_settings`).
- Optional components are exported lazily from `__init__.py` via PEP 562 `__getattr__` (`_LAZY` map + `TYPE_CHECKING` imports). Keep them out of `__all__` so star-import stays safe. Add new optional components to `_LAZY`, the `TYPE_CHECKING` block, and `tests/test_optional_imports.py`.

### SettingsBase (settings_base.py)
Central configuration system built on Pydantic `BaseModel`. Loads settings via `from_toml()` from multiple TOML sources with deep merging in this precedence order (later wins):
1. `settings.toml` (base, with `[default]` and `[Environment]` sections)
2. AWS SSM Parameter Store (`ssm_prefix` or nested `external--ssm_prefix` keys; uses `{environment}` placeholder in path)
3. `secrets.toml` (then `extend_settings_file`, if given)
4. `settings.local.toml`
5. Environment variables from `external--env_prefix` keys

Environment is read from `ASPNETCORE_ENVIRONMENT` env var (default: `Development`). For SSM paths the environment name is only lowercased (no alias mapping). Requires the `aws` extra. AWS profile comes from the `aws_profile` arg of `from_toml()`, else an `aws_profile` setting, else the default credential chain.

### Other Components
- **nscredentials.py** — retrieves passwords from system keyring
- **emailer_ms_graph.py** — sends email via Microsoft Graph API (supports refresh token or username/password auth)
- **slack_notifier.py** — posts messages via Slack webhooks
- **twilio_notifier.py** — sends SMS via Twilio
- **smtp_notifier.py** — sends email via SMTP over TLS (standard library, no extra)
- **ses_notifier.py** — sends email via the Amazon SES v2 API (`ses` extra)
- **key_value_pair.py** — SQL Server key-value store with TTL/expiration via SQLAlchemy

## Testing

Tests are in `tests/`. The `externaldependencies` pytest marker is used for tests requiring AWS or network access — these are excluded by default via `addopts` in `[tool.pytest.ini_options]` (pyproject.toml).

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

