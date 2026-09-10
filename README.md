# nscomponents

Commonly used components.  Regularly used tools and simple abstrations.
This consists of 3 primary components:
1. SettingsBase - consistently load settings from TOML files
2. nslogging - standard logging setup

## Installation
install using pip with command:
```sh
uv add git+https://github.com/netshane/nscomponents#egg=nscomponents
```

or upgrade it
```sh
uv add git+https://github.com/netshane/nscomponents#egg=nscomponents -U
```

## Usage

### SettingsBase

## Using settings
(Settings can come from up to four files in order of precedence: settings.toml, SSM, secrets.toml, and settings.local.toml)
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
in settings.toml set SSM prefix to something like
```toml
ssm_prefix = "/at-app-{environment}.mastecat.net/myapp/appsettings" 
```

{environment} will be replaced with the environment based on how you loaded toml or ASPNET_ENVIRONMENT variable.  It will be .lower()'ed. and normalized to the following allowed values (development, staging, production)

Then any keys in SSM with that prefix will be loaded into settings.  It is not recursive.

SSM uses your default aws profile unless you specify the profile in the arguments.


## Using credentials
```py
from nscomponents import nscredentials as creds

creds.get_password(application, user)
```
