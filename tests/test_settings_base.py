from dataclasses import dataclass
import pytest
from nscomponents import SettingsBase


@dataclass
class GatekeeperSettings:
    url: str = None
    client_id: str = None
    client_secret: str = None
    scopes: list = None
    grant_type: str = None


class MySettingsNested(SettingsBase):
    foo: str = None
    bar: int = None
    secret_token: str = None
    gatekeeper: GatekeeperSettings = None


class MySettings(SettingsBase):
    foo: str = None
    bar: int = None
    secret_token: str = None
    order_test_1: str = None
    order_test_2: str = None
    # Added fields used in SSM precedence test
    base_only: str = None
    override_env: str = None
    override_ssm: str = None
    override_local: str = None
    override_secret: str = None


def test_from_toml_with_env(tmp_path):
    (tmp_path / "settings.toml").write_text(
        """
[default]
foo = "from_settings"

[default.gatekeeper]
url = "https://example.com"
client_id = "from_settings_client_id"
scopes = ["from_settings_scope"]
grant_type = "from_settings_grant_type"

[development.gatekeeper]
url = "https://dev.example.com"
"""
    )

    (tmp_path / "secrets.toml").write_text(
        """
[default]
secret_token = "from_secrets"

[default.gatekeeper]
client_secret = "from_secrets_client_secret"
"""
    )

    (tmp_path / "settings.local.toml").write_text(
        """
[default]
foo = "from_local"
bar = 42

[default.gatekeeper]
grant_type = "from_local"
"""
    )

    settings = MySettingsNested.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "secrets.toml"),
        local_file=str(tmp_path / "settings.local.toml"),
        force_env="development",
        use_env_settings=True,
    )

    assert settings.foo == "from_local"
    assert settings.bar == 42
    assert settings.secret_token == "from_secrets"

    assert settings.gatekeeper.client_id == "from_settings_client_id"
    assert settings.gatekeeper.client_secret == "from_secrets_client_secret"
    assert settings.gatekeeper.url == "https://dev.example.com"
    assert settings.gatekeeper.scopes == ["from_settings_scope"]
    assert settings.gatekeeper.grant_type == "from_local"


def test_from_toml_sub_settings(tmp_path):
    (tmp_path / "settings.toml").write_text(
        """
[default]
foo = "from_settings"

[default.gatekeeper]
url = "https://example.com"
client_id = "from_settings_client_id"
scopes = ["from_settings_scope"]
grant_type = "from_settings_grant_type"
"""
    )

    (tmp_path / "secrets.toml").write_text(
        """
[default]
secret_token = "from_secrets"

[default.gatekeeper]
client_secret = "from_secrets_client_secret"
"""
    )

    (tmp_path / "settings.local.toml").write_text(
        """
[default]
foo = "from_local"
bar = 42

[default.gatekeeper]
grant_type = "from_local"
"""
    )

    settings = MySettingsNested.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "secrets.toml"),
        local_file=str(tmp_path / "settings.local.toml"),
        environment_var=None,
        use_env_settings=True,
    )

    assert settings.foo == "from_local"
    assert settings.bar == 42
    assert settings.secret_token == "from_secrets"

    assert settings.gatekeeper.client_id == "from_settings_client_id"
    assert settings.gatekeeper.client_secret == "from_secrets_client_secret"
    assert settings.gatekeeper.url == "https://example.com"
    assert settings.gatekeeper.scopes == ["from_settings_scope"]
    assert settings.gatekeeper.grant_type == "from_local"


def test_from_toml_base_secret_local_order(tmp_path):
    # Arrange
    (tmp_path / "settings.toml").write_text(
        """
[default]
foo = "from_settings"
order_test_1="from_settings.toml"
order_test_2="from_settings.toml"
"""
    )

    (tmp_path / "secrets.toml").write_text(
        """
[default]
secret_token = "from_secrets"
order_test_1="from_secrets.toml"
order_test_2="from_secrets.toml"
"""
    )

    (tmp_path / "settings.local.toml").write_text(
        """
[default]
foo = "from_local"
bar = 42
order_test_2="from_local.toml"
"""
    )

    # Act
    settings = MySettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "secrets.toml"),
        local_file=str(tmp_path / "settings.local.toml"),
        environment_var=None,
        use_env_settings=True,
    )

    # Assert
    assert settings.foo == "from_local"
    assert settings.bar == 42
    assert settings.secret_token == "from_secrets"

    assert settings.order_test_1 == "from_secrets.toml"
    assert settings.order_test_2 == "from_local.toml"


def test_from_toml_skips_ssm_when_prefix_missing(tmp_path, monkeypatch):
    # Arrange: create base settings without ssm_prefix and monkeypatch _get_ssm_settings
    (tmp_path / "settings.toml").write_text(
        """
[default]
foo = "base"
"""
    )

    called = {"flag": False}

    def fake_get_ssm(
        cls, ssm_prefix, environment, aws_profile=None
    ):  # pragma: no cover - shouldn't run
        called["flag"] = True
        return {}

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", classmethod(fake_get_ssm))

    # Act
    settings = MySettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var=None,  # prevent env lookup noise
        use_env_settings=True,
    )

    # Assert
    assert settings.foo == "base"
    assert called["flag"] is False


def test_from_toml_with_ssm_precedence(tmp_path, monkeypatch):
    """Arrange/Act/Assert: verify precedence when ssm_prefix provided.

    Merge order: base -> SSM -> secret -> local -> external_env.
    secrets.toml and settings.local.toml win over SSM.
    """
    # Arrange
    (tmp_path / "settings.toml").write_text(
        """
[default]
ssm_prefix = "/my/app/{environment}"
base_only = "base_val"
override_env = "base_env_val"
override_ssm = "base_ssm_val"
override_local = "base_local_val"
override_secret = "base_secret_val"

[development]
override_env = "env_val"
override_ssm = "env_env_val"
override_local = "env_local_val"
override_secret = "env_secret_val"
"""
    )

    (tmp_path / "secrets.toml").write_text(
        """
[default]
override_secret = "secret_val"
override_local = "secret_local_val"
"""
    )

    (tmp_path / "settings.local.toml").write_text(
        """
[default]
override_local = "local_val"
override_secret = "local_secret_val"
"""
    )

    # Monkeypatch SSM fetch — SSM beats settings.toml but not secrets/local
    def fake_get_ssm(cls, ssm_prefix, environment, aws_profile=None):
        assert ssm_prefix == "/my/app/{environment}"
        assert environment == "development"
        return {
            "override_ssm": "ssm_val",
            "override_local": "ssm_local_val",
            "override_secret": "ssm_secret_val",
        }

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", classmethod(fake_get_ssm))

    # Act
    settings = MySettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "secrets.toml"),
        local_file=str(tmp_path / "settings.local.toml"),
        force_env="development",
        use_env_settings=True,
    )

    # Assert
    assert settings.base_only == "base_val"
    # env overrides base
    assert settings.override_env == "env_val"
    # ssm overrides settings.toml
    assert settings.override_ssm == "ssm_val"
    # settings.local.toml overrides ssm
    assert settings.override_local == "local_val"
    # local overrides secret, and both override ssm
    assert settings.override_secret == "local_secret_val"


def test_from_toml_secrets_override_ssm(tmp_path, monkeypatch):
    (tmp_path / "settings.toml").write_text(
        """
[default]
ssm_prefix = "/my/app/{environment}"
override_secret = "base_val"
override_ssm = "base_val"
"""
    )
    (tmp_path / "secrets.toml").write_text(
        """
[default]
override_secret = "secret_val"
"""
    )

    monkeypatch.setattr(
        SettingsBase,
        "_get_ssm_settings",
        classmethod(
            lambda cls, *a, **kw: {
                "override_secret": "ssm_val",
                "override_ssm": "ssm_val",
            }
        ),
    )

    settings = MySettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "secrets.toml"),
        local_file=str(tmp_path / "missing.toml"),
        environment_var=None,
    )

    assert settings.override_secret == "secret_val"
    assert settings.override_ssm == "ssm_val"


def test_from_toml_local_overrides_nested_external_ssm(tmp_path, monkeypatch):
    class NestedSettings(SettingsBase):
        example: dict = None

    (tmp_path / "settings.toml").write_text(
        """
[default.example]
"external--ssm_prefix" = "/app/nested/"
keep = "base"
"""
    )
    (tmp_path / "settings.local.toml").write_text(
        """
[default.example]
overridden = "local"
"""
    )

    monkeypatch.setattr(
        SettingsBase,
        "_get_ssm_settings",
        classmethod(
            lambda cls, *a, **kw: {"overridden": "ssm", "ssm_only_key": "ssm"}
        ),
    )

    settings = NestedSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "missing.toml"),
        local_file=str(tmp_path / "settings.local.toml"),
        environment_var=None,
    )

    assert settings.example == {
        "keep": "base",
        "overridden": "local",
        "ssm_only_key": "ssm",
    }


@pytest.mark.parametrize("arg_profile, setting_profile, expected", [
    ("arg-profile", None, "arg-profile"),
    (None, "setting-profile", "setting-profile"),
    ("arg-profile", "setting-profile", "arg-profile"),
    (None, None, None),
])
def test_from_toml_passes_aws_profile_to_ssm(
    tmp_path, monkeypatch, arg_profile, setting_profile, expected
):
    lines = ["[default]", 'ssm_prefix = "/my/app/"']
    if setting_profile:
        lines.append(f'aws_profile = "{setting_profile}"')
    lines += ["[default.example]", '"external--ssm_prefix" = "/app/nested/"']
    (tmp_path / "settings.toml").write_text("\n".join(lines) + "\n")

    seen = []

    def fake_get_ssm(cls, ssm_prefix, environment, aws_profile=None):
        seen.append(aws_profile)
        return {}

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", classmethod(fake_get_ssm))

    SettingsBase.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "missing.toml"),
        local_file=str(tmp_path / "missing.toml"),
        environment_var=None,
        aws_profile=arg_profile,
    )

    assert seen == [expected, expected]


class _FakePaginator:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def paginate(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self.pages)


class _FakeSsmClient:
    def __init__(self, pages):
        self.paginator = _FakePaginator(pages)
        self.operations = []

    def get_paginator(self, operation):
        self.operations.append(operation)
        return self.paginator


def _ssm_pages():
    return [
        {"Parameters": [{"Name": "/app/development/cfg/foo", "Value": "ssm_foo"}]},
        {"Parameters": [{"Name": "/app/development/cfg/bar", "Value": "7"}]},
    ]


def test_from_toml_real_ssm_call(tmp_path, monkeypatch):
    """Exercise the real _get_ssm_settings with boto3.client patched."""
    boto3 = pytest.importorskip("boto3")

    client = _FakeSsmClient(_ssm_pages())
    services = []

    def fake_client(service, *args, **kwargs):
        services.append(service)
        return client

    monkeypatch.setattr(boto3, "client", fake_client)

    (tmp_path / "settings.toml").write_text(
        """
[default]
ssm_prefix = "/app/{environment}/cfg"
foo = "base"
"""
    )

    settings = MySettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        secrets_file=str(tmp_path / "missing.toml"),
        local_file=str(tmp_path / "missing.toml"),
        force_env="Development",
    )

    assert services == ["ssm"]
    assert client.operations == ["get_parameters_by_path"]
    assert client.paginator.calls == [
        {"Path": "/app/development/cfg", "Recursive": False, "WithDecryption": True}
    ]
    assert settings.foo == "ssm_foo"
    assert settings.bar == 7


def test_get_ssm_settings_uses_aws_profile(monkeypatch):
    boto3 = pytest.importorskip("boto3")

    client = _FakeSsmClient(_ssm_pages())
    profiles = []

    class FakeSession:
        def __init__(self, profile_name=None):
            profiles.append(profile_name)

        def client(self, service):
            assert service == "ssm"
            return client

    def no_default_client(*a, **kw):
        raise AssertionError("default boto3.client used despite aws_profile")

    monkeypatch.setattr(boto3, "Session", FakeSession)
    monkeypatch.setattr(boto3, "client", no_default_client)

    result = SettingsBase._get_ssm_settings(
        "/app/{environment}/cfg", "development", aws_profile="my-profile"
    )

    assert profiles == ["my-profile"]
    assert result == {"foo": "ssm_foo", "bar": "7"}


def test_from_toml_ignores_unknown_ssm_key(tmp_path, monkeypatch):
    """Arrange/Act/Assert: unknown SSM key not defined on model is ignored as attribute.

    This is to verify adding keys to ssm will not cause issues with the app if the code is not updated.
    """
    # Arrange
    (tmp_path / "settings.toml").write_text(
        """
[default]
ssm_prefix = "/my/app/{environment}"
foo = "base_val"

[development]
foo = "env_val"
"""
    )

    def fake_get_ssm(cls, ssm_prefix, environment, aws_profile=None):
        assert ssm_prefix == "/my/app/{environment}"
        assert environment == "development"
        return {
            "foo": "foo_from_ssm",  # should override env/base
            "unknown_key": "should_be_ignored_as_attribute",
        }

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", classmethod(fake_get_ssm))

    # Act
    settings = MySettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        force_env="development",
        use_env_settings=True,
    )

    # Assert
    assert settings.foo == "foo_from_ssm"
    assert "unknown_key" in settings.settings
    assert settings.settings["unknown_key"] == "should_be_ignored_as_attribute"
    assert not hasattr(settings, "unknown_key")


def test_from_toml_external_ssm_prefix(tmp_path, monkeypatch):
    """Verify external--ssm_prefix loads SSM params at the correct depth.

    - Top-level external--ssm_prefix merges SSM params into the top level.
    - Nested external--ssm_prefix merges SSM params into the nested dict.
    - The external--ssm_prefix keys themselves are removed from the result.
    - Existing settings at each level are preserved.
    """

    class ExternalSSMSettings(SettingsBase):
        foo: str = None
        bar: int = None
        ssm_top: str = None
        example: dict = None

    # Arrange
    (tmp_path / "settings.toml").write_text(
        """
[default]
foo = "original"
bar = 42

"external--ssm_prefix" = "/app/top/"

[default.example]
test3 = "test3"
"external--ssm_prefix" = "/app/nested/"
"""
    )

    def fake_get_ssm(cls, ssm_prefix, environment, aws_profile=None):
        if ssm_prefix == "/app/top/":
            return {"ssm_top": "from_ssm_top", "foo": "ssm_overrides_foo"}
        if ssm_prefix == "/app/nested/":
            return {"nested_key": "from_ssm_nested", "test3": "ssm_overrides_test3"}
        return {}

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", classmethod(fake_get_ssm))

    # Act
    settings = ExternalSSMSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var=None,
        use_env_settings=True,
    )

    # Assert — top-level SSM values merged
    assert settings.ssm_top == "from_ssm_top"
    assert settings.foo == "ssm_overrides_foo"
    assert settings.bar == 42

    # Assert — nested SSM values merged into 'example' dict
    assert settings.example["nested_key"] == "from_ssm_nested"
    assert settings.example["test3"] == "ssm_overrides_test3"

    # Assert — external--ssm_prefix keys are removed
    assert "external--ssm_prefix" not in settings.settings
    assert "external--ssm_prefix" not in settings.settings.get("example", {})


def test_from_toml_external_ssm_only_filters_keys(tmp_path, monkeypatch):
    """Verify external--ssm_only filters SSM params to only listed keys.

    - When external--ssm_only is present, only those keys are kept from SSM.
    - When external--ssm_only is absent, all SSM keys are loaded.
    - The external--ssm_only key itself is removed from the result.
    """

    class FilteredSSMSettings(SettingsBase):
        wanted: str = None
        example: dict = None

    # Arrange
    (tmp_path / "settings.toml").write_text(
        """
[default]
"external--ssm_prefix" = "/app/top/"
"external--ssm_only" = ["wanted"]

[default.example]
"external--ssm_prefix" = "/app/nested/"
"""
    )

    def fake_get_ssm(cls, ssm_prefix, environment, aws_profile=None):
        if ssm_prefix == "/app/top/":
            return {"wanted": "yes", "unwanted": "no"}
        if ssm_prefix == "/app/nested/":
            return {"all_a": "a", "all_b": "b"}
        return {}

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", classmethod(fake_get_ssm))

    # Act
    settings = FilteredSSMSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var=None,
        use_env_settings=True,
    )

    # Assert — top level: only 'wanted' kept, 'unwanted' filtered out
    assert settings.wanted == "yes"
    assert "unwanted" not in settings.settings

    # Assert — nested: no ssm_only, so all keys loaded
    assert settings.example["all_a"] == "a"
    assert settings.example["all_b"] == "b"

    # Assert — control keys removed
    assert "external--ssm_only" not in settings.settings
    assert "external--ssm_prefix" not in settings.settings


def test_from_toml_external_env_prefix(tmp_path, monkeypatch):
    """Verify external--env_prefix loads env vars at the correct depth.

    - Top-level external--env_prefix merges matching env vars into the top level.
    - Nested external--env_prefix merges matching env vars into the nested dict.
    - The prefix is stripped from variable names before merging.
    - The external--env_prefix keys themselves are removed from the result.
    """

    class EnvPrefixSettings(SettingsBase):
        foo: str = None
        bar: int = None
        env_top: str = None
        example: dict = None

    # Arrange — set env vars that match both prefixes
    monkeypatch.setenv("MYAPP_env_top", "from_env_top")
    monkeypatch.setenv("MYAPP_foo", "env_overrides_foo")
    monkeypatch.setenv("NESTED_nested_key", "from_env_nested")
    monkeypatch.setenv("NESTED_test3", "env_overrides_test3")

    # Stub out SSM so it's not called
    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", lambda *a, **kw: {})

    (tmp_path / "settings.toml").write_text(
        """
[default]
foo = "original"
bar = 42

"external--env_prefix" = "MYAPP_"

[default.example]
test3 = "test3"
"external--env_prefix" = "NESTED_"
"""
    )

    # Act
    settings = EnvPrefixSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var=None,
        use_env_settings=True,
    )

    # Assert — top-level env values merged
    assert settings.env_top == "from_env_top"
    assert settings.foo == "env_overrides_foo"
    assert settings.bar == 42

    # Assert — nested env values merged into 'example' dict
    assert settings.example["nested_key"] == "from_env_nested"
    assert settings.example["test3"] == "env_overrides_test3"

    # Assert — external--env_prefix keys are removed
    assert "external--env_prefix" not in settings.settings
    assert "external--env_prefix" not in settings.settings.get("example", {})


def test_from_toml_external_env_only_filters_keys(tmp_path, monkeypatch):
    """Verify external--env_only filters env vars to only listed keys.

    - When external--env_only is present, only those keys are kept.
    - When external--env_only is absent, all matching env vars are loaded.
    - The external--env_only key itself is removed from the result.
    """

    class FilteredEnvSettings(SettingsBase):
        wanted: str = None
        example: dict = None

    # Arrange
    monkeypatch.setenv("TOP_wanted", "yes")
    monkeypatch.setenv("TOP_unwanted", "no")
    monkeypatch.setenv("NEST_all_a", "a")
    monkeypatch.setenv("NEST_all_b", "b")

    monkeypatch.setattr(SettingsBase, "_get_ssm_settings", lambda *a, **kw: {})

    (tmp_path / "settings.toml").write_text(
        """
[default]
"external--env_prefix" = "TOP_"
"external--env_only" = ["wanted"]

[default.example]
"external--env_prefix" = "NEST_"
"""
    )

    # Act
    settings = FilteredEnvSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var=None,
        use_env_settings=True,
    )

    # Assert — top level: only 'wanted' kept, 'unwanted' filtered out
    assert settings.wanted == "yes"
    assert "unwanted" not in settings.settings

    # Assert — nested: no env_only, so all keys loaded
    assert settings.example["all_a"] == "a"
    assert settings.example["all_b"] == "b"

    # Assert — control keys removed
    assert "external--env_only" not in settings.settings
    assert "external--env_prefix" not in settings.settings


@pytest.mark.externaldependencies
def test_ssm_integration_fetch_value(tmp_path, monkeypatch):
    """Arrange/Act/Assert: real SSM integration for a known key.

    This test assumes you have AWS Credentials configured in [default] with access. Most users have the mtz-web-dev profile as default.
    Sets ASPNETCORE_ENVIRONMENT to "Development" via monkeypatch.

    Requires AWS credentials and the parameter:
      Name: /at-app-development.mastecat.net/testing/testvalue
      Value: ValueFromSSM
    """

    class MySSMSettings(SettingsBase):
        testvalue: str | None = None

        # Allow Python 3.8 compat in some environments
        try:
            pass
        except Exception:
            testvalue = None

    # Arrange: write base config with the given prefix (as specified, includes trailing slash)
    (tmp_path / "settings.toml").write_text(
        """
[default]
ssm_prefix = "/at-app-development.mastecat.net/testing/"
"""
    )
    monkeypatch.setenv("ASPNETCORE_ENVIRONMENT", "Development")

    # Act
    settings = MySSMSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var="ASPNETCORE_ENVIRONMENT",
        use_env_settings=True,
    )

    # Assert
    # Prefer attribute if normalization in _get_ssm_settings produced short key
    value = getattr(settings, "testvalue", None)
    if value is None:
        # Fallbacks: raw settings dict may contain the short key or full path key
        value = settings.settings.get("testvalue") or settings.settings.get(
            "/at-app-development.mastecat.net/testing/testvalue"
        )

    assert value == "ValueFromSSM"


@pytest.mark.externaldependencies
def test_ssm_integration_fetch_value_env(tmp_path, monkeypatch):
    """Arrange/Act/Assert: real SSM integration for a known key.

    This test assumes you have AWS Credentials configured in [default] with access. Most users have the mtz-web-dev profile as default.

    Requires AWS credentials and the parameter:
      Name: /at-app-development.mastecat.net/testing/testvalue
      Value: ValueFromSSM
    """

    class MySSMSettings(SettingsBase):
        testvalue: str | None = None

        # Allow Python 3.8 compat in some environments
        try:
            pass
        except Exception:
            testvalue = None

    # Arrange: write base config with the given prefix (as specified, includes trailing slash)
    (tmp_path / "settings.toml").write_text(
        """
[default]
ssm_prefix = "/at-app-{environment}.mastecat.net/testing/"
"""
    )
    monkeypatch.setenv("ASPNETCORE_ENVIRONMENT", "Development")

    # Act
    settings = MySSMSettings.from_toml(
        toml_file=str(tmp_path / "settings.toml"),
        environment_var="ASPNETCORE_ENVIRONMENT",
        use_env_settings=True,
    )

    # Assert
    # Prefer attribute if normalization in _get_ssm_settings produced short key
    value = getattr(settings, "testvalue", None)
    if value is None:
        # Fallbacks: raw settings dict may contain the short key or full path key
        value = settings.settings.get("testvalue")

    assert value == "ValueFromSSM"
