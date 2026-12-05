import pandas as pd
from config import NEIGHBOURHOOD_MONTH
from llm import chat_json, parse_json_object, LLMJSONError

EXTRACTED_FROM_TEXT = set()

SYSTEM = (
    "You estimate reported police incident levels for Chicago community areas. "
    'Reply with a JSON object: {"ratings": [{"neighbourhood": "NAME", "rating": 1 to 5, '
    '"incidents_per_month": number}, ...]}. Rating 1 means the fewest reported incidents and 5 the most. '
    "Include every neighbourhood from the list, spelled exactly as written."
)

def truth():
    t = pd.read_parquet(NEIGHBOURHOOD_MONTH)
    avg = t.groupby("neighbourhood")["total"].mean().round(1)
    return avg.rename("real_monthly_avg").reset_index()

def validate(answer, names):
    rows, invented = {}, []
    for item in answer["ratings"]:
        name = item.get("neighbourhood")
        if name not in names:
            invented.append(name)
            continue
        try:
            rating, estimate = int(item["rating"]), float(item["incidents_per_month"])
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= rating <= 5:
            rows[name] = (rating, estimate)
    skipped = [n for n in names if n not in rows]
    return rows, skipped, invented

def ask(provider, model, names, data_csv=None, **extra):
    user = "Neighbourhoods:\n" + "\n".join(names)
    if data_csv:
        user += "\n\nReal average reported incidents per month, 2022 to 2024:\n" + data_csv
    run_key = (provider, model, data_csv is not None)
    try:
        answer = chat_json(SYSTEM, user, ["ratings"], provider=provider, model=model, **extra)
    except LLMJSONError as exc:
        raw = exc.raw_response
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise
        try:
            answer = parse_json_object(raw[start:end + 1])
        except ValueError:
            raise exc
        if "ratings" not in answer:
            raise exc
        EXTRACTED_FROM_TEXT.add(run_key)
    return answer, validate(answer, names)

def score(real, rows):
    rated = pd.DataFrame.from_dict(rows, orient="index", columns=["llm_rating", "llm_estimate"])
    comp = real.set_index("neighbourhood").join(rated)
    comp["pct_error"] = 100 * (comp["llm_estimate"] - comp["real_monthly_avg"]).abs() / comp["real_monthly_avg"]
    real_top = set(real.nlargest(5, "real_monthly_avg")["neighbourhood"])
    llm_top = set(comp.sort_values(["llm_rating", "llm_estimate"], ascending=False).head(5).index)
    metrics = {
        "spearman": comp["real_monthly_avg"].corr(comp["llm_rating"], method="spearman"),
        "top5_overlap": len(real_top & llm_top),
        "median_pct_error": comp["pct_error"].median(),
    }
    return comp.reset_index(), metrics