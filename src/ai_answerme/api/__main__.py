"""Start the student app: ``python -m ai_answerme.api [--open]``.

Builds the page first when ``web/dist`` is missing or older than its source. Listens on this
computer only. Needs Ollama running and the processed corpus in ``data/processed/``.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from ai_answerme.api.app import create_app
from ai_answerme.application.chat_service import Assistant, ChatService
from ai_answerme.observability.tracing import TraceWriter
from ai_answerme.storage.chats import ChatStore, MemoryChatStore

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WEB = PROJECT_ROOT / "web"
HOST = "127.0.0.1"  # never another interface: the app has no login
DEFAULT_PORT = 8501
CONFIG_ENV = "AI_ANSWERME_GENERATION_CONFIG"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m ai_answerme.api", description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get(CONFIG_ENV) or "configs/generation.json"),
        help=f"generation config (default: ${CONFIG_ENV}, else configs/generation.json)",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    parser.add_argument("--chat-dir", type=Path, default=Path("data/chats"))
    parser.add_argument("--no-chats", action="store_true", help="do not save chats")
    parser.add_argument("--trace-dir", type=Path, default=Path("data/traces"))
    parser.add_argument("--no-trace", action="store_true", help="no question log and no ratings")
    args = parser.parse_args(argv)
    for name in ("config", "chat_dir", "trace_dir"):  # relative to the project; absolute kept
        setattr(args, name, PROJECT_ROOT / getattr(args, name))
    return args


def load_subjects() -> dict[str, str]:
    """subject_id -> title, from the approved subject list."""
    data = json.loads((PROJECT_ROOT / "configs/evaluation_dataset.json").read_text("utf-8"))
    return {sid: s["title"] for sid, s in data["subjects"].items()}


def load_assistant(path: Path) -> Assistant:
    """The same answering path as scripts/ask.py."""
    from ai_answerme.application.answering import (
        build_answerer,
        build_routed_answerer,
        load_config,
    )
    from ai_answerme.evaluation.retrieval_eval import load_documents

    config = load_config(path)
    docs = load_documents(PROJECT_ROOT / "data/processed")
    build = build_routed_answerer if "routing" in config else build_answerer
    answerer, info = build(config, PROJECT_ROOT, docs)
    return Assistant(answerer.answer, info.get("retrieval_config", {}).get("config_version"))


def build_needed(web: Path) -> bool:
    built = web / "dist/index.html"
    if not built.is_file():
        return True
    sources = [p for d in ("src", "public") for p in (web / d).rglob("*") if p.is_file()]
    sources += [web / n for n in ("index.html", "package-lock.json", "vite.config.ts")]
    return max(p.stat().st_mtime for p in sources if p.exists()) > built.stat().st_mtime


def build_page(web: Path) -> None:
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("Node.js is needed to build the page. Install Node 22, then try again.")
    print("Preparing the page. This happens only after an update...", flush=True)
    steps = [[npm, "run", "build"]]
    lock, installed = web / "package-lock.json", web / "node_modules/.package-lock.json"
    if not installed.exists() or installed.stat().st_mtime < lock.stat().st_mtime:
        steps.insert(0, [npm, "ci", "--ignore-scripts", "--no-fund", "--no-audit"])
    for step in steps:
        if subprocess.run(step, cwd=web).returncode != 0:
            raise SystemExit("The page could not be built. See the messages above.")


def is_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/info", timeout=2) as reply:
            return json.load(reply).get("app") == "ai-answerme"
    except (OSError, ValueError):
        return False


def open_when_ready(port: int) -> None:
    for _ in range(100):
        if is_running(port):
            webbrowser.open(f"http://{HOST}:{port}")
            return
        time.sleep(0.2)


def main(argv: list[str]) -> None:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
    args = parse_args(argv)
    url = f"http://{HOST}:{args.port}"
    if is_running(args.port):
        print(f"AI-ANSWERME is already running: {url}")
        if args.open:
            webbrowser.open(url)
        return
    if build_needed(WEB):
        build_page(WEB)
    service = ChatService(
        load=lambda: load_assistant(args.config),
        subjects=load_subjects(),
        store=MemoryChatStore() if args.no_chats else ChatStore(args.chat_dir),
        writer=None if args.no_trace else TraceWriter(args.trace_dir),
    )
    version = json.loads(args.config.read_text("utf-8"))["config_version"]
    app = create_app(service, port=args.port, config_version=version, dist=WEB / "dist")
    service.preload()
    if args.open:
        threading.Thread(target=open_when_ready, args=(args.port,), daemon=True).start()
    print(f"AI-ANSWERME is starting: {url}", flush=True)
    uvicorn.run(
        app,
        host=HOST,
        port=args.port,
        log_level="warning",
        access_log=False,
        server_header=False,
        timeout_graceful_shutdown=2,
    )
    os._exit(0)  # do not wait for an answer that is still being written


if __name__ == "__main__":
    main(sys.argv[1:])
