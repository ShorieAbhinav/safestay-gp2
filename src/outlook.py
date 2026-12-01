import pandas as pd
from config import NEIGHBOURHOOD_MONTH

def outlook(month):
    t = pd.read_parquet(NEIGHBOURHOOD_MONTH)
    overall = t.groupby("neighbourhood")["total"].mean().rename("overall_avg")
    m = t[t["month"] == month].groupby("neighbourhood")[["total", "persons", "property"]].mean()
    m.columns = ["month_avg", "persons_avg", "property_avg"]
    m = m.join(overall)
    m["share_pct"] = 100 * m["month_avg"] / m["month_avg"].sum()
    m["seasonal_ratio"] = m["month_avg"] / m["overall_avg"]
    return m.reset_index()

def top_lists(o):
    lists = {
        "most_incidents": o.nlargest(5, "month_avg"),
        "largest_seasonal_increase": o.nlargest(5, "seasonal_ratio"),
        "fewest_incidents": o.nsmallest(5, "month_avg"),
    }
    out = pd.concat([d.assign(list=name) for name, d in lists.items()], ignore_index=True)
    out = out[["list", "neighbourhood", "month_avg", "share_pct", "seasonal_ratio", "persons_avg", "property_avg"]]
    return out.round({"month_avg": 1, "share_pct": 1, "seasonal_ratio": 2, "persons_avg": 1, "property_avg": 1})
    