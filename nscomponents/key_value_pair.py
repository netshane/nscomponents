from __future__ import annotations

import random
from typing import TYPE_CHECKING

from loguru import logger

from ._optional import require

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


class KeyValuePair:
    def __init__(self, app: str = "default"):
        self.data = {}
        self.app = app

    def get(self, key: str) -> str | None:
        raise NotImplementedError

    def clear(self, key: str) -> bool:
        raise NotImplementedError

    def set(self, key: str, value: str, expires: int = 30 * 24 * 60) -> str | None:
        raise NotImplementedError

    def set_concurrent(self, key: str, value: str, expires: int = 10 * 60) -> bool:
        raise NotImplementedError


"""
Create the KeyValuePair table with:

```sql
CREATE TABLE KeyValuePair
(
    [Key] VARCHAR(255) NOT NULL,
    [Value] VARCHAR(2000) NOT NULL,
    Expires DATETIME NOT NULL,
    LastUpdated DATETIME NOT NULL,
    CONSTRAINT PK_KeyValuePair PRIMARY KEY CLUSTERED ([Key])
)

CREATE INDEX IX_KeyValuePair_Expires ON KeyValuePair (Expires)
```


"""


class SqlKeyValuePair(KeyValuePair):
    def __init__(self, engine: Engine, app: str = "default"):
        # sqlalchemy is imported here so the plain KeyValuePair base class
        # doesn't need the 'sql' extra.
        self._text = require("sqlalchemy", "sql", "SqlKeyValuePair").text
        super().__init__(app)
        self.__engine = engine

    def __prob_remove_expired(self):
        random_number = random.randint(1, 100)
        if random_number < 5:
            self.remove_expired()

    def remove_expired(self):
        with self.__engine.connect() as connection:
            connection.execute(
                self._text("DELETE FROM KeyValuePair WHERE Expires < GETDATE()")
            )

    def __construct_key(self, key: str) -> str:
        return f"{self.app}##{key}"

    def get(self, key: str) -> str | None:
        self.__prob_remove_expired()

        with self.__engine.connect() as connection:
            result = connection.execute(
                self._text(
                    "SELECT [Value] FROM KeyValuePair WHERE [Key] = :key AND GETDATE() < Expires"
                ),
                {
                    "key": self.__construct_key(key),
                },
            )
            value = result.scalar()

            return value

    def create_only(self, key: str, value: str, expires: int = 10 * 60) -> bool:
        # for compatibility with prior versions
        logger.warning("This method is deprecated. Use set_concurrent instead.")
        return self.set_concurrent(key, value, expires)

    def set_once(self, key: str, value: str, expires: int = 10 * 60) -> bool:
        """Alias for set_concurrent.
        Will only set a value if it does not exist or is expired.  Otherwise returns False.
        """
        return self.set_concurrent(key, value, expires)

    def set_concurrent(self, key: str, value: str, expires: int = 10 * 60) -> bool:
        with self.__engine.connect() as connection:
            # HOLDLOCK protects against concurrent inserts
            result = connection.execute(
                self._text(
                    """
                MERGE KeyValuePair WITH (HOLDLOCK) AS target
                USING (SELECT :key AS [key], :value AS [value], DATEADD(SECOND, :expires, GETDATE()) AS expires) AS source
                ON (target.[Key] = source.[key])
                WHEN MATCHED AND GETDATE() > target.Expires THEN
                    UPDATE SET [Value] = source.[value], Expires = source.expires
                WHEN NOT MATCHED THEN
                    INSERT ([Key], [Value], Expires, LastUpdated) VALUES (source.[key], source.[value], source.expires, GETDATE())
                ;
                """
                ),
                {
                    "key": self.__construct_key(key),
                    "value": value,
                    "expires": expires,
                },
            )

            if result.rowcount == 0:
                return False
            else:
                return True

    # TODO - potential race condition here
    #    should add a "if_not_exists" qualifier
    def set(self, key: str, value: str, expires: int = 10 * 60) -> str | None:
        with self.__engine.connect() as connection:
            connection.execute(
                self._text(
                    """
                MERGE KeyValuePair AS target
                USING (SELECT :key AS [key], :value AS [value], DATEADD(SECOND, :expires, GETDATE()) AS expires) AS source
                ON (target.[Key] = source.[key])
                WHEN MATCHED THEN
                    UPDATE SET [Value] = source.[value], Expires = source.expires, LastUpdated = GETDATE()
                WHEN NOT MATCHED THEN
                    INSERT ([Key], [Value], Expires, LastUpdated) VALUES (source.[key], source.[value], source.expires, GETDATE());
                """
                ),
                {
                    "key": self.__construct_key(key),
                    "value": value,
                    "expires": expires,
                },
            )

        return value

    def clear(self, key: str) -> bool:
        with self.__engine.connect() as connection:
            result = connection.execute(
                self._text("DELETE FROM KeyValuePair WHERE [Key] = :key"),
                {
                    "key": self.__construct_key(key),
                },
            )

            if result.rowcount == 0:
                return False
            else:
                return True
