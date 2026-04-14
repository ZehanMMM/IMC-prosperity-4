from __future__ import annotations

import argparse
import json
import time
from http import HTTPStatus
from http.server import HTTPServer
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from urllib.parse import urlparse

from btv2.dashboard_model import build_dashboard_model
from btv2.dashboard_model import list_visualizer_files


ASSET_DIR = Path(__file__).with_name("dashboard_assets")


class DashboardHTTPServer(HTTPServer):
    allow_reuse_address = True

    def __init__(self, *args, directory: Path, default_file: str, idle_seconds: int, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.directory = directory
        self.default_file = default_file
        self.idle_seconds = idle_seconds
        self.last_activity = time.monotonic()
        self.model_cache: dict[str, dict[str, Any]] = {}

    def reconfigure(self, directory: Path, default_file: str) -> None:
        resolved = directory.resolve()
        if not resolved.is_dir():
            raise ValueError(f"Dashboard directory does not exist: {resolved}")
        target = (resolved / default_file).resolve()
        if not str(target).startswith(str(resolved)):
            raise ValueError("Invalid default file path")
        if not target.exists():
            raise FileNotFoundError(f"Visualizer target not found: {target.name}")
        self.directory = resolved
        self.default_file = default_file
        self.model_cache.clear()


class DashboardHandler(SimpleHTTPRequestHandler):
    server: DashboardHTTPServer

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(ASSET_DIR), **kwargs)

    def do_GET(self) -> None:
        self.server.last_activity = time.monotonic()
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self._serve_asset("index.html", "text/html; charset=utf-8")
        if parsed.path == "/assets/app.js":
            return self._serve_asset("app.js", "text/javascript; charset=utf-8")
        if parsed.path == "/assets/styles.css":
            return self._serve_asset("styles.css", "text/css; charset=utf-8")
        if parsed.path == "/api/files":
            payload = {
                "files": list_visualizer_files(self.server.directory),
                "defaultFile": self.server.default_file,
            }
            return self._send_json(payload)
        if parsed.path == "/api/configure":
            query = parse_qs(parsed.query)
            directory = query.get("directory", [""])[0]
            default_file = query.get("defaultFile", [""])[0]
            try:
                self.server.reconfigure(Path(directory), default_file)
            except Exception as exc:  # pragma: no cover - surfaced in UI
                return self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return self._send_json({"ok": True, "defaultFile": self.server.default_file})
        if parsed.path == "/api/model":
            query = parse_qs(parsed.query)
            requested = query.get("file", [self.server.default_file])[0]
            try:
                payload = self._light_model(self._load_model(requested))
            except Exception as exc:  # pragma: no cover - surfaced in UI
                return self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return self._send_json(payload)
        if parsed.path == "/api/timestamp":
            query = parse_qs(parsed.query)
            requested = query.get("file", [self.server.default_file])[0]
            product = query.get("product", [""])[0]
            timestamp = int(query.get("ts", ["0"])[0])
            try:
                payload = self._timestamp_payload(self._load_model(requested), product, timestamp)
            except Exception as exc:  # pragma: no cover - surfaced in UI
                return self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return self._send_json(payload)
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _serve_asset(self, name: str, content_type: str) -> None:
        asset_path = ASSET_DIR / name
        body = asset_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _load_model(self, name: str) -> dict[str, Any]:
        if name in self.server.model_cache:
            return self.server.model_cache[name]

        target = (self.server.directory / name).resolve()
        if not str(target).startswith(str(self.server.directory.resolve())):
            raise ValueError("Invalid file path")
        if target.suffix not in {".json", ".log"}:
            raise ValueError("Only .json and .log files are supported")
        if not target.exists():
            raise FileNotFoundError(f"Visualizer target not found: {target.name}")

        model = build_dashboard_model(target)
        self.server.model_cache[name] = model
        return model

    def _light_model(self, model: dict[str, Any]) -> dict[str, Any]:
        per_product = {}
        for product, payload in model["perProduct"].items():
            per_product[product] = {
                key: value
                for key, value in payload.items()
                if key not in {"reconstructions"}
            }
        return {
            "meta": model["meta"],
            "artifactSources": model["artifactSources"],
            "assumptions": model["assumptions"],
            "catalog": model["catalog"],
            "perProduct": per_product,
        }

    def _timestamp_payload(self, model: dict[str, Any], product: str, timestamp: int) -> dict[str, Any]:
        product_data = model["perProduct"].get(product)
        if product_data is None:
            raise ValueError(f"Unknown product: {product}")

        book = next((row for row in product_data["book"] if row["ts"] == timestamp), None)
        pnl = next((row["value"] for row in product_data["pnl"] if row["ts"] == timestamp), None)
        position = next((row["value"] for row in product_data["position"] if row["ts"] == timestamp), None)
        orders = [row for row in product_data["submittedOrders"] if row["ts"] == timestamp]
        own_fills = [row for row in product_data["ownFills"] if row["ts"] == timestamp]
        raw_events = [row for row in product_data["marketEvents"] if row["ts"] == timestamp]
        residual = [row for row in product_data["residualEvents"] if row["ts"] == timestamp]
        return {
            "timestamp": timestamp,
            "product": product,
            "book": book,
            "pnl": pnl,
            "position": position,
            "orders": orders,
            "ownFills": own_fills,
            "rawMarketEvents": raw_events,
            "residualEvents": residual,
            "reconstruction": product_data["reconstructions"].get(str(timestamp), {}),
            "logs": model["logsByTimestamp"].get(str(timestamp)),
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="btv2-dashboard-server")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--default-file", type=str, required=True)
    parser.add_argument("--idle-seconds", type=int, default=1800)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    directory = args.directory.resolve()
    if not directory.is_dir():
        raise SystemExit(f"Dashboard directory does not exist: {directory}")

    server = DashboardHTTPServer(
        ("127.0.0.1", int(args.port)),
        DashboardHandler,
        directory=directory,
        default_file=args.default_file,
        idle_seconds=int(args.idle_seconds),
    )
    server.timeout = 1.0

    while True:
        server.handle_request()
        if time.monotonic() - server.last_activity > server.idle_seconds:
            break


if __name__ == "__main__":
    main()
