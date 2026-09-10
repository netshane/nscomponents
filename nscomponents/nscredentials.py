import keyring


def get_password(application, user) -> str:
    passwd = keyring.get_password(application, user)
    if passwd is None:
        raise RuntimeError(
            f"Credentials for {application}:{user} not in keyring.  Cannot run script.  Please configure."
        )

    return passwd
