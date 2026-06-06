# Benchmark Results — Ollama Chat Models

_18 GB M-series Mac · 2026-06-06 · 500-token generation · fixed TCP/IP prompt_

## Results

| Model | tok/s | wall (s) | model size | Δ wired (GB) |
|-------|------:|---------:|----------:|-------------:|
| `qwen2.5-coder:1.5b` | **103.2** | 5.1 | 1.4 GB | 0.45 |
| `swede:latest` | 58.1 | 8.9 | 2.8 GB | 0.41 |
| `llama3.2:latest` | 58.1 | 8.9 | 2.0 GB | 0.01 † |
| `qwen2.5-coder:7b` | 29.2 | 17.6 | 4.9 GB | 0.39 |
| `llama3.1:8b` | 27.5 | 18.7 | 5.4 GB | 0.41 |
| `qwen2.5-coder:14b` | **14.9** | 34.3 | 9.7 GB | 0.41 |

All models ran 100% GPU (Metal). Raw data in [results.json](results.json).

† llama3.2 ran immediately after swede (same architecture, same size). Ollama kept the
weights hot in Metal memory — no new wiring happened. Speed is accurate; Δ wired is not.

### Reading the Δ wired column

The memory sampler starts *after* the warm-up load, so **Δ wired measures KV-cache +
activation pressure during generation, not model weight footprint.** That's why every
model clusters around 0.40–0.45 GB regardless of size — that's roughly what a 500-token
generation costs in working memory. Use the `model size` column for RAM planning.

---

## What runs where — the local-vs-hosted decision for this 18 GB machine

### High-volume pipeline work → `qwen2.5-coder:1.5b`

103 tok/s. A 500-token response in 5 seconds. At 1.4 GB it leaves headroom for the rest
of the stack. Use it for:

- Log-line classification ("is this alert interesting?")
- IOC extraction from raw text
- Routing/triage decisions in a SOAR pipeline
- Any task where you need hundreds of calls per run and quality only needs to be "good enough"

### Interactive dev tasks → `qwen2.5-coder:7b`

29 tok/s, 17.6s for 500 tokens. Slow enough that you're reading as it streams, fast enough
that you're not waiting. 4.9 GB fits alongside other tools without evicting anything. Use it for:

- Drafting or reviewing Python/HCL/Sigma rule code
- Explaining a packet capture or log snippet
- General "rubber duck" questions during lab work

`llama3.1:8b` is nearly identical in speed (27.5 tok/s) but isn't code-specialized —
reach for it when the task is general reasoning rather than code or log parsing.

### Hard reasoning → Claude (hosted)

14.9 tok/s on the 14b model means 34 seconds for 500 tokens. That's the ceiling of what
local hardware produces at this weight class. Use Claude (Sonnet for most things, Opus
when it earns it) for:

- Incident narrative and root-cause analysis
- Multi-hop detection logic ("does this sequence of events constitute a chain?")
- Detection authoring that needs to be correct and explainable
- Code review and hardening of AI-generated IaC

The cost is justified when the task requires frontier reasoning and a wrong answer has real
consequences. Log triage at volume does not meet that bar; writing a SOAR playbook does.

### Offline batch jobs → `qwen2.5-coder:14b`

34s per response is borderline for interactive work but fine when you're not waiting on it.
Use the 14b for nightly or scheduled jobs where you want near-frontier quality without a
token bill: summarising a day's SIEM alerts, generating a weekly threat-hunt brief,
embedding-free document classification over a large corpus.

---

## Coexistence on 18 GB

Models stay resident for Ollama's default 5-minute keep-alive. The two models you'll run
most often together:

| Scenario | Combined footprint | Fits? |
|----------|-------------------|-------|
| 1.5b + 7b (pipeline + dev) | ~6.3 GB | Yes — wide margin |
| 7b + ChromaDB + tools | ~5–6 GB | Yes |
| 14b alone | 9.7 GB | Yes, but leaves ~8 GB for OS + tools |
| 14b + anything else loaded | 11+ GB | Tight — let the 14b evict before loading a second model |

The 14b is the only model that changes your "can I run something else simultaneously"
calculus. In practice: run the 14b for a focused task, then let Ollama's keep-alive expire
before starting a pipeline run that loads the 1.5b.

---

## How to re-run

```bash
cd projects/ai-lab
uv run bench
```

Rewrites `results.json` and `results.md`. Re-run after pulling new models or after
an Ollama upgrade — tok/s can shift meaningfully between Ollama versions as the Metal
backend improves.
