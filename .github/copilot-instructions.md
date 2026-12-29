# Copilot Instructions for NiimPrintX

## Project Overview
NiimPrintX is a Python library for interfacing with NiimBot label printers via Bluetooth. It provides both CLI and GUI interfaces for designing and printing labels.

## Requirements
- Python 3.12 or later
- Poetry for dependency management

## Setup for Testing

### 1. Install System Dependencies

Windows and macOS need nothing extra. On Linux, Qt needs a few libraries:
```bash
sudo apt-get install -y libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1
```

### 2. Install Python Dependencies

```bash
# Using pip
pip install -r requirements.txt

# Or using Poetry (recommended)
python -m venv venv
poetry install
```

**Note:** Both requirements files are generated from `poetry.lock` and work on every platform. `requirements-ci.txt` leaves out the PyInstaller packaging tools.

### 3. Running the Application

**GUI Application:**
```bash
python -m NiimPrintX.ui
```

**CLI Application:**
```bash
# Print command
python -m NiimPrintX.cli print -m d110 -d 3 -n 1 -r 90 -i path/to/image.png

# Info command
python -m NiimPrintX.cli info -m d110
```

## Testing Guidelines

### UI Testing (Headless Environment)

The GUI tests run without a screen. To start the GUI itself that way:

```bash
QT_QPA_PLATFORM=offscreen python -m NiimPrintX.ui
```

### Unit Tests

The tests use a fake Bluetooth client, so no printer is needed:

```bash
python -m pytest
```

### Linting

```bash
ruff check .
ruff format .
```

### Security Scanning

Use CodeQL for security analysis:
```bash
# CodeQL analysis is configured in GitHub Actions
# Check .github/workflows/python-app.yml
```

## Supported Printer Models
- D11
- D110
- B21
- B1
- B18

## Key Modules

### UI Components
- `NiimPrintX/ui/main_window.py` - Main window
- `NiimPrintX/ui/canvas.py` - The roll with the label being edited
- `NiimPrintX/ui/document.py` - Label data and `.niim` files, in millimetres
- `NiimPrintX/ui/render.py` - Drawing for the screen and the printer
- `NiimPrintX/ui/printer_service.py` - Runs the printer client in its own thread

### CLI Components
- `NiimPrintX/cli/__main__.py` - CLI entry point

### Printer Interface
- `NiimPrintX/nimmy/printer.py` - Printer communication

## CI/CD Integration

The project uses GitHub Actions with the following workflows:
- `python-app.yml` - Linting and testing
- `tag.yaml` - Release builds
- Build workflows for Linux, macOS, and Windows

See `.github/workflows/` for configuration details.
