class BLEException(Exception):
    pass


class PrinterException(Exception):
    pass


class ResponseTimeout(PrinterException):
    """The printer did not answer a command in time."""


class CommandNotSupported(PrinterException):
    """The printer does not implement the requested command."""
