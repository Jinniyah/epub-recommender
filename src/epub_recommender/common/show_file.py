"""Shows a file or folder in Windows Explorer, selected. Never opens it."""
from __future__ import annotations

import ctypes
from pathlib import Path


def select(path: Path) -> None:
    """Asks Windows itself, so there is no command line, and names with commas, quotes or ! are safe. OSError if it can't."""
    shell, ole = ctypes.OleDLL("shell32"), ctypes.OleDLL("ole32")  # these raise OSError when Windows reports a failure
    ole.CoInitialize(None)
    try:
        item = ctypes.c_void_p()
        shell.SHParseDisplayName(ctypes.c_wchar_p(str(path)), None, ctypes.byref(item), 0, None)
        try:
            shell.SHOpenFolderAndSelectItems(item, 0, None, 0)
        finally:
            ole.CoTaskMemFree(item)
    finally:
        ole.CoUninitialize()
