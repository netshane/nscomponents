import sys
from loguru import logger
import os


def progress(msg: str, finish: bool = False):
    print("\r", end="")
    if finish:
        print(msg)
    else:
        print(msg, end="")


def init_logging(
    application: str,
    level: str = "INFO",
    display_extra: bool = False,
    default_console: bool = False,
    **kwargs,
):
    logger.remove()
    if default_console:
        logger.add(sys.stdout, level=level)
        pass
    else:
        if display_extra:
            logger.add(
                sys.stdout,
                colorize=True,
                format="<green>{time:HH:mm:ss}</green> :: <level>{message}</level> {extra}",
                level=level,
            )
        else:
            logger.add(
                sys.stdout,
                colorize=True,
                format="<green>{time:HH:mm:ss}</green> :: <level>{message}</level>",
                level=level,
            )

    setattr(logger, "progress", progress)


def init_file_logging(
    application: str,
    level: str = "INFO",
    public_folder: bool = True,
    rotation: str = "1 day",
    retention: str = "7 days",
    folder: str | None = None,
    **kwargs,
):
    # TODO - deal with a default location for linux
    if public_folder and folder is None:
        folder = f"c:\\users\\public\\Logs\\{application}"

        if not os.path.exists("c:\\users\\public\\Logs"):
            os.mkdir("c:\\users\\public\\Logs")
        if not os.path.exists(folder):
            os.mkdir(folder)
    else:
        if folder is None:
            folder = "logs"
        if not os.path.exists(folder):
            os.mkdir(folder)

    logger.add(
        folder + "/{time:YYYY-MM-DD}.log",
        rotation=rotation,
        retention=retention,
        level=level,
        format="{time:YYYY-MM-DD HH:mm:ss} :: {level} :: {message}",
    )
