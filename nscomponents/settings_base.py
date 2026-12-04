from inspect import signature
from typing import Any
from pydantic import BaseModel
from loguru import logger


class SettingsBase(BaseModel):
    settings: dict = {}
    environment: str | None = None

    @classmethod
    def from_kwargs(cls, **kwargs):
        # fetch the constructor's signature
        cls_fields = {field for field in signature(cls).parameters}

        # split the kwargs into native ones and new ones
        native_args, new_args = {}, {}
        for name, val in kwargs.items():
            if name in cls_fields:
                native_args[name] = val
            else:
                new_args[name] = val

        # use the native ones to create the class ...
        ret = cls(**native_args)
        ret.settings = kwargs

        return ret

    @classmethod
    def from_toml(
        cls,
        toml_file: str = "./settings.toml",
        environment_var: str = "ASPNETCORE_ENVIRONMENT",
        secrets_file: str = "./secrets.toml",
        local_file: str = "./settings.local.toml",
        force_env: str | None = None,
        default_env: str = "Development",
        use_env_settings: bool = True,
        extend_settings_file: str | None = None,
        aws_profile: str | None = None,
    ):
        """Load settings, merging sources in this order (later wins):

        settings.toml -> SSM -> secrets.toml -> extend file -> settings.local.toml
        -> ``external--env_prefix`` environment variables.

        ``aws_profile`` selects the AWS profile used for SSM lookups; when not
        given, an ``aws_profile`` setting is used, else the default credential
        chain.
        """
        import toml
        import os

        environment = default_env
        if environment_var:
            environment = os.getenv(environment_var, default_env)
        if force_env:
            environment = force_env

        def load_settings(filename):
            tomlsettings = {}
            if os.path.isfile(filename):
                tomlsettings = toml.load(filename)
                if use_env_settings:
                    default_settings = tomlsettings.get("default", {})
                    env_settings = tomlsettings.get(environment, {})
                    tomlsettings = deep_merge(default_settings, env_settings)
                # settings.update(tomlsettings)
            return tomlsettings

        def deep_merge(a: dict, b: dict) -> dict:
            result = a.copy()
            for key, value in b.items():
                if (
                    key in result
                    and isinstance(result[key], dict)
                    and isinstance(value, dict)
                ):
                    result[key] = deep_merge(result[key], value)
                else:
                    result[key] = value
            return result

        def _resolve_external_env(d: dict) -> dict:
            """Recursively walk a settings dict. When 'external--env_prefix'
            is found at any level, load environment variables with that prefix
            and deep-merge them into the settings at that depth.  The prefix
            is stripped from the variable name before merging.  If
            'external--env_only' is also present, only variables whose
            stripped name appears in that list are loaded."""
            result = d.copy()

            if "external--env_prefix" in result:
                env_prefix = result.pop("external--env_prefix")
                env_only = result.pop("external--env_only", None)
                env_data = {}
                for key, value in os.environ.items():
                    if key.startswith(env_prefix):
                        stripped_key = key[len(env_prefix) :]
                        if stripped_key:
                            env_data[stripped_key] = value
                if env_only is not None:
                    env_data = {k: v for k, v in env_data.items() if k in env_only}
                for key in env_data:
                    logger.debug(
                        "ENV setting applied: {} (prefix: {})", key, env_prefix
                    )
                result = deep_merge(result, env_data)

            for key, value in result.items():
                if isinstance(value, dict):
                    result[key] = _resolve_external_env(value)

            return result

        def _resolve_external_ssm(d: dict) -> dict:
            """Recursively walk a settings dict. When 'external--ssm_prefix'
            is found at any level, load SSM parameters from that prefix and
            deep-merge them into the settings at that depth."""
            result = d.copy()

            if "external--ssm_prefix" in result:
                ssm_prefix = result.pop("external--ssm_prefix")
                ssm_only = result.pop("external--ssm_only", None)
                ssm_data = cls._get_ssm_settings(
                    ssm_prefix,
                    environment,
                    aws_profile=profile,
                )
                if ssm_only is not None:
                    ssm_data = {k: v for k, v in ssm_data.items() if k in ssm_only}
                for key in ssm_data:
                    logger.debug(
                        "SSM setting applied: {} (prefix: {})", key, ssm_prefix
                    )
                result = deep_merge(result, ssm_data)

            for key, value in result.items():
                if isinstance(value, dict):
                    result[key] = _resolve_external_ssm(value)

            return result

        def _strip_external(d: dict) -> dict:
            """Copy of ``d`` without ``external--*`` keys at any depth."""
            return {
                k: _strip_external(v) if isinstance(v, dict) else v
                for k, v in d.items()
                if not k.startswith("external--")
            }

        base_settings = load_settings(filename=toml_file)
        secret_settings = load_settings(filename=secrets_file)
        local_settings = load_settings(filename=local_file)

        extend_settings = None
        if extend_settings_file:
            extend_settings = load_settings(filename=extend_settings_file)

        # Values from secrets/extend/local files, in their own precedence order
        overlay = secret_settings
        if extend_settings:
            overlay = deep_merge(overlay, extend_settings)
        overlay = deep_merge(overlay, local_settings)

        # Merge every file first so ssm/env prefix keys can be set in any file
        settings = deep_merge(base_settings, overlay)

        profile = aws_profile or settings.get("aws_profile")

        # Resolve external--ssm_prefix keys at any depth
        settings = _resolve_external_ssm(settings)

        # Load top-level ssm_prefix if provided
        if settings.get("ssm_prefix"):
            ssm_settings = cls._get_ssm_settings(
                settings["ssm_prefix"],
                environment,
                aws_profile=profile,
            )
            for key in ssm_settings:
                logger.debug(
                    "SSM setting applied: {} (prefix: {})",
                    key,
                    settings["ssm_prefix"],
                )
            settings = deep_merge(settings, ssm_settings)

        # secrets/extend/local files win over SSM
        settings = deep_merge(settings, _strip_external(overlay))

        # Resolve external--env_prefix keys at any depth (env vars win over all)
        settings = _resolve_external_env(settings)

        return cls.from_kwargs(**settings)

    @classmethod
    def _get_ssm_settings(
        cls,
        ssm_prefix: str,
        environment: str,
        aws_profile: str | None = None,
    ) -> dict[str, Any]:
        from ._optional import require

        boto3 = require("boto3", "aws", "SettingsBase SSM support (ssm_prefix)")

        # SSM paths use the lowercased environment name (no alias mapping)
        normalized_env = (environment or "").strip().lower()

        ssm_client = (
            boto3.Session(profile_name=aws_profile).client("ssm")
            if aws_profile
            else boto3.client("ssm")
        )

        base_path = ssm_prefix.replace("{environment}", normalized_env)

        paginator = ssm_client.get_paginator("get_parameters_by_path")
        page_iterator = paginator.paginate(
            Path=base_path,
            Recursive=False,
            WithDecryption=True,
        )
        ssm_settings = {}
        for page in page_iterator:
            for param in page["Parameters"]:
                key = param["Name"].replace(base_path, "")
                if key.startswith("/"):
                    key = key[1:]
                ssm_settings[key] = param["Value"]
        return ssm_settings
