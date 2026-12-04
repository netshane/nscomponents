# nscomponents

Commonly used components.  Regularly used tools and simple abstrations.
Core components (always installed):
1. SettingsBase - consistently load settings from TOML files
2. nslogging - standard logging setup
3. nscredentials - read passwords from the system keyring

Other components are optional extras (see below).

## Installation
install using pip with command:
```sh
uv add git+https://github.com/netshane/nscomponents
```

or upgrade it
```sh
uv add git+https://github.com/netshane/nscomponents -U
```

### Optional components
Heavier dependencies ship as extras, so only install what you use:

| Extra     | Enables                                   | Installs             |
|-----------|-------------------------------------------|----------------------|
| `aws`     | SSM Parameter Store support in `SettingsBase` | `boto3`          |
| `twilio`  | `TwilioNotifier`                          | `twilio`             |
| `msgraph` | `EmailerMsGraph`                          | `msal`, `requests`   |
| `slack`   | `SlackNotifier`                           | `requests`           |
| `sql`     | `KeyValuePair`, `SqlKeyValuePair`         | `sqlalchemy`         |
| `all`     | everything above                          |                      |

```sh
uv add "nscomponents[twilio] @ git+https://github.com/netshane/nscomponents"
uv add "nscomponents[aws,slack] @ git+https://github.com/netshane/nscomponents"
uv add "nscomponents[all] @ git+https://github.com/netshane/nscomponents"
```

Optional components can be imported from the package root (`from nscomponents import TwilioNotifier`); they are loaded only on first use. Using one without its extra raises an `ImportError` that names the extra to install.

> **Upgrading from 0.4.x:** `boto3`, `twilio`, `msal`, and `sqlalchemy` are no longer installed by default. Add the matching extras (or `[all]`) to keep the previous behavior.
>
> `EmailerMsGraph` now uses the `client_id` you pass (it was previously overridden by a hard-coded ID) and takes an `authority` argument (default `https://login.microsoftonline.com/organizations`). Pass `authority="https://login.microsoftonline.com/<your-tenant>"` if you need a specific tenant. Python 3.10+ is now required.

## Usage

### SettingsBase

## Using settings
(Settings are merged in this order, later wins: settings.toml, SSM, secrets.toml, settings.local.toml, then `external--env_prefix` environment variables)
The Settings object will be a pydantic object with associated functions.

```py
from nscomponents import SettingsBase

class Settings(SettingsBase):
    cred: str = None
    flag: bool = False
    other: dict = None
    optional: Optional[str] = None

settings = Settings.from_toml(force_env="Production")
```

## Configuring SSM
SSM support requires the `aws` extra (`nscomponents[aws]`).

in settings.toml set SSM prefix to something like
```toml
ssm_prefix = "/at-app-{environment}.mastecat.net/myapp/appsettings" 
```

{environment} will be replaced with the environment based on how you loaded toml or the ASPNETCORE_ENVIRONMENT variable.  It is lowercased but otherwise used as is (no alias mapping), so `Development` becomes `development` and `prd` stays `prd`.

Then any keys in SSM with that prefix will be loaded into settings.  It is not recursive.

SSM uses your default aws profile unless you pass `aws_profile=` to `from_toml()` or set an `aws_profile` setting.


## Using credentials
```py
from nscomponents import nscredentials as creds

creds.get_password(application, user)
```
