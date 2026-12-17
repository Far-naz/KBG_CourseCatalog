"""Local data app: the course board plus a page for fetching catalogues.

    python -m app.server              # then open http://localhost:8000/data.html
    python -m app.server --port 8080 --no-browser

It serves the app/ folder and a small API that runs the scraper on this
computer (a web page cannot read the CBS catalogue directly). It listens on
127.0.0.1 only, so nothing outside this computer can reach it. Stop it with
Ctrl+C.

API (JSON):
    GET    /api/volumes                    years, newest first
    GET    /api/boards?volume=2025/2026     study boards of a year
    POST   /api/fetch                       {volume, board}: download a study board -> job
    GET    /api/jobs/<id>                   progress and result of a job
    GET    /api/catalogues                  saved catalogues
    POST   /api/catalogues                  {volume, board:{code,name}, programmes, disciplines,
                                             name, follow_prereqs}: save a catalogue -> job
    POST   /api/catalogues/<id>/refresh     download a catalogue again -> job
    DELETE /api/catalogues/<id>             delete a catalogue
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import traceback
import uuid
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from scraper import catalogues as cat
from scraper.cbs_catalog import STUDY_BOARD_RE, VOLUME_RE, Client, list_study_boards, list_volumes

APP_DIR = Path(__file__).resolve().parent
DELAY = 1.5   # seconds between requests to CBS

_jobs: dict[str, dict] = {}
_job_lock = threading.Lock()      # one CBS job at a time, to stay polite to the site
_cache: dict[str, object] = {}


def _cached(key: str, fn):
    if key not in _cache:
        _cache[key] = fn()
    return _cache[key]


def _start_job(kind: str, work) -> str | None:
    """Run work(progress) in a thread; returns the job id, or None if one is running."""
    if not _job_lock.acquire(blocking=False):
        return None
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "kind": kind, "status": "running", "done": 0, "total": 0,
           "message": "Starting…", "result": None, "error": None, "started": time.time()}
    _jobs[jid] = job

    def progress(done, total, code, title):
        job["done"], job["total"] = done, total
        job["message"] = f"{code}  {title}".strip() if code else f"Fetching {total} {title}…"

    def run():
        try:
            job["result"] = work(progress)
            job["status"] = "done"
            job["message"] = "Done"
        except Exception as exc:   # reported to the page
            job["status"] = "error"
            job["error"] = str(exc) or exc.__class__.__name__
            traceback.print_exc()
        finally:
            _job_lock.release()

    threading.Thread(target=run, daemon=True).start()
    return jid


class Handler(SimpleHTTPRequestHandler):
    server_version = "KBGDataApp/1"

    # ---- helpers
    def _json(self, data, status=HTTPStatus.OK):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message, status=HTTPStatus.BAD_REQUEST):
        self._json({"error": message}, status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 100_000:
            raise ValueError("Request too large")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data

    def _same_origin(self) -> bool:
        """Refuse API writes from other web sites (the browser sends Origin on cross-site POSTs)."""
        origin = self.headers.get("Origin")
        return origin is None or urlparse(origin).netloc == self.headers.get("Host")

    def end_headers(self):
        # always show the newest generated catalogue files
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        if "/api/jobs/" not in self.path:   # progress polling is noisy
            super().log_message(fmt, *args)

    # ---- routes
    def do_GET(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            return super().do_GET()
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/api/volumes":
                vols = _cached("volumes", lambda: list_volumes(Client(delay=0)))
                return self._json({"volumes": vols})
            if url.path == "/api/boards":
                vol = q.get("volume", "")
                if not VOLUME_RE.match(vol):
                    return self._error("Invalid volume")
                return self._json({"boards": _cached("boards:" + vol, lambda: list_study_boards(Client(delay=0), vol))})
            if url.path == "/api/catalogues":
                return self._json({"catalogues": cat.list_catalogues()})
            if url.path.startswith("/api/jobs/"):
                job = _jobs.get(url.path.rsplit("/", 1)[-1])
                return self._json(job) if job else self._error("No such job", HTTPStatus.NOT_FOUND)
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        except Exception as exc:
            traceback.print_exc()
            return self._error(f"Could not reach the CBS catalogue: {exc}", HTTPStatus.BAD_GATEWAY)

    def do_POST(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        if not self._same_origin():
            return self._error("Forbidden", HTTPStatus.FORBIDDEN)
        try:
            body = self._body()
        except (ValueError, json.JSONDecodeError) as exc:
            return self._error(str(exc))

        if url.path == "/api/fetch":
            vol, board = str(body.get("volume", "")), str(body.get("board", ""))
            if not VOLUME_RE.match(vol) or not STUDY_BOARD_RE.match(board):
                return self._error("Choose a year and a study board")
            refresh = bool(body.get("refresh"))

            def work(progress):
                courses = cat.fetch_board(Client(delay=DELAY), vol, board, refresh=refresh, progress=progress)
                return {"volume": vol, "board": board, **cat.summarise(courses)}
            jid = _start_job("fetch", work)

        elif url.path == "/api/catalogues":
            vol = str(body.get("volume", ""))
            board = body.get("board") or {}
            if not VOLUME_RE.match(vol) or not isinstance(board, dict) or not STUDY_BOARD_RE.match(str(board.get("code", ""))):
                return self._error("Choose a year and a study board")
            board = {"code": str(board["code"]), "name": str(board.get("name") or board["code"])[:200]}
            progs = [str(p)[:300] for p in body.get("programmes") or []][:50]
            discs = [str(p)[:300] for p in body.get("disciplines") or []][:50]
            name = (str(body.get("name") or "").strip() or None)
            name = name[:120] if name else None
            follow = bool(body.get("follow_prereqs", True))

            def work(progress):
                m = cat.save_catalogue(Client(delay=DELAY), vol, board, progs, discs, name, follow, progress=progress)
                return {"catalogue": m}
            jid = _start_job("save", work)

        elif url.path.startswith("/api/catalogues/") and url.path.endswith("/refresh"):
            cid = url.path.split("/")[3]
            if not cat.ID_RE.match(cid) or not (cat.CATALOGUE_DIR / cid / "catalogue.json").exists():
                return self._error("No such catalogue", HTTPStatus.NOT_FOUND)

            def work(progress):
                return {"catalogue": cat.refresh_catalogue(Client(delay=DELAY), cid, progress=progress)}
            jid = _start_job("refresh", work)
        else:
            return self._error("Not found", HTTPStatus.NOT_FOUND)

        if jid is None:
            return self._error("Another fetch is still running; wait for it to finish.", HTTPStatus.CONFLICT)
        return self._json({"job": jid}, HTTPStatus.ACCEPTED)

    def do_DELETE(self):
        url = urlparse(self.path)
        if not self._same_origin():
            return self._error("Forbidden", HTTPStatus.FORBIDDEN)
        if url.path.startswith("/api/catalogues/"):
            cid = url.path.split("/")[3]
            if not cat.ID_RE.match(cid) or not (cat.CATALOGUE_DIR / cid).exists():
                return self._error("No such catalogue", HTTPStatus.NOT_FOUND)
            cat.remove_catalogue(cid)
            return self._json({"removed": cid})
        return self._error("Not found", HTTPStatus.NOT_FOUND)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true", help="Do not open the data page")
    args = ap.parse_args(argv)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(APP_DIR)))
    url = f"http://localhost:{args.port}/data.html"
    print(f"Data app running at {url}  (course board: http://localhost:{args.port}/)")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
