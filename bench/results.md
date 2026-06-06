# Ollama Chat Model Benchmark

_Run: 2026-06-06 07:56 · 500-token generation · prompt: TCP/IP explanation_

| Model | tok/s | wall (s) | Δ wired (GB) | Δ free (GB) | size | processor |
|-------|------:|---------:|-------------:|------------:|------|-----------|
| qwen2.5-coder:7b | 29.2 | 17.6 | 0.39 | 0.35 | 4.9 GB | 100% |
| llama3.1:8b | 27.5 | 18.7 | 0.41 | 0.09 | 5.4 GB | 100% |
| swede:latest | 58.1 | 8.9 | 0.41 | 0.2 | 2.8 GB | 100% |
| llama3.2:latest | 58.1 | 8.9 | 0.01 | 0.01 | — | — |
| qwen2.5-coder:1.5b | 103.2 | 5.1 | 0.45 | 0.25 | 1.4 GB | 100% |
| qwen2.5-coder:14b | 14.9 | 34.3 | 0.41 | 0.0 | 9.7 GB | 100% |

**Δ wired** = peak increase in Metal/GPU wired pages during generation (what the model actually pinned).
**Δ free** = peak drop in free+inactive pages (total system pressure).
