import calendar, sys
from config import OUTPUTS
from grounded import grounded_summary
from outlook import outlook, top_lists

SYSTEM = (
    "You write short, traveler friendly summaries of reported police incident data for Chicago. "
    "Use only numbers that appear in the data. Say 'reported incidents', never 'dangerous' or 'safe'. "
    "Do not describe the people who live in an area. Mention every neighbourhood in all three lists. "
    "Write plain text with no markdown and no bold, and write percentages like 4.9%. "
    "Keep it under 180 words."
)

month = int(sys.argv[1])
name = calendar.month_name[month]
rows = top_lists(outlook(month))
OUTPUTS.mkdir(exist_ok=True)
rows.to_csv(OUTPUTS / f"t2_outlook_{name.lower()}.csv", index=False)

intro = (
    f"Summarise which Chicago neighbourhoods had the most and fewest reported incidents in {name}, "
    "and where incidents rise most compared with the neighbourhood's yearly average. "
    "month_avg is the average incidents in that month over 2022 to 2024, share_pct is the share of the "
    "city total, and seasonal_ratio above 1 means incidents rise in that month."
)
summary, attempts = grounded_summary(SYSTEM, intro, rows.to_csv(index=False), allowed=(2022, 2023, 2024, 5))
body = summary or "The summary failed the number check, so only the table is shown."
(OUTPUTS / f"t2_summary_{name.lower()}.md").write_text(
    f"# Neighbourhood outlook: {name}\n\n{body}\n\n"
    f"Source: Chicago Police reported incidents 2022 to 2024 (City of Chicago open data), three year averages. "
    f"Written by gpt-oss-120b from t2_outlook_{name.lower()}.csv.\n"
)
print(attempts, "attempts")
print(body)