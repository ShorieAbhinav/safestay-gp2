import json
import pandas as pd
from config import OUTPUTS
from t3_lib import truth, ask, score, EXTRACTED_FROM_TEXT

MODELS = {
    "gpt-oss-120b (Groq)": ("groq", "openai/gpt-oss-120b", {"reasoning_effort": "low"}),
    "llama3.2 (Ollama)": ("ollama", "llama3.2", {}),
}

real = truth()
names = list(real["neighbourhood"])
data_csv = real.to_csv(index=False)

answers, frames, lines = {}, [], []
for label, (provider, model, extra) in MODELS.items():
    for mode, csv in (("no data", None), ("with data", data_csv)):
        run = f"{label} | {mode}"
        try:
            answer, (rows, skipped, invented) = ask(provider, model, names, csv, **extra)
        except Exception as e:
            answers[run] = {"error": str(e)}
            lines.append(f"{run}: FAILED ({e})")
            continue
        answers[run] = answer
        comp, m = score(real, rows)
        comp.insert(0, "run", run)
        frames.append(comp)
        lines.append(
            f"{run}: spearman {m['spearman']:.3f}, top 5 overlap {m['top5_overlap']}/5, "
            f"median error {m['median_pct_error']:.1f}%, skipped {len(skipped)} {skipped}, "
            f"invented {len(invented)} {invented}"
            + (" [JSON had to be cut out of surrounding text]" if (provider, model, csv is not None) in EXTRACTED_FROM_TEXT else "")
        )

OUTPUTS.mkdir(exist_ok=True)
(OUTPUTS / "t3_llm_answers.json").write_text(json.dumps(answers, indent=2))
pd.concat(frames).to_csv(OUTPUTS / "t3_comparison.csv", index=False)
(OUTPUTS / "t3_metrics.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))