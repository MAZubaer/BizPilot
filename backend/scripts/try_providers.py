"""Small REAL check of the new fallback models: each one alone answers one data-agent question.

Run from backend/:  .venv\\Scripts\\python -m scripts.try_providers [groq|cloudflare]
For each model the fallback chain is forced to that model only, then:
  1. a tiny probe call (no tools) to catch request-format problems cheaply,
  2. the data agent answers "Which region sells the most Textiles?" (needs tool calling).
Pass = the agent called a tool and the answer names Chattogram with 2,576,326,639 BDT (within 1%).
Keys come from the repo-root .env (never printed); errors are scrubbed by app.llm.
"""

import json
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

from app import config, llm
from app.agents.data_agent import run_data_agent
from scripts.try_data_agent import check_named_number

QUESTION = "Which region sells the most Textiles?"
MODELS = [("groq", config.QWEN_MODEL), ("cloudflare", config.CLOUDFLARE_MODEL)]
TOKEN_BUDGET = 10_000


def force_chain(provider: str, model: str) -> None:
    config.ROLE_CHAINS = {role: [(provider, model)] for role in ("routing", "data", "doc", "report", "final")}


def main(only: str | None = None) -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    gt = json.loads(config.GROUND_TRUTH_PATH.read_text("utf-8"))["P6_textiles_top_region"]
    truth = gt["revenue_by_region_bdt"][gt["top_region"]]
    spent, passed = 0, 0
    models = [(p, m) for p, m in MODELS if only in (None, p)]
    for provider, model in models:
        print(f"\n=== {provider} {model}")
        if spent >= TOKEN_BUDGET:
            print(f"  SKIPPED: {spent} tokens used (budget {TOKEN_BUDGET})")
            continue
        if not llm.provider_ready(provider):
            print("  SKIPPED: key not set")
            continue
        force_chain(provider, model)

        try:
            probe = llm.invoke_llm("final", [HumanMessage("Reply with the single word OK.")])
            c = probe.calls[-1]
            spent += c.tokens_in + c.tokens_out
            print(f"  probe: ok, reply {probe.message.text.strip()[:20]!r}, {c.tokens_in} in + {c.tokens_out} out, "
                  f"{c.latency_ms} ms")
        except llm.LLMUnavailableError as e:
            print(f"  probe FAILED: {e}")
            continue

        out = run_data_agent(QUESTION)
        u = out["usage"]
        spent += u["total_tokens"]
        tools = [(c["tool"], c["ok"]) for c in out["tool_calls"]]
        tool_calling = any(ok for _t, ok in tools)
        ok, why = check_named_number(out["answer_text"], gt["top_region"], [truth], f"{truth:,} BDT")
        print(f"  tool calls: {tools}  -> tool calling {'WORKED' if tool_calling else 'FAILED'}")
        print(f"  answer: {out['answer_text']}")
        if out["unverified_numbers"] or out["error"]:
            print(f"  unverified numbers {out['unverified_numbers']}; error {out['error']}")
        for c in u["llm_calls"]:
            print(f"  llm {c['provider']} {c['model']} ok={c['ok']} in={c['tokens_in']} (cached {c['tokens_cached']}) "
                  f"out={c['tokens_out']} {c['latency_ms']} ms" + (f"\n    error={c['error']}" if c["error"] else ""))
        print(f"  tokens {u['tokens_in']} in (cached {u['tokens_cached']}) + {u['tokens_out']} out = "
              f"{u['total_tokens']}; latency {u['latency_ms']} ms")
        if provider == "cloudflare":
            neurons = (u["tokens_in"] * 31_818 + u["tokens_out"] * 68_182) / 1_000_000
            print(f"  ~{neurons:.0f} neurons for this question ({len(u['llm_calls'])} LLM calls) -> "
                  f"~{10_000 / max(neurons, 1):.0f} such questions on 10,000 free neurons/day")
        result = ok and tool_calling
        passed += result
        print(f"  {'PASS' if result else 'FAIL'}: {why}")

    print(f"\npassed {passed}/{len(models)}; tokens {spent} (budget {TOKEN_BUDGET}: "
          f"{'OK' if spent <= TOKEN_BUDGET else 'OVER'})")
    return 0 if passed == len(models) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
