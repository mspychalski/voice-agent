# voice-agent — STT → LLM → TTS with tool calling and auth gates

A working conversational voice agent in plain Python (`requests` only — no framework):
**ElevenLabs Scribe** speech-to-text → **Claude** with tool calling → **ElevenLabs TTS**,
with per-stage latency instrumentation. Built to understand every moving part of a
voice agent — each API call, tool schema, and gate is explicit and readable.

```
audio in ─▶ STT (Scribe) ─▶ LLM (Claude + tools + auth gate) ─▶ TTS ─▶ output.mp3
                                   │
                        mock CRM ◀─┘  (reads free, writes gated)
```

## What it demonstrates
- **The two-turn tool protocol** (Anthropic API): detect `stop_reason == "tool_use"`,
  execute the tool, append the assistant turn **and** a `tool_result` carrying the
  correlating `tool_use_id`, then call again for the final answer.
- **Auth gates before actions** — the model *proposes* a tool call; deterministic code
  *decides* whether it may run (`allowed()`). Reads pass, writes are gated.
  *LLM proposes, code disposes.*
- **Read vs write tool design** — `get_policy_status` (read) vs `add_note`
  (append-only write) against a mock CRM.
- **Keyword RAG** — word-overlap retrieval over policy docs injected into the system
  prompt (wired-in version: `scenarios/telecom_policy_rag.py`).
- **TTS-safe prompting** — the system prompt forbids markdown so replies are speakable;
  `clean_for_speech()` strips leftovers.
- **Latency instrumentation** — STT / LLM / TTS timed per turn with `perf_counter`.

## Scenarios — same skeleton, different domains
| file | domain | what it adds |
|---|---|---|
| `scenarios/telecom_billing.py` | telecom billing | write escalation: plan changes always route to a human |
| `scenarios/telecom_data_topup.py` | telecom data | parameter-level gate (top-ups > 5 GB need approval); an anti-pattern kept `#region`-ed for reference |
| `scenarios/telecom_policy_rag.py` | telecom policies | plan-filtered RAG + low-temperature policy answers |
| `scenarios/retail_orders.py` | retail / e-commerce | **agentic while-loop**: multi-step tool chaining (lost order → stock check → gated refund) + product-spec RAG |

## Run
```bash
pip install -r requirements.txt
cp .env.example .env          # add your keys
python agent.py               # then give it a path to a .wav/.mp3 recording
python scenarios/retail_orders.py   # text-only scenario demos
```

## Honest limitations
Keyword-overlap RAG, not embeddings. Sequential pipeline, not streaming — this is a
clarity build, not a <300 ms production agent. CRM is an in-memory dict. The base agent
handles one tool call per turn; the retail scenario shows the loop that removes that limit.

— Maks Spychalski
