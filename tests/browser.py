"""Edge without a window, for the few rules that only the page scripts know. It uses the browser's own debugging connection,
so there is nothing to install, and it can't reach any other address than this PC."""
import json
import os
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from websockets.sync.client import ClientConnection, connect

EDGE = Path("Microsoft", "Edge", "Application", "msedge.exe")
QUIET = ("--headless", "--remote-debugging-port=0", "--no-first-run", "--disable-extensions", "--disable-sync",
         "--disable-background-networking",
         "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "--window-size=1200,900")
KEYS = {"Enter": 13, "Escape": 27, "Tab": 9, "ArrowDown": 40}
PATIENCE = 15  # seconds


def edge() -> Path | None:
    folders = (os.environ.get(name) for name in ("ProgramFiles(x86)", "ProgramFiles"))
    return next((folder / EDGE for folder in map(Path, filter(None, folders)) if (folder / EDGE).is_file()), None)


class Browser:
    def __init__(self, line: ClientConnection, address: str):
        self._line, self._address, self._number = line, address, 0

    def _tell(self, method: str, **values):
        self._number += 1
        self._line.send(json.dumps({"id": self._number, "method": method, "params": values}))
        while (reply := json.loads(self._line.recv(PATIENCE))).get("id") != self._number:
            pass  # news about something else
        assert "error" not in reply, reply
        return reply["result"]

    def js(self, code: str):
        """What this code gives, as the page sees it."""
        found = self._tell("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        assert "exceptionDetails" not in found, found
        return found["result"].get("value")

    def wait(self, code: str) -> None:
        """Until this is true."""
        end = time.monotonic() + PATIENCE
        while not self.js(code):
            assert time.monotonic() < end, f"never true: {code}"
            time.sleep(0.02)

    def open(self, path: str) -> None:
        self._tell("Page.navigate", url=self._address + path)
        self.wait(f"location.pathname === {json.dumps(path)} && document.readyState === 'complete'")

    def press(self, key: str) -> None:
        about = {"key": key, "code": key, "windowsVirtualKeyCode": KEYS[key]} | ({"text": "\r"} if key == "Enter" else {})
        self._tell("Input.dispatchKeyEvent", type="keyDown" if "text" in about else "rawKeyDown", **about)
        self._tell("Input.dispatchKeyEvent", type="keyUp", **about)

    def type(self, text: str) -> None:
        self._tell("Input.insertText", text=text)

    def click(self, css: str) -> None:
        x, y = self.js(f"""(() => {{ const one = document.querySelector({json.dumps(css)});
                           one.scrollIntoView({{ block: "center", behavior: "instant" }});
                           const box = one.getBoundingClientRect(); return [box.x + box.width / 2, box.y + box.height / 2]; }})()""")
        for kind in ("mousePressed", "mouseReleased"):
            self._tell("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def close(self) -> None:
        self._tell("Browser.close")


def _text(file: Path) -> str:
    """Empty while Edge is still writing it: the file is locked then."""
    try:
        return file.read_text()
    except OSError:
        return ""


@contextmanager
def browsing(program: Path, address: str) -> Iterator[Browser]:
    with tempfile.TemporaryDirectory(prefix="book-test-", ignore_cleanup_errors=True) as folder:
        process = subprocess.Popen([program, *QUIET, f"--user-data-dir={folder}", "about:blank"], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        try:
            port, end = Path(folder, "DevToolsActivePort"), time.monotonic() + PATIENCE
            while not _text(port).count("\n"):
                assert time.monotonic() < end, "Edge didn't start"
                time.sleep(0.02)
            with urllib.request.urlopen(f"http://127.0.0.1:{_text(port).split()[0]}/json/list", timeout=PATIENCE) as answer:
                page = next(one for one in json.load(answer) if one["type"] == "page")
            with connect(page["webSocketDebuggerUrl"], max_size=None) as line:
                browser = Browser(line, address)
                yield browser
                browser.close()
            process.wait(PATIENCE)
        finally:
            process.kill()
            process.wait(PATIENCE)
