"""HTTP server for the Daily-News Crossword studio, persona replay, and live validator."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import check_puzzle
from news_crossword.creator import create_puzzle
from news_crossword.improver import run_training_loop
from news_crossword.llm_client import LLMClient
from news_crossword.models import CreatorPolicy, DEFAULT_TRAIN_DATES
from news_crossword.player import simulate_all_personas

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
CACHE_DIR = ROOT / "data" / "news_cache"
TMP_CACHE_DIR = Path(tempfile.gettempdir()) / "crossword_news_cache"

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}

CUSTOM_PUZZLES: Dict[str, Dict[str, Any]] = {}
CUSTOM_PUZZLES_LOCK = threading.Lock()


def _load_policy() -> CreatorPolicy:
    state_file = ROOT / "creator_state.json"
    if state_file.exists():
        return CreatorPolicy.from_dict(json.loads(state_file.read_text(encoding="utf-8"))).normalized()
    return CreatorPolicy(round_num=0).normalized()


def _list_puzzles() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for folder, group in ((ROOT / "output" / "final", "final"), (ROOT / "output" / "training", "training")):
        if not folder.exists():
            continue
        for f in sorted(folder.glob("*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            errs = check_puzzle.check(data)
            items.append({
                "key": f"{group}/{f.stem}",
                "group": group,
                "puzzle": data,
                "valid": len(errs) == 0,
                "errors": errs,
            })
    with CUSTOM_PUZZLES_LOCK:
        for entry in CUSTOM_PUZZLES.values():
            items.insert(0, entry)
    return items


class CrosswordHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", raw)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 2_000_000:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return

        if path == "/api/state":
            state_path = ROOT / "creator_state.json"
            log_path = ROOT / "improvement_log.md"
            summary_path = ROOT / "SUMMARY.md"
            self._send_json(
                HTTPStatus.OK,
                {
                    "puzzles": _list_puzzles(),
                    "creator_state": json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {},
                    "improvement_log": log_path.read_text(encoding="utf-8") if log_path.exists() else "",
                    "summary": summary_path.read_text(encoding="utf-8") if summary_path.exists() else "",
                },
            )
            return

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if not target.is_relative_to(WEB_DIR.resolve()) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        ctype = MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            body = self._read_json()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
            return

        if path == "/api/validate":
            puzzle = body.get("puzzle", body)
            try:
                errs = check_puzzle.check(puzzle)
            except Exception as exc:
                errs = [f"bad format: {type(exc).__name__}: {exc}"]
            self._send_json(HTTPStatus.OK, {"valid": len(errs) == 0, "errors": errs})
            return

        if path == "/api/generate":
            news_date = str(body.get("date", "")).strip()
            refresh = bool(body.get("refresh", False))
            if not news_date:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'date' (YYYY-MM-DD)."})
                return
            try:
                llm = LLMClient()
                policy = _load_policy()
                use_cache = CACHE_DIR if (CACHE_DIR / f"{news_date}.json").exists() and not refresh else TMP_CACHE_DIR
                puzzle_id = f"live-{news_date}"
                puzzle, _, daily_edition = create_puzzle(
                    news_date=news_date,
                    puzzle_id=puzzle_id,
                    policy=policy,
                    llm=llm,
                    cache_dir=use_cache,
                    refresh_news=refresh,
                )
                puzzle["plays"] = simulate_all_personas(puzzle, daily_edition, llm=llm)
                errs = check_puzzle.check(puzzle)
                key = f"live/{news_date}"
                entry = {
                    "key": key,
                    "group": "live",
                    "puzzle": puzzle,
                    "valid": len(errs) == 0,
                    "errors": errs,
                }
                with CUSTOM_PUZZLES_LOCK:
                    CUSTOM_PUZZLES[key] = entry
                self._send_json(HTTPStatus.OK, entry)
            except Exception as exc:
                self._send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
            return

        if path == "/api/run-loop":
            try:
                llm = LLMClient()
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_path = Path(tmp)
                    out_dir = tmp_path / "training"
                    state_out = tmp_path / "creator_state.json"
                    log_out = tmp_path / "improvement_log.md"
                    final_policy = run_training_loop(
                        dates=DEFAULT_TRAIN_DATES,
                        output_dir=out_dir,
                        state_path=state_out,
                        log_path=log_out,
                        cache_dir=CACHE_DIR,
                        llm=llm,
                        refresh_news=False,
                        verbose=False,
                    )
                    rounds = []
                    for i in range(1, 6):
                        pdata = json.loads((out_dir / f"round-{i}.json").read_text(encoding="utf-8"))
                        rounds.append({
                            "round": i,
                            "news_date": pdata["news_date"],
                            "plays": pdata["plays"],
                            "valid": len(check_puzzle.check(pdata)) == 0,
                        })
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "rounds": rounds,
                            "creator_state": final_policy.to_dict(),
                            "improvement_log": log_out.read_text(encoding="utf-8"),
                        },
                    )
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), CrosswordHandler)
    print(f"Listening on http://0.0.0.0:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
