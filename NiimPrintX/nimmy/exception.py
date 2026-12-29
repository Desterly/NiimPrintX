class BLEException(Exception):
    pass


class PrinterException(Exception):
    pass


class CommandNotSupported(PrinterException):
    """The printer does not implement the requested command."""
