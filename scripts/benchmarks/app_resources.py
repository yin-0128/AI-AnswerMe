"""Benchmark: speed and memory of the student app's answer path (Phase 6, CLAUDE.md §12.8).

    python scripts/benchmarks/app_resources.py [--config configs/generation.json]

Builds the answerer exactly as the app does (build_routed_answerer / build_answerer), unloads
the answer model, then asks a fixed set of questions written for this benchmark (not from any
evaluation split, so nothing is tuned or reported on held-out data):

1. sequentially: the first question is a cold start (model load), the rest warm;
2. two questions at the same time, as two students would.

While it runs, a sampler records peak GPU memory (nvidia-smi), this process's working set
(the app's memory) and Ollama's processes' memory. Writes
reports/benchmarks/<timestamp>-app-resources.json and prints a summary. Needs Ollama running.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import io
import json
import platform
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai_answerme.application.answering import (  # noqa: E402
    build_answerer,
    build_routed_answerer,
    load_config,
)
from ai_answerme.evaluation.retrieval_eval import load_documents  # noqa: E402

# (subject, question, marks, expectation). Written for this benchmark; not exam questions.
QUESTIONS = [
    ("operating_systems", "What information is stored in a process control block?", None, "fast"),
    ("tcpip_internetworking", "Explain the difference between TCP and UDP.", None, "fast"),
    ("oosad", "What is the purpose of a use case diagram?", None, "fast"),
    (
        "operating_systems",
        "Calculate the average waiting time using Round Robin scheduling with a time quantum "
        "of 4 ms for processes P1 (burst 10 ms), P2 (burst 4 ms) and P3 (burst 6 ms), all "
        "arriving at time 0.",
        6,
        "worked",
    ),
    ("oosad", "Explain how proof-of-work consensus secures a blockchain.", None, "decline"),
]
CONCURRENT = [QUESTIONS[0], QUESTIONS[1]]


def _gpu_used_mib() -> int | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        return int(out.strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def _gpu_info() -> dict:
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        name, total, driver = (x.strip() for x in out.split(","))
        return {"name": name, "memory_total_mib": int(total), "driver": driver}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


class _MemCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _own_peak_mib() -> float | None:
    """Peak working set of this process (Windows only)."""
    if platform.system() != "Windows":
        return None
    counters = _MemCounters()
    counters.cb = ctypes.sizeof(counters)
    get_process = ctypes.windll.kernel32.GetCurrentProcess
    get_process.restype = wintypes.HANDLE  # 64-bit pseudo-handle; the int default truncates it
    get_info = ctypes.windll.psapi.GetProcessMemoryInfo
    get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MemCounters), wintypes.DWORD]
    get_info.restype = wintypes.BOOL
    if not get_info(get_process(), ctypes.byref(counters), counters.cb):
        return None
    return round(counters.PeakWorkingSetSize / 2**20, 1)


def _ollama_mib() -> float | None:
    """Sum of the working sets of Ollama's processes: the server (ollama.exe) and its model
    runners (llama-server.exe, one per loaded model)."""
    if platform.system() != "Windows":
        return None
    try:
        out = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    total_kib = 0
    for row in csv.reader(io.StringIO(out)):
        if len(row) >= 5 and row[0].lower().startswith(("ollama", "llama-server")):
            total_kib += int("".join(ch for ch in row[4] if ch.isdigit()) or 0)
    return round(total_kib / 1024, 1)


class Sampler(threading.Thread):
    def __init__(self, interval: float = 0.5):
        super().__init__(daemon=True)
        self.interval = interval
        self.peak_gpu: int | None = None
        self.peak_ollama: float | None = None
        self._stop_event = threading.Event()

    def run(self) -> None:
        while not self._stop_event.is_set():
            gpu, oll = _gpu_used_mib(), _ollama_mib()
            if gpu is not None:
                self.peak_gpu = max(self.peak_gpu or 0, gpu)
            if oll is not None:
                self.peak_ollama = max(self.peak_ollama or 0, oll)
            self._stop_event.wait(self.interval)

    def stop(self) -> None:
        self._stop_event.set()
        self.join()


def _unload(base_url: str, model: str) -> None:
    payload = json.dumps({"model": model, "keep_alive": 0}).encode()
    req = urllib.request.Request(
        f"{base_url}/api/generate", payload, {"Content-Type": "application/json"}
    )
    urllib.request.urlopen(req, timeout=60).read()


def _ollama_version(base_url: str) -> str | None:
    try:
        with urllib.request.urlopen(f"{base_url}/api/version", timeout=10) as r:
            return json.loads(r.read())["version"]
    except OSError:
        return None


def _ask(answerer, item) -> dict:
    subject, question, marks, expect = item
    t0 = time.perf_counter()
    answer = answerer.answer(question, subject, marks)
    wall = time.perf_counter() - t0
    timing = answer.timing
    return {
        "subject": subject,
        "expect": expect,
        "route": answer.route,
        "declined": answer.insufficient_evidence,
        "wall_seconds": round(wall, 2),
        "retrieval_ms": timing.get("retrieval_ms"),
        "check_seconds": timing.get("check_seconds"),
        "load_seconds": timing.get("load_seconds"),
        "ttft_seconds": timing.get("ttft_seconds"),
        "tokens_per_second": timing.get("tokens_per_second"),
        "output_tokens": timing.get("output_tokens"),
        "done_reason": timing.get("done_reason"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/generation.json")
    args = parser.parse_args()
    config = load_config(args.config)
    routing = config.get("routing")
    if routing:
        llm = load_config(PROJECT_ROOT / routing["routes"][routing["default"]])["llm"]
    else:
        llm = config["llm"]
    base_url = llm.get("base_url", "http://127.0.0.1:11434")

    gpu_idle = _gpu_used_mib()
    t0 = time.perf_counter()
    docs = load_documents(PROJECT_ROOT / "data/processed")
    build = build_routed_answerer if "routing" in config else build_answerer
    answerer, _info = build(config, PROJECT_ROOT, docs)
    startup = time.perf_counter() - t0
    app_mib_after_start = _own_peak_mib()

    _unload(base_url, llm["model"])
    time.sleep(2)
    gpu_unloaded = _gpu_used_mib()

    sampler = Sampler()
    sampler.start()
    sequential = [_ask(answerer, item) for item in QUESTIONS]
    t1 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(CONCURRENT)) as pool:
        concurrent = list(pool.map(lambda item: _ask(answerer, item), CONCURRENT))
    concurrent_wall = time.perf_counter() - t1
    sampler.stop()

    result = {
        "benchmark": "app-resources-0.1",
        "date": datetime.now().isoformat(timespec="seconds"),
        "config": str(args.config.relative_to(PROJECT_ROOT)),
        "config_version": config.get("config_version"),
        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "gpu": _gpu_info(),
            "ollama": _ollama_version(base_url),
            "answer_model": llm["model"],
        },
        "startup_seconds": round(startup, 2),
        "app_peak_ram_mib_after_startup": app_mib_after_start,
        "app_peak_ram_mib": _own_peak_mib(),
        "ollama_peak_ram_mib": sampler.peak_ollama,
        "gpu_mib": {
            "before_start": gpu_idle,
            "model_unloaded": gpu_unloaded,
            "peak": sampler.peak_gpu,
        },
        "sequential": sequential,
        "concurrent": {"wall_seconds": round(concurrent_wall, 2), "answers": concurrent},
    }
    out_dir = PROJECT_ROOT / "reports/benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{datetime.now():%Y%m%d-%H%M%S}-app-resources.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    print(f"Report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
