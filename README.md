<h1 align="center">NiimPrintX</h1>
<p align="center">
<a href="https://github.com/Desterly/NiimPrintX/releases"><img src="https://img.shields.io/github/release/Desterly/NiimPrintX.svg?style=for-the-badge" alt="Latest Release"></a>
<a href="https://github.com/Desterly/NiimPrintX/actions/workflows/tag.yaml"><img alt="Release build status" src="https://img.shields.io/github/actions/workflow/status/Desterly/NiimPrintX/tag.yaml?style=for-the-badge"></a>
<a href="https://github.com/Desterly/NiimPrintX/commits/main/"><img alt="Commits since latest release" src="https://img.shields.io/github/commits-since/Desterly/NiimPrintX/latest?style=for-the-badge"></a>
</p>

Design labels and print them on NiimBot label printers over Bluetooth, from Windows, macOS or Linux. There is a desktop
app and a command line version, and neither needs an account or the phone app.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/main-window-dark.png">
  <img alt="The main window with a label being edited, the print settings and recently printed labels" src="docs/assets/main-window-light.png" width="760">
</picture>

## Features
* **What you see is what prints:** the label is drawn dot for dot at the resolution of the printer, with the area that
  prints reliably marked.
* **Text, icons and pictures:** any installed font, more than 170 built-in icons, and your own images.
* **Several labels in one file**, printed one by one or all at once.
* **Labels for cutting:** spread words over equal pieces, with lines on screen that show where to cut.
* **Print again:** the last labels you printed are one click away.
* **Remembers your setup:** printer, label size, font, print position and the label you were working on.
* **Light and dark appearance**, or whichever your system uses.

## Supported printers

| Model | App | Command line |
|---|---|---|
| D11, D110, D11_H, B18 | Yes | Yes |
| D101 | Yes | No |
| B1, B21 | No | Yes |

Printing was tested on a D11. The other models have not been tested with this version, so reports are welcome.

## Install

### Download
Get the latest version from the [releases page](https://github.com/Desterly/NiimPrintX/releases). It includes everything it needs.

| System | App | Command line |
|---|---|---|
| Windows 10 or 11 | `NiimPrintX-App-…-Windows-X64.zip` | `NiimPrintX-CLI-…-Windows-X64.zip` |
| macOS 14 or later, Apple Silicon | `NiimPrintX-Installer-…-arm64.dmg` | `NiimPrintX-CLI-…-arm64.tar.gz` |
| macOS 14 or later, Intel | `NiimPrintX-App-…-x86_64.tar.gz` | `NiimPrintX-CLI-…-x86_64.tar.gz` |
| Linux, Ubuntu 24.04 or newer | `NiimPrintX-App-…-Linux-x86_64.tar.gz` | `NiimPrintX-CLI-…-Linux-x86_64.tar.gz` |

The downloads are not code-signed, so Windows and macOS show a warning the first time you open them.

### From source
You need Python 3.12 to 3.14. On Linux, glibc 2.34 or later is required (2.39 on
ARM).

```shell
git clone https://github.com/Desterly/NiimPrintX.git
cd NiimPrintX
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m NiimPrintX.ui
```

On macOS and Linux, activate with `source .venv/bin/activate` instead.

## Using the app
1. Turn the printer on and close the Niimbot app on your phone, which can keep the connection to itself.
2. Choose your printer and label size, then click **Connect**.
3. Click the text to change it, and press **Print label**.

* **Editing:** drag things to move them, or drag their corner to resize them. **Fit** makes the selected text or picture as
  large as the safe area allows.
* **More labels:** the plus button adds a copy of the label next to it on the roll.
* **Print again:** click a label to open it, or its printer symbol to print it.
* **Appearance:** the button next to the settings switches between light, dark and your system's choice.
* **Prints land off center?** Go to **Settings > Print position**, print the test label and enter the correction.

### Several pieces from one label

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cutting-dark.png">
  <img alt="The words #21, #22 and #23 centered in three equal parts, with dashed cut lines between them" src="docs/assets/cutting-light.png" width="760">
</picture>

Type `#21 #22 #23` and press **Justify for cutting** to center each part in an equal piece of the label. The dashed lines
show where to cut and are not printed. To keep words such as `Bin 1` together, separate the parts with a tab or two spaces.

Without cutting, **Justify** spreads the words from edge to edge.

### Shortcuts

| Keys | |
|---|---|
| Arrow keys, with Shift | Move the selection by one dot, or by eight |
| Ctrl+D, Delete | Duplicate, remove |
| Ctrl+Z, Ctrl+Y | Undo, redo |
| Ctrl+B, Ctrl+I, Ctrl+U | Bold, italic, underline |
| Ctrl+J, Ctrl+Shift+J | Justify, justify for cutting |
| Page Up, Page Down | Previous, next label |
| Ctrl+P | Print |

### Files
Labels are saved as `.niim` files. Files from earlier versions still open; check the text size before you print them.

### If something goes wrong
Start the app with `-vv` to see what is sent to the printer and what comes back:

```shell
python -m NiimPrintX.ui -vv
```

## Command-Line Interface (CLI)
Prints image files and reads information from the printer. The downloadable version is called `niimprintx`; from source,
use `python -m NiimPrintX.cli`.

### General CLI Usage
```shell
Usage: python -m NiimPrintX.cli [OPTIONS] COMMAND [ARGS]...

Options:
  -v, --verbose  Log more and write nimmy.log; repeat for more detail (-vv,
                 -vvv)
  -h, --help     Show this message and exit.

Commands:
  info
  print
```
### Print Command
```shell
Usage: python -m NiimPrintX.cli print [OPTIONS]

Options:
  -m, --model [b1|b18|b21|d11|d11_h|d110]
                                  Niimbot printer model  [default: d110]
  -d, --density INTEGER RANGE     Print density  [default: 3; 1<=x<=5]
  -n, --quantity INTEGER RANGE    Print quantity  [default: 1; 1<=x<=65535]
  -r, --rotate [0|90|180|270]     Image rotation (clockwise)  [default: 0]
  --vo INTEGER                    Vertical offset in pixels  [default: 0]
  --ho INTEGER                    Horizontal offset in pixels  [default: 0]
  -i, --image FILE                Image path  [required]
  -h, --help                      Show this message and exit.
```
**Example:**

```shell
python -m NiimPrintX.cli print -m d110 -d 3 -n 1 -r 90 -i path/to/image.png
```

Images are printed at their own size: 8 pixels per millimetre, or 12 on the D11_H. The D11 and D110 print at most 96
pixels across, the D11_H 144.

### Info Command

```shell
Usage: python -m NiimPrintX.cli info [OPTIONS]

Options:
  -m, --model [b1|b18|b21|d11|d11_h|d110]
                                  Niimbot printer model  [default: d110]
  -h, --help                      Show this message and exit.
```

**Example:**

```shell
python -m NiimPrintX.cli info -m d110
```

The CLI exits with status 1 and prints the reason when a command fails.

## Development
The tests use a fake Bluetooth client, so no printer is needed:

```shell
pip install -r requirements-dev.txt
python -m pytest
ruff check .
```

The dependencies are listed in `pyproject.toml`. The first lines of `requirements.txt` and `requirements-dev.txt` show the
command that updates the exact versions; it needs [uv](https://docs.astral.sh/uv/).

## Contributing
Contributions are welcome! Please fork the repository and submit a pull request with your improvements.

## Credits
NiimPrintX was created by [labbots](https://github.com/labbots/NiimPrintX); this version continues that work. The printer
protocol was checked against [niimbluelib](https://github.com/MultiMote/niimbluelib).

* Icons made by [Dave Gandy](https://www.flaticon.com/authors/dave-gandy) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [Pixel perfect](https://www.flaticon.com/authors/pixel-perfect) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [Freepik](https://www.freepik.com) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [rddrt](https://www.flaticon.com/authors/rddrt) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [Icongeek26](https://www.flaticon.com/authors/icongeek26) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [SyafriStudio](https://www.flaticon.com/authors/syafristudio) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [Wahyu Adam](https://www.flaticon.com/authors/wahyu-adam) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [meaicon](https://www.flaticon.com/authors/meaicon) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [IconKanan](https://www.flaticon.com/authors/iconkanan) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [kornkun](https://www.flaticon.com/authors/kornkun) from [www.flaticon.com](https://www.flaticon.com/)
* Icons made by [Rifaldi Ridha Aisy](https://www.flaticon.com/authors/rifaldi-ridha-aisy) from [www.flaticon.com](https://www.flaticon.com/)
