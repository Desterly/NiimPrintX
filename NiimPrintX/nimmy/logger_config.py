import sys

from loguru import logger

LOG_FORMAT = "<blue>{time}</blue> | <level>{level}</level> | {message}"
LOG_FILE = "nimmy.log"


# | Level name | Severity value | Logger method     |
# ---------------------------------------------------
# | TRACE      | 5              | logger.trace()    |
# | DEBUG      | 10             | logger.debug()    |
# | INFO       | 20             | logger.info()     |
# | SUCCESS    | 25             | logger.success()  |
# | WARNING    | 30             | logger.warning()  |
# | ERROR      | 40             | logger.error()    |
# | CRITICAL   | 50             | logger.critical() |
# ---------------------------------------------------
def setup_logger(verbose: int = 0):
    """Log warnings to stderr; with -v, -vv or -vvv log more and also write a log file."""
    levels = {0: "WARNING", 1: "INFO", 2: "DEBUG"}
    level = levels.get(verbose, "TRACE")

    logger.remove()
    logger.add(sys.stderr, format=LOG_FORMAT, level=level)
    if verbose:
        logger.add(LOG_FILE, rotation="100 MB", compression="zip", level=level)


def get_logger():
    return logger
