from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import quote
from urllib.parse import urlencode
from urllib.request import urlopen
import webbrowser

FIXED_DASHBOARD_PORT = 8765


def _preferred_file(output_file: Path) -> Path:
    json_sibling = output_file.with_suffix(".json")
    if json_sibling.exists():
        return json_sibling
    return output_file


def _wait_until_ready(port: int, attempts: int = 50) -> None:
    health_url = f"http://127.0.0.1:{port}/api/files"
    for _ in range(attempts):
        try:
            with urlopen(health_url, timeout=0.2) as response:
                if response.status == 200:
                    return
        except URLError:
            time.sleep(0.1)
    raise RuntimeError("Dashboard server did not start in time")


def _configure_existing_server(port: int, directory: Path, default_file: str) -> bool:
    query = urlencode(
        {
            "directory": str(directory.resolve()),
            "defaultFile": default_file,
        }
    )
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/configure?{query}", timeout=0.5) as response:
            return response.status == 200
    except URLError:
        return False


def open_visualizer(output_file: Path, _output_format: str) -> None:
    default_file = _preferred_file(output_file)
    port = FIXED_DASHBOARD_PORT
    if not _configure_existing_server(port, default_file.parent, default_file.name):
        args = [
            sys.executable,
            "-m",
            "btv2.dashboard_server",
            "--port",
            str(port),
            "--directory",
            str(default_file.parent),
            "--default-file",
            default_file.name,
        ]
        subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        _wait_until_ready(port)
    url = f"http://127.0.0.1:{port}/?file={quote(default_file.name)}"
    webbrowser.open(url)
