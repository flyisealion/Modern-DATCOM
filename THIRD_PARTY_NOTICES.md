# Third-party software and data

The MIT license in this repository covers the original work of Modern DATCOM contributors. Third-party materials retain their upstream notices.

| Material | Location or use | Source and terms |
| --- | --- | --- |
| USAF Digital DATCOM, PDAS distribution | Unmodified Fortran, upstream readme, Windows/Linux input and reference output | [Download and file inventory](https://www.pdas.com/datcomdownload.html), [PDAS public-domain statement](https://www.pdas.com/legal.html) |
| Digital DATCOM input catalog and 1962 atmosphere data | Numeric arrays, field definitions and source annotations | Derived from the pinned upstream program. See the provenance in the corresponding JSON files. |
| Dimension guidance | Redrawn SVGs, field definitions and original figure identifiers | USAF Digital DATCOM Vol. I, AFFDL-TR-79-3032. [PDAS reference index](https://www.pdas.com/datcomrefs.html) |
| Cessna 172S and Boeing 747-100 | Educational models made for this GUI | Dimensions, modeling assumptions and references are listed in [sources_ja.txt](data/native_backend/aircraft/sources_ja.txt). |
| Python | Windows interpreter in the frozen build | [Python license and third-party notices](https://docs.python.org/3/license.html) |
| PySide6, Shiboken6, Qt | Dynamically loaded GUI libraries and plugins | [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html), [Qt open-source obligations](https://www.qt.io/development/open-source-lgpl-obligations) |
| XlsxWriter | Excel export, BSD-2-Clause | [Upstream license](https://github.com/jmcnamara/XlsxWriter/blob/main/LICENSE.txt) |
| PyInstaller | Packaging and bootloader | [License with bootloader exception](https://pyinstaller.org/en/stable/license.html) |
| MSYS2 UCRT64 GCC runtimes | Engine DLLs, enumerated in the generated engine manifest | libgfortran and libgcc use the [GCC Runtime Library Exception](https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html). libquadmath carries LGPL terms. libwinpthread carries its own notice. See the adjacent runtime notices. |

## Binary release preparation

The local build produces a directory for testing. Before publishing a binary release, inventory the actual DLLs and plugins, include their license texts and copyright notices, and provide the corresponding source for the exact LGPL-covered build under an applicable distribution option. Preserve the ability to replace the shared libraries. Retain the MSYS2 package versions and matching build sources for GCC runtime libraries. The source repository includes the build scripts and dependency versions. [Qt distribution guidance](https://www.qt.io/development/open-source-lgpl-obligations)

