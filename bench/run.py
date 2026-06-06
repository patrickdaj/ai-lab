"""
Benchmark every chat model in Ollama: 500-token generation, tokens/sec, peak memory delta.

Usage:
    uv run bench                # via pyproject.toml entry point
    uv run python bench/run.py  # or directly

Results written to bench/results.json and bench/results.md.
Cite the markdown table in your README "what runs where" decision.
"""

import json
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import httpx

OLLAMA_BASE = "http://localhost:11434"
NUM_PREDICT = 500
# Fixed prompt for a fair comparison across models — long enough to stress generation
# but not so esoteric that models refuse or stall.
PROMPT = (
    "Explain in detail how TCP/IP networking works: cover the OSI model layers, "
    "how packets are routed across the internet, the TCP three-way handshake, "
    "congestion control algorithms, and what all of this means for network security "
    "monitoring and intrusion detection."
)

SKIP_MODELS = {"nomic-embed-text"}  # embedding models, not chat

BENCH_DIR = Path(__file__).parent


# ── Memory sampling ──────────────────────────────────────────────────────────

def _parse_vm_stat() -> dict[str, int]:
    """Return raw page counts from vm_stat."""
    out = subprocess.check_output(["vm_stat"], text=True)
    counts: dict[str, int] = {}
    for line in out.splitlines():
        for key in ("Pages free", "Pages wired down", "Pages inactive"):
            if line.startswith(key):
                counts[key] = int(line.split()[-1].rstrip("."))
    return counts


def _page_size() -> int:
    try:
        out = subprocess.check_output(["vm_stat"], text=True)
        for line in out.splitlines():
            if "page size of" in line:
                return int(line.split()[-2])
    except Exception:
        pass
    return 16384  # M-series default


class MemorySampler(threading.Thread):
    """Sample wired-down memory (Metal/GPU pages) every 0.5 s while generation runs."""

    def __init__(self, page_size: int):
        super().__init__(daemon=True)
        self._page_size = page_size
        self._stop = threading.Event()
        baseline = _parse_vm_stat()
        self._baseline_wired = baseline.get("Pages wired down", 0)
        self._baseline_free = baseline.get("Pages free", 0) + baseline.get("Pages inactive", 0)
        self.peak_wired_delta_gb: float = 0.0
        self.peak_free_delta_gb: float = 0.0

    def run(self):
        while not self._stop.is_set():
            try:
                stats = _parse_vm_stat()
                wired = stats.get("Pages wired down", 0)
                free = stats.get("Pages free", 0) + stats.get("Pages inactive", 0)
                wired_delta = (wired - self._baseline_wired) * self._page_size / 1e9
                free_delta = (self._baseline_free - free) * self._page_size / 1e9
                if wired_delta > self.peak_wired_delta_gb:
                    self.peak_wired_delta_gb = wired_delta
                if free_delta > self.peak_free_delta_gb:
                    self.peak_free_delta_gb = free_delta
            except Exception:
                pass
            self._stop.wait(timeout=0.5)

    def stop(self):
        self._stop.set()
        self.join(timeout=2)


# ── Ollama helpers ────────────────────────────────────────────────────────────

def chat_models() -> list[str]:
    resp = httpx.get(f"{OLLAMA_BASE}/api/tags", timeout=10)
    resp.raise_for_status()
    return [
        m["name"]
        for m in resp.json()["models"]
        if not any(skip in m["name"] for skip in SKIP_MODELS)
    ]


def ollama_ps_info(model: str) -> dict[str, str]:
    """Grab SIZE and PROCESSOR columns from `ollama ps` for the loaded model."""
    try:
        out = subprocess.check_output(["ollama", "ps"], text=True)
        base = model.split(":")[0]
        for line in out.splitlines()[1:]:
            if base in line:
                parts = line.split()
                # header: NAME ID SIZE(num unit) PROCESSOR UNTIL
                if len(parts) >= 5:
                    return {"size": f"{parts[2]} {parts[3]}", "processor": parts[4]}
    except Exception:
        pass
    return {}


# ── Core benchmark ────────────────────────────────────────────────────────────

def _generate(model: str, prompt: str, num_predict: int) -> dict:
    resp = httpx.post(
        f"{OLLAMA_BASE}/api/generate",
        json={"model": model, "prompt": prompt, "stream": False,
              "options": {"num_predict": num_predict}},
        timeout=600,
    )
    resp.raise_for_status()
    return resp.json()


def benchmark(model: str, page_size: int) -> dict:
    sep = "─" * 56
    print(f"\n{sep}")
    print(f"  {model}")
    print(sep)

    # Load the model with a 1-token generation so we measure pure generation,
    # not model-load time.
    print("  loading … ", end="", flush=True)
    _generate(model, "hi", 1)
    ps = ollama_ps_info(model)
    print(f"loaded ({ps.get('size', '?')} on {ps.get('processor', '?')})")

    sampler = MemorySampler(page_size)
    sampler.start()

    print(f"  generating {NUM_PREDICT} tokens … ", end="", flush=True)
    t0 = time.perf_counter()
    data = _generate(model, PROMPT, NUM_PREDICT)
    wall = time.perf_counter() - t0

    sampler.stop()

    eval_count = data.get("eval_count", 0)
    eval_ns = data.get("eval_duration", 1)
    tok_s = round(eval_count / (eval_ns / 1e9), 1)

    print(f"{tok_s} tok/s  |  wall {wall:.1f}s  |  Δwired {sampler.peak_wired_delta_gb:.2f} GB")

    return {
        "model": model,
        "eval_count": eval_count,
        "tokens_per_sec": tok_s,
        "wall_sec": round(wall, 1),
        "peak_wired_delta_gb": round(sampler.peak_wired_delta_gb, 2),
        "peak_free_delta_gb": round(sampler.peak_free_delta_gb, 2),
        "model_size": ps.get("size", "—"),
        "processor": ps.get("processor", "—"),
    }


# ── Output ────────────────────────────────────────────────────────────────────

def write_markdown(results: list[dict], path: Path) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = [
        "# Ollama Chat Model Benchmark",
        "",
        f"_Run: {ts} · {NUM_PREDICT}-token generation · prompt: TCP/IP explanation_",
        "",
        "| Model | tok/s | wall (s) | Δ wired (GB) | Δ free (GB) | size | processor |",
        "|-------|------:|---------:|-------------:|------------:|------|-----------|",
    ]
    for r in results:
        if "error" in r:
            rows.append(f"| {r['model']} | — | — | — | — | — | ERROR: {r['error']} |")
        else:
            rows.append(
                f"| {r['model']} "
                f"| {r['tokens_per_sec']} "
                f"| {r['wall_sec']} "
                f"| {r['peak_wired_delta_gb']} "
                f"| {r['peak_free_delta_gb']} "
                f"| {r['model_size']} "
                f"| {r['processor']} |"
            )
    rows += [
        "",
        "**Δ wired** = peak increase in Metal/GPU wired pages during generation (what the model actually pinned).",
        "**Δ free** = peak drop in free+inactive pages (total system pressure).",
    ]
    path.write_text("\n".join(rows) + "\n")


def main() -> None:
    models = chat_models()
    print(f"Found {len(models)} chat models: {', '.join(models)}")
    print(f"Skipping: {', '.join(SKIP_MODELS)}")

    page_size = _page_size()
    print(f"Page size: {page_size} bytes\n")

    results: list[dict] = []
    for model in models:
        try:
            results.append(benchmark(model, page_size))
        except Exception as exc:
            print(f"  ERROR: {exc}")
            results.append({"model": model, "error": str(exc)})

    out_json = BENCH_DIR / "results.json"
    out_md = BENCH_DIR / "results.md"
    out_json.write_text(json.dumps(results, indent=2))
    write_markdown(results, out_md)

    print(f"\n{'─'*56}")
    print(f"  results.json → {out_json}")
    print(f"  results.md   → {out_md}")


if __name__ == "__main__":
    main()
