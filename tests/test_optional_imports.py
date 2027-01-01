"""Tests for optional-extra handling: lazy exports and missing-extra errors."""

import importlib
import inspect
import subprocess
import sys
import textwrap

import pytest

import nscomponents
from nscomponents import SettingsBase
from nscomponents._optional import require

HEAVY = ("twilio", "msal", "sqlalchemy", "boto3", "requests")

LAZY_NAMES = {
    "TwilioNotifier": "nscomponents.twilio_notifier",
    "EmailerMsGraph": "nscomponents.emailer_ms_graph",
    "MsalRefreshTokenAuth": "nscomponents.emailer_ms_graph",
    "SesNotifier": "nscomponents.ses_notifier",
    "SlackNotifier": "nscomponents.slack_notifier",
    "KeyValuePair": "nscomponents.key_value_pair",
    "SqlKeyValuePair": "nscomponents.key_value_pair",
}


def _run_clean(code: str) -> str:
    """Run code in a fresh interpreter and return its stdout."""
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _hide(monkeypatch, *names: str) -> None:
    """Make packages look uninstalled and evict modules that import them."""
    keep = {"nscomponents._optional", "nscomponents.settings_base"}
    for mod in list(sys.modules):
        is_component = mod.startswith("nscomponents.") and mod not in keep
        is_hidden = any(mod == n or mod.startswith(n + ".") for n in names)
        if is_component or is_hidden:
            monkeypatch.delitem(sys.modules, mod)
    for name in names:
        monkeypatch.setitem(sys.modules, name, None)


# --- package import stays light -------------------------------------------


def test_import_package_does_not_load_optional_deps():
    out = _run_clean(
        f"""
        import sys, nscomponents
        print(",".join(m for m in {HEAVY!r} if m in sys.modules))
        """
    )
    assert out == ""


def test_star_import_is_safe_and_light():
    out = _run_clean(
        f"""
        import sys
        ns = {{}}
        exec("from nscomponents import *", ns)
        print(sorted(k for k in ns if not k.startswith("__")))
        print(",".join(m for m in {HEAVY!r} if m in sys.modules))
        """
    )
    names, loaded = (out.splitlines() + [""])[:2]
    assert names == "['SettingsBase', 'SmtpNotifier', 'nscredentials', 'nslogging']"
    assert loaded == ""


# --- lazy __getattr__ ------------------------------------------------------


@pytest.mark.parametrize("name, module", LAZY_NAMES.items())
def test_lazy_export_resolves(name, module):
    obj = getattr(nscomponents, name)
    assert obj is getattr(importlib.import_module(module), name)
    assert name in vars(nscomponents)  # cached after first access


def test_unknown_attribute_raises():
    with pytest.raises(AttributeError, match="has no attribute 'Nope'"):
        nscomponents.Nope  # noqa: B018


# --- missing extras --------------------------------------------------------


@pytest.mark.parametrize(
    "module, missing, extra, feature",
    [
        ("nscomponents.twilio_notifier", "twilio", "twilio", "TwilioNotifier"),
        ("nscomponents.emailer_ms_graph", "msal", "msgraph", "EmailerMsGraph"),
        ("nscomponents.emailer_ms_graph", "requests", "msgraph", "EmailerMsGraph"),
        ("nscomponents.slack_notifier", "requests", "slack", "SlackNotifier"),
        ("nscomponents.ses_notifier", "boto3", "ses", "SesNotifier"),
    ],
)
def test_missing_extra_raises_helpful_error(monkeypatch, module, missing, extra, feature):
    _hide(monkeypatch, missing)
    with pytest.raises(ImportError) as exc:
        importlib.import_module(module)
    msg = str(exc.value)
    assert f"{feature} requires the '{extra}' extra" in msg
    assert f"nscomponents[{extra}]" in msg


def test_key_value_pair_base_does_not_need_sql(monkeypatch):
    _hide(monkeypatch, "sqlalchemy")
    kvp = importlib.import_module("nscomponents.key_value_pair")
    assert kvp.KeyValuePair(app="x").app == "x"
    with pytest.raises(ImportError) as exc:
        kvp.SqlKeyValuePair(engine=None)
    msg = str(exc.value)
    assert "SqlKeyValuePair requires the 'sql' extra" in msg
    assert "nscomponents[sql]" in msg


def test_dir_and_introspection_skip_unloaded_lazy_names(monkeypatch):
    _hide(monkeypatch, "twilio")
    monkeypatch.delitem(vars(nscomponents), "TwilioNotifier", raising=False)
    assert "TwilioNotifier" not in dir(nscomponents)
    inspect.getmembers(nscomponents)  # must not raise ImportError


def test_lazy_export_surfaces_missing_extra(monkeypatch):
    _hide(monkeypatch, "twilio")
    monkeypatch.delitem(vars(nscomponents), "TwilioNotifier", raising=False)
    with pytest.raises(ImportError, match="'twilio' extra"):
        nscomponents.TwilioNotifier  # noqa: B018


def test_ssm_without_boto3_raises_helpful_error(monkeypatch):
    _hide(monkeypatch, "boto3")
    with pytest.raises(ImportError, match="requires the 'aws' extra"):
        SettingsBase._get_ssm_settings("/app/{environment}/", "dev")


def test_settings_without_ssm_prefix_does_not_need_boto3(monkeypatch, tmp_path):
    _hide(monkeypatch, "boto3")
    (tmp_path / "settings.toml").write_text('[default]\nfoo = "bar"\n')
    settings = SettingsBase.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "missing.toml"),
        local_file=str(tmp_path / "missing.toml"),
        environment_var=None,
    )
    assert settings.settings["foo"] == "bar"


# --- require() helper ------------------------------------------------------


def test_require_returns_module():
    assert require("json", "x", "X") is importlib.import_module("json")


def test_require_dotted_module_reports_missing_parent(monkeypatch):
    monkeypatch.setitem(sys.modules, "fakeroot_nsc", None)
    with pytest.raises(ImportError, match="'fake' extra"):
        require("fakeroot_nsc.sub", "fake", "Fake")


def test_require_dotted_module_does_not_mask_sibling_errors(monkeypatch, tmp_path):
    """An installed package whose submodule imports a missing sibling must
    surface the real error, not claim the extra is missing."""
    pkg = tmp_path / "fakepkg2_nsc"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "rest.py").write_text("import fakepkg2_nsc.gone_nsc\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ImportError) as exc:
        require("fakepkg2_nsc.rest", "fake", "Fake")
    assert "extra" not in str(exc.value)


def test_require_does_not_mask_inner_import_errors(monkeypatch, tmp_path):
    """A package that is installed but has a broken dependency must surface
    the real error rather than claim the extra is missing."""
    pkg = tmp_path / "fakepkg_nsc"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("import nonexistent_dep_nsc\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ModuleNotFoundError) as exc:
        require("fakepkg_nsc", "fake", "Fake")
    assert exc.value.name == "nonexistent_dep_nsc"
    assert "extra" not in str(exc.value)
