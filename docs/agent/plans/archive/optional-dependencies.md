# Plan: Optional dependencies per component

## Goal
Users who don't use `TwilioNotifier` shouldn't install or import `twilio`; users who don't use `EmailerMsGraph` shouldn't install or import `msal`. Apply the same pattern to the other heavy or single-purpose dependencies.

## Current state
- **Runtime imports are already isolated.** `nscomponents/__init__.py` only imports `nslogging`, `nscredentials`, and `SettingsBase`. `twilio` and `msal` load only when someone imports `nscomponents.twilio_notifier` or `nscomponents.emailer_ms_graph`. `boto3` is already imported lazily inside `SettingsBase`.
- **Install-time dependencies are not isolated.** `pyproject.toml` lists `twilio`, `msal`, `sqlalchemy`, and `boto3` as required, so every install pulls them in. This is the real problem to fix.
- `requests` is used by `slack_notifier.py` and `emailer_ms_graph.py`, but it is not declared anywhere. It only works now because `twilio` and `boto3` happen to pull it in. Once those become optional, it will break.

## Changes

### 1. Split dependencies into extras (`pyproject.toml`)
```toml
dependencies = [
    "keyring",
    "loguru",
    "toml",
    "pydantic",
]

[project.optional-dependencies]
aws     = ["boto3"]                       # SSM support in SettingsBase
twilio  = ["twilio>=9.11.1"]
msgraph = ["msal>=1.33.0", "requests"]
slack   = ["requests"]
sql     = ["sqlalchemy>=2.0.52"]
all     = ["nscomponents[aws,twilio,msgraph,slack,sql]"]

[dependency-groups]
dev = ["pytest", "nscomponents[all]"]
```
- Install examples: `uv add "nscomponents[twilio] @ git+https://github.com/netshane/nscomponents"` or `[all]`.
- **Decided:** `boto3` is optional (`[aws]` extra). SettingsBase works without it unless `ssm_prefix` is set. In that case the lazy `import boto3` raises a clear error that names the `aws` extra (see step 2). This is breaking for existing SSM users, which the version bump and README cover.

### 2. Clear errors when an extra is missing
Wrap each optional import at the top of its module:
```python
try:
    from twilio.rest import Client
except ImportError as e:  # pragma: no cover
    raise ImportError(
        "TwilioNotifier requires the 'twilio' extra: "
        "uv add 'nscomponents[twilio] @ git+https://github.com/netshane/nscomponents'"
    ) from e
```
Apply this to:
- `twilio_notifier.py` (`twilio`)
- `emailer_ms_graph.py` (`msal`, `requests`)
- `slack_notifier.py` (`requests`)
- `key_value_pair.py` (`sqlalchemy`)
- `settings_base.py`, at the existing lazy `import boto3` inside the SSM loader

A small helper (`nscomponents/_optional.py` → `require(module, extra)`) avoids repeating the message text.

### 3. Lazy top-level exports (`__init__.py`)
This allows `from nscomponents import TwilioNotifier` without importing twilio when the package loads. It uses a module-level `__getattr__` (PEP 562):
```python
from . import nslogging, nscredentials
from .settings_base import SettingsBase

_LAZY = {
    "TwilioNotifier": ".twilio_notifier",
    "EmailerMsGraph": ".emailer_ms_graph",
    "SlackNotifier": ".slack_notifier",
    "KeyValuePair": ".key_value_pair",   # confirm actual class name
}

def __getattr__(name):
    if name in _LAZY:
        import importlib
        mod = importlib.import_module(_LAZY[name], __name__)
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = ["nscredentials", "nslogging", "SettingsBase", *_LAZY]
```
Optional: add an `if TYPE_CHECKING:` block with the real imports so IDEs and type checkers still resolve the names.

### 4. Tests
- Add `tests/test_optional_imports.py`:
  - After `import nscomponents`, assert that `twilio`, `msal`, `sqlalchemy`, and `boto3` are **not** in `sys.modules` (run in a subprocess for a clean interpreter).
  - Simulate a missing extra with `monkeypatch.setitem(sys.modules, "twilio", None)` and check that importing `nscomponents.twilio_notifier` raises an `ImportError` with the helpful message. Do the same for `msal`.
  - Check that lazy `__getattr__` resolves each name, and that unknown names raise `AttributeError`.
- Optional CI check: `uv sync --no-dev` (core only) followed by `python -c "import nscomponents"`.

### 5. Docs and version
- README: add an "Optional components" table that maps each extra to its class, with install commands.
- CLAUDE.md: note the extras pattern under Architecture.
- Bump the version to `0.5.0`. This is breaking for anyone relying on transitive installs of twilio, msal, sqlalchemy, or boto3.
- README: in the "Configuring SSM" section, note that SSM needs the `[aws]` extra.

## Pre-existing issues found during the review (fix separately or alongside)
1. **Duplicate `SettingsBase.py` and `settings_base.py`** are both tracked. They have diverged (different SSM client creation and alias map), and `__init__` uses `settings_base.py`. On case-insensitive macOS filesystems this can confuse git. Merge them and delete one.
2. **`tests/test_settings_base.py` imports `mtz_components`**, not `nscomponents`, so the test suite can't run.
3. **`emailer_ms_graph.py` ignores the `client_id` argument.** It overwrites `self.client_id` with a hard-coded GUID, and `AUTHORITY` is hard-coded to a tenant. Make both constructor parameters.
4. **`requires-python = ">=3.7"`** isn't realistic, because the code uses `str | None` (needs 3.10+ at runtime outside annotations) and pydantic v2 / sqlalchemy 2. Raise it to `>=3.10`.

## Implementation order
1. Fix pre-existing issue 2 so the tests run, and merge issue 1.
2. Make the `pyproject.toml` extras changes and run `uv sync --all-extras`.
3. Add the `_optional` helper and the guarded imports.
4. Add the lazy `__init__` exports.
5. Add the tests and run `uv run pytest`.
6. Update the README and CLAUDE.md, then bump the version.

## Implementation progress

### Step 1 — done (2026-12-03)
- `tests/test_settings_base.py`: import changed from `mtz_components` to `nscomponents`.
- Merged the duplicate settings modules: kept the content of `SettingsBase.py` (newer, from 499498d) and moved it to `settings_base.py`. Deleted `SettingsBase.py`. This fixed two bugs in the old `settings_base.py`:
  - It passed `cls` explicitly to the `_get_ssm_settings` classmethod, which shifted every argument by one.
  - It called `boto3.client("ssm", profile_name=...)`, which is invalid. The new code uses `boto3.Session(profile_name=...).client("ssm")`.
  - It also handles SSM prefixes with or without a trailing slash when stripping key names.
- Carried over as is: the environment alias map (`dev`→`development`, etc.) is commented out in the newer file, so SSM paths only lowercase the environment. CLAUDE.md still describes the alias normalization. **Decide whether to restore it.**
- Result: `uv run --with pytest pytest` → 10 passed, 2 deselected (externaldependencies). pytest isn't a declared dependency until step 2 adds the `dev` group.

### Step 2 — done (2026-12-03)
- `pyproject.toml`: core deps are now `keyring`, `loguru`, `toml`, `pydantic`. Added the extras `aws`, `twilio`, `msgraph`, `slack`, `sql`, and `all` as planned, plus `[dependency-groups] dev = ["pytest", "nscomponents[all]"]`.
- `uv sync --all-extras` resolved and installed pytest. Plain `uv run pytest` now works: 10 passed, 2 deselected.
- Checked with `uv export --no-dev`: the core set contains none of boto3, twilio, msal, sqlalchemy, or requests.
- Note: `uv.lock` grew about 400 lines because `requires-python = ">=3.7"` makes uv lock separate versions for each Python version. Pre-existing issue 4 (raise it to `>=3.10`) would shrink it.

### Step 3 — done (2026-12-03)
- Added `nscomponents/_optional.py` with `require(module, extra, feature)`. It imports the module, or raises an `ImportError` that names the extra and gives the `uv add` command. It only does this when the missing module is the requested package itself. A `ModuleNotFoundError` raised inside an installed package (a broken sub-dependency) is re-raised unchanged.
- Guarded imports:
  - `twilio_notifier` (`twilio`)
  - `emailer_ms_graph` (`requests`, then `msal`; requests goes first because msal imports it internally)
  - `slack_notifier` (`requests`)
  - `key_value_pair` (`sqlalchemy`)
  - the lazy `boto3` import in `SettingsBase._get_ssm_settings` (`aws`)
- Checked by hand: each missing dependency produces the helpful message, and all modules still import normally. Tests: 10 passed. Automated tests for this come in step 5.

### Step 4 — done (2026-12-03)
- `__init__.py`: PEP 562 `__getattr__` lazily exports `TwilioNotifier`, `EmailerMsGraph`, `SlackNotifier`, `KeyValuePair`, and `SqlKeyValuePair`. The resolved value is cached in the module globals. Added `__dir__` and an `if TYPE_CHECKING:` import block for IDEs and type checkers.
- **Deviation from the plan:** the lazy names are *not* in `__all__`. If they were, `from nscomponents import *` would import every component and fail for users without all extras.
- Verified in a fresh interpreter: `import nscomponents` loads none of twilio, msal, sqlalchemy, boto3, or requests. All five names resolve, unknown names raise `AttributeError`, and star-import works. Tests: 10 passed.

### Step 5 — done (2026-12-03)
- Added `tests/test_optional_imports.py` (18 tests):
  - A clean subprocess `import nscomponents` and `from nscomponents import *` load none of twilio, msal, sqlalchemy, boto3, or requests. Star-import exposes only the core names.
  - Every lazy name resolves, is cached, and appears in `dir()`. Unknown names raise `AttributeError`.
  - Each missing extra raises the helpful `ImportError`. Missing deps are simulated with `sys.modules[name] = None`, and the cached component modules are evicted, all via monkeypatch. This covers twilio, msal, requests (in both msgraph and slack), and sqlalchemy, plus a lazy-attribute access and SSM without boto3.
  - `SettingsBase.from_toml` works without boto3 when there is no `ssm_prefix`.
  - `require()` returns the module and does not mask a broken inner dependency.
- Mutation-checked: an eager import in `__init__` fails 2 tests, and disabling the `require` guard fails 7.
- Result: `uv run pytest` gives 28 passed, 2 deselected, passing in either file order.
- Skipped the optional CI check (`uv sync --no-dev` + import): the repo has no CI config. The subprocess tests cover the same behavior.

### Step 6 — done (2026-12-03)
- README:
  - Added an "Optional components" table (extra → class → packages) with install examples, notes on lazy root imports and the missing-extra error, and an upgrade note for 0.4.x users.
  - The SSM section now says it needs `[aws]`.
  - Fixed the core components list.
- SSM environment aliases: **decided to update the docs to match the code**, which only lowercases the name with no alias map. Corrected the README and CLAUDE.md. The README also had the wrong variable name (`ASPNET_ENVIRONMENT` → `ASPNETCORE_ENVIRONMENT`).
- CLAUDE.md:
  - Added an "Optional extras" Architecture section (`require` helper, `_LAZY` exports, keep them out of `__all__`).
  - Fixed stale file names (`settings_base.py`, `emailer_ms_graph.py`) and the location of the pytest `addopts`.
- Version bumped from `0.4.1` to `0.5.0`, and `uv.lock` was refreshed. Did not build. `dist/` still holds the 0.4.0 artifacts; delete them before `uv build`.

## Summary
All 6 steps are complete on branch `feat/optional-dependencies`.
- The core install is now `keyring`, `loguru`, `toml`, and `pydantic`. `boto3`, `twilio`, `msal`, `requests`, and `sqlalchemy` move to the `aws`, `twilio`, `msgraph`, `slack`, `sql`, and `all` extras.
- Missing extras raise an `ImportError` that names the extra to install, through `_optional.require`.
- Optional classes are lazily exported from the package root.
- 18 new tests cover these behaviors. The suite is 28 passed, 2 deselected.
- Pre-existing issues 1 (duplicate settings modules) and 2 (broken test import) were fixed in step 1.
- Issues 3 and 4 were fixed after step 6 (below).

### Pre-existing issues 3 and 4 — done (2026-12-03)
- Issue 3, `EmailerMsGraph`:
  - Removed the hard-coded client ID override, so the `client_id` argument is now used.
  - Added an `authority` keyword argument, appended last so existing positional calls still work. It defaults to `DEFAULT_AUTHORITY = "https://login.microsoftonline.com/organizations"`, so no tenant is baked in.
  - Callers that relied on the old hard-coded tenant must pass `authority=` themselves; this is noted in the README upgrade section.
  - Added `tests/test_emailer_ms_graph.py`, which uses a fake MSAL app with no network.
- Issue 4: `requires-python` raised to `>=3.10`. `uv lock` went from 143 to 57 resolved packages, and `uv.lock` shrank by about 3.5k lines.
- `pyproject.toml` `readme` corrected from `readme.md` to `README.md`. The old name only worked on case-insensitive filesystems. A test build of 0.5.0 succeeded.
- Tests: 30 passed, 2 deselected.
