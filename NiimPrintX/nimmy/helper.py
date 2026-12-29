import os

from rich.console import Console

# Check environment variable to determine ANSI color support
no_color = os.getenv("NO_COLOR") is not None

# Create console objects with or without color support
console = Console(color_system=None if no_color else "auto")
error_console = Console(color_system=None if no_color else "auto", stderr=True)

# Messages can contain device names or exception text, so markup stays disabled: rich would
# swallow or reject anything in square brackets.


def print_success(message):
    """Prints a message indicating success in green color."""
    console.print(str(message), style="bold green", markup=False)


def print_error(message):
    """Prints a message indicating an error in red color to stderr."""
    error_console.print(str(message), style="bold red", markup=False)


def print_info(message):
    """Prints an informational message in blue color."""
    console.print(str(message), style="bold blue", markup=False)
