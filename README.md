# nscomponents

Commonly used components.  Regularly used tools and simple abstrations.
Core components (always installed):
1. SettingsBase - consistently load settings from TOML files
2. nslogging - standard logging setup
3. nscredentials - read passwords from the system keyring
4. SmtpNotifier - send email over SMTP with TLS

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
| `ses`     | `SesNotifier`                             | `boto3`              |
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

> **Upgrading from 0.5.x:** `EmailerMsGraph.notify` now accepts `;`-separated recipients and raises `RuntimeError` when there is no recipient. It gets a current token before each send, and returns `False` (with a log) on network errors.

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


## Sending email via Microsoft Graph
Requires the `msgraph` extra. Sign in with an account password, adding `client_secret=` for a confidential client application

```py
from nscomponents import EmailerMsGraph

emailer = EmailerMsGraph(client_id, account_name, account_password, to="one@example.com")
emailer.notify("Subject", "Body")
```

or with a refresh token

```py
from nscomponents import EmailerMsGraph, MsalRefreshTokenAuth

auth = MsalRefreshTokenAuth(
    client_id,
    refresh_token,
    name="alerts",
    update_refresh_token=save_token,  # called as save_token(refresh_token, name, client_id)
)
emailer = EmailerMsGraph(client_id, refresh_token_auth=auth)
```

`notify` returns `False` if login or sending fails.

## Sending email via SMTP
`SmtpNotifier` sends email through AWS SES or any other SMTP provider that supports TLS.
Its `notify` method has the same signature as `EmailerMsGraph.notify`.

```py
from nscomponents import SmtpNotifier

notifier = SmtpNotifier(
    host="email-smtp.us-east-1.amazonaws.com",
    from_address="alerts@example.com",
    username=smtp_username,
    password=smtp_password,
    to="one@example.com;two@example.com",  # default recipients
)
notifier.notify("Subject", "<b>Body</b>", is_html=True)
```

- `security` is `"starttls"` (default, port 587) or `"ssl"` (implicit TLS, port 465).  Unencrypted SMTP is not supported.
- `port`, `ssl_context` (private CA or client certificate) and `timeout` (30 seconds) are optional.
- `notify` returns `False` on SMTP, TLS or network errors, and `True` with a logged warning if only some recipients are rejected.
- SES requires SMTP credentials (not IAM access keys) and a verified sender identity in the same region as the host.

To build the notifier from settings, put the configuration in settings.toml
```toml
[default.smtp]
host = "email-smtp.us-east-1.amazonaws.com"
from_address = "alerts@example.com"
to = "one@example.com"
```

and the credentials in secrets.toml (or SSM), never in settings.toml
```toml
[default.smtp]
username = "..."
password = "..."
```

```py
from nscomponents import SettingsBase, SmtpNotifier

class Settings(SettingsBase):
    smtp: dict

notifier = SmtpNotifier(**Settings.from_toml().smtp)
```

The password can also come from the keyring
```py
from nscomponents import nscredentials as creds

smtp = Settings.from_toml().smtp  # with username but no password
notifier = SmtpNotifier(**smtp, password=creds.get_password("myapp", smtp["username"]))
```

## Sending email via the Amazon SES API
Requires the `ses` extra (`nscomponents[ses]`).

`SesNotifier` sends email through the SES v2 API, using AWS credentials instead of SMTP credentials.
Its `notify` method has the same signature as `SmtpNotifier.notify`.

```py
from nscomponents import SesNotifier

notifier = SesNotifier(
    from_address="alerts@example.com",
    region_name="us-east-1",
    to="one@example.com;two@example.com",  # default recipients
)
notifier.notify("Subject", "<b>Body</b>", is_html=True)
```

- With no profile or keys, boto3's default credential chain is used (environment, shared config, IAM role).
- Otherwise pass `aws_profile`, or `aws_access_key_id` and `aws_secret_access_key` (with `aws_session_token` if temporary).  Keep keys in secrets.toml or SSM.
- `region_name` falls back to the boto3 configuration, and `timeout` defaults to 30 seconds.
- `from_address` must be a verified SES identity, and the caller needs the `ses:SendEmail` IAM permission.
- Each send makes a single attempt.  `notify` returns `False` on AWS errors, including missing credentials.
- SES accepts at most 50 recipients per message.

## Overriding recipients in development
`SmtpNotifier`, `EmailerMsGraph` and `SesNotifier` accept `dev_override`.  When set, all mail goes to
that address (or `;`-separated addresses) instead of the intended recipients, which are logged at INFO level.
The notifiers do not check the environment, so turn it on through configuration, in settings.local.toml
or an environment section of settings.toml

```toml
[Development.smtp]
dev_override = "me@example.com"
```

## Using credentials
```py
from nscomponents import nscredentials as creds

creds.get_password(application, user)
```
