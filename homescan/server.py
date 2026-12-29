"""Serves the dashboard on this computer. Run `python -m homescan.server` and open the address it prints."""

import argparse
import http.server
import json
import logging
import threading
import uuid

import requests

from birches.building import Building
from homescan import scan, sources

_MAX_REQUEST_BYTES = 200_000
_MAX_OPENINGS_PER_ZONE = 400
_MAX_JOBS_KEPT = 50

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _parse_request(body: bytes) -> dict:
    """Checks the values entered in the form."""
    values = json.loads(body)
    address = str(values.get("address") or "").strip()
    if not 5 <= len(address) <= 200:
        raise ValueError("Enter a street address with town and state.")
    known = Building.from_dict({"zones": []} | values.get("building", {}))
    if known.year_built is not None and not 1600 <= known.year_built <= 2100:
        raise ValueError("The year built must be between 1600 and 2100.")
    loss = values.get("meter")
    if loss is not None and not 50 <= float(loss) <= 10_000:
        raise ValueError("The heat loss must be between 50 and 10,000 Btu/h per °F.")
    for zone in known.zones:
        if zone.stories is not None and not 1 <= zone.stories <= 5:
            raise ValueError("The number of stories must be between 1 and 5.")
        if len(zone.openings) > _MAX_OPENINGS_PER_ZONE:
            raise ValueError("There are too many windows.")
    overhang = values.get("overhang")
    if overhang is not None and not 0 <= float(overhang) <= 4:
        raise ValueError("The overhang of the roof must be between 0 and 4 ft.")
    return {
        "overhang": None if overhang is None else float(overhang),
        "address": address,
        "known": known,
        "metered_loss": None if loss is None else float(loss),
    }


def _run_job(job: dict, request: dict) -> None:
    def report(message):
        job["status"] = message

    try:
        job["result"] = scan.scan(**request, report=report)
    except sources.ScanError as error:
        job["error"] = str(error)
    except (requests.RequestException, OSError):
        logging.exception("A download failed")
        job["error"] = "A public data service did not answer. Please try again in a minute."
    except Exception:
        logging.exception("The scan failed")
        job["error"] = "Something went wrong with this address. The details are in the terminal."


class _Handler(http.server.BaseHTTPRequestHandler):
    def _is_local(self) -> bool:
        """Rejects requests that other web sites send through the browser."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("localhost", "127.0.0.1")

    def _send(self, status: int, content: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, status: int, value) -> None:
        self._send(status, json.dumps(value).encode(), "application/json")

    def do_GET(self):  # noqa: N802
        """Sends the page or the progress of a scan."""
        if not self._is_local():
            self._send_json(403, {"error": "Only this computer may use the dashboard."})
        elif self.path == "/":
            self._send(200, scan.build_page().encode(), "text/html; charset=utf-8")
        elif self.path.startswith("/api/scan/") and self.path.rsplit("/", 1)[-1] in _jobs:
            self._send_json(200, _jobs[self.path.rsplit("/", 1)[-1]])
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self):  # noqa: N802
        """Starts a scan."""
        is_json = (self.headers.get("Content-Type") or "").startswith("application/json")
        length = int(self.headers.get("Content-Length") or 0)
        if not self._is_local() or not is_json or self.path != "/api/scan" or length > _MAX_REQUEST_BYTES:
            self._send_json(400, {"error": "Bad request."})
            return
        try:
            request = _parse_request(self.rfile.read(length))
        except (ValueError, TypeError, AttributeError, KeyError) as error:
            message = str(error) if type(error) is ValueError else "Check the values in the form."
            self._send_json(400, {"error": message})
            return
        key, job = uuid.uuid4().hex, {"status": "Starting"}
        with _jobs_lock:
            while len(_jobs) >= _MAX_JOBS_KEPT:
                _jobs.pop(next(iter(_jobs)))
            _jobs[key] = job
        threading.Thread(target=_run_job, args=(job, request), daemon=True).start()
        self._send_json(202, {"id": key})

    def log_message(self, *_):
        """Keeps addresses out of the terminal."""


def create_server(port: int) -> http.server.ThreadingHTTPServer:
    """Creates a server that only this computer can reach.

    Args:
        port (int): Port to listen on.

    Returns:
        http.server.ThreadingHTTPServer: The server, which has not started yet.
    """
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)


def main() -> None:
    """Runs the dashboard until it is interrupted."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8220)
    server = create_server(parser.parse_args().port)
    print(f"Open http://localhost:{server.server_port} in a browser. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
