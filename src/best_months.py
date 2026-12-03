"""Task 6 integration helper: a reproducible monthly climate/incident comparison.

Abhinav owns Task 6. This module supplies the agreed best_months() interface for
Sarah's application and is ready for his review; it does not replace any existing
Task 1/2 code or claim to rerun the Spark pipeline.
"""

from __future__ import annotations

import math

import pandas as pd

import config


def _minmax_penalty(values: pd.Series) -> pd.Series:
    span = values.max() - values.min()
    if span == 0:
        return pd.Series(0.0, index=values.index)
    return (values - values.min()) / span


def _validated_incidents(table: pd.DataFrame) -> pd.DataFrame:
    c = config.INCIDENT_COLUMNS
    required = [c[k] for k in ("neighbourhood", "year", "month", "total")]
    absent = set(required) - set(table.columns)
    if absent:
        raise ValueError(f"Incident table is missing columns: {sorted(absent)}")
    t = table.copy()
    if t[required].isna().any().any():
        raise ValueError("Incident table has missing neighbourhood, date, or count values")
    for field in ("year", "month", "total"):
        name = c[field]
        t[name] = pd.to_numeric(t[name], errors="raise")
        if not t[name].map(math.isfinite).all() or (t[name] % 1 != 0).any():
            raise ValueError(f"Incident {field} values must be finite integers")
    t = t[t[c["year"]].isin(config.INCIDENT_YEARS)].copy()
    if t.empty or not set(t[c["month"]]).issubset(config.MONTHS):
        raise ValueError("Incident table has no valid historical coverage or has invalid months")
    if (t[c["total"]] < 0).any():
        raise ValueError("Reported incident counts cannot be negative")
    keys = [c["neighbourhood"], c["year"], c["month"]]
    if t.duplicated(keys).any():
        raise ValueError("Incident table has duplicate neighbourhood/year/month rows")
    if any(not isinstance(name, str) or not name.strip() for name in t[c["neighbourhood"]]):
        raise ValueError("Incident table contains an invalid neighbourhood name")
    expected = pd.MultiIndex.from_product(
        [sorted(t[c["neighbourhood"]].unique()), config.INCIDENT_YEARS, config.MONTHS],
        names=keys,
    )
    actual = pd.MultiIndex.from_frame(t[keys])
    if len(expected.difference(actual)):
        raise ValueError("Incident table must include every neighbourhood/year/month, including zero months")
    category_cols = [c[k] for k in ("persons", "property", "other")]
    if set(category_cols).issubset(t.columns):
        categories = t[category_cols].apply(pd.to_numeric, errors="raise")
        if categories.isna().any().any() or (categories < 0).any().any():
            raise ValueError("Incident category counts must be present and nonnegative")
        if not (categories.sum(axis=1) == t[c["total"]]).all():
            raise ValueError("Incident categories do not sum to total")
    return t


def _validated_temperatures(table: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    c = config.TEMPERATURE_COLUMNS
    required = [c[k] for k in ("city", "year", "month", "day", "temperature")]
    absent = set(required) - set(table.columns)
    if absent:
        raise ValueError(f"Temperature table is missing columns: {sorted(absent)}")
    t = table.copy()
    t[c["year"]] = pd.to_numeric(t[c["year"]], errors="coerce")
    t = t[(t[c["city"]] == config.CITY) & t[c["year"]].isin(config.TEMPERATURE_YEARS)].copy()
    if t.empty:
        raise ValueError("No Chicago temperature observations in the configured historical years")
    for field in ("year", "month", "day"):
        name = c[field]
        t[name] = pd.to_numeric(t[name], errors="raise")
        if t[name].isna().any() or (t[name] % 1 != 0).any():
            raise ValueError("Temperature dates must contain integer year, month, and day values")
    dates = pd.to_datetime(
        {key: t[c[key]] for key in ("year", "month", "day")}, errors="coerce"
    )
    if dates.isna().any():
        raise ValueError("Temperature table contains an invalid calendar date")
    if dates.duplicated().any():
        raise ValueError("Temperature table contains duplicate Chicago daily observations")
    temp = pd.to_numeric(t[c["temperature"]], errors="coerce")
    valid = temp.notna() & temp.map(lambda value: math.isfinite(value)) & ~temp.isin(config.TEMPERATURE_SENTINELS)
    excluded = int((~valid).sum())
    t = t[valid].copy()
    t[c["temperature"]] = temp[valid]
    expected = pd.MultiIndex.from_product(
        [config.TEMPERATURE_YEARS, config.MONTHS], names=[c["year"], c["month"]]
    )
    coverage = pd.MultiIndex.from_frame(t[[c["year"], c["month"]]].drop_duplicates())
    if len(expected.difference(coverage)):
        raise ValueError("Temperature data needs valid observations for every historical year/month")
    return t, excluded


def calculate_best_months(temperatures: pd.DataFrame, incident_table: pd.DataFrame) -> pd.DataFrame:
    """Return twelve ranked months from supplied source tables, without API calls.

    Temperature is the daily-observation-weighted mean for each calendar month
    over the configured five years. Incidents are first summed across community
    areas for each year/month, then averaged over the three configured years.
    Lower min-max-normalized penalties are preferred. A constant input contributes
    zero, so a non-discriminating criterion cannot invent differences.
    """
    temp, excluded = _validated_temperatures(temperatures)
    incidents = _validated_incidents(incident_table)
    tc, ic = config.TEMPERATURE_COLUMNS, config.INCIDENT_COLUMNS
    month_col, temp_col, distance_col, incidents_col, score_col, rank_col = config.BEST_MONTHS_COLUMNS
    monthly_temp = temp.groupby(tc["month"])[tc["temperature"]].mean()
    yearly_city_totals = incidents.groupby([ic["year"], ic["month"]])[ic["total"]].sum()
    monthly_incidents = yearly_city_totals.groupby(level=ic["month"]).mean()
    result = pd.DataFrame({month_col: config.MONTHS})
    result[temp_col] = result[month_col].map(monthly_temp)
    result[distance_col] = (result[temp_col] - config.COMFORT_TEMP_F).abs()
    result[incidents_col] = result[month_col].map(monthly_incidents)
    weights = config.BEST_MONTHS_WEIGHTS
    if set(weights) != {"comfort", "incidents"} or any(
        not math.isfinite(weight) or weight < 0 for weight in weights.values()
    ) or not math.isclose(sum(weights.values()), 1.0):
        raise ValueError("Task 6 weights must be finite, nonnegative, and sum to one")
    result[score_col] = (
        weights["comfort"] * _minmax_penalty(result[distance_col])
        + weights["incidents"] * _minmax_penalty(result[incidents_col])
    )
    result = result.sort_values([score_col, month_col], kind="stable").reset_index(drop=True)
    result[rank_col] = range(1, len(result) + 1)
    result.attrs["temperature_rows_used"] = len(temp)
    result.attrs["temperature_rows_excluded"] = excluded
    result.attrs["incident_rows_used"] = len(incidents)
    result.attrs["scoring_rule"] = (
        "Lower is better: comfort weight times min-max-normalized absolute distance "
        "from comfort temperature, plus incident weight times min-max-normalized "
        "average city incident count; ties use calendar-month order."
    )
    result.attrs["weights"] = dict(weights)
    return result[list(config.BEST_MONTHS_COLUMNS)]


def best_months() -> pd.DataFrame:
    """Read the supplied local files and satisfy the shared Task 6 interface."""
    return calculate_best_months(
        pd.read_csv(config.TEMPERATURE_FILE),
        pd.read_parquet(config.NEIGHBOURHOOD_MONTH),
    )


def main() -> None:
    table = best_months()
    config.T6_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(config.T6_OUTPUT, index=False, float_format="%.6f")
    print(table.to_string(index=False, float_format=lambda value: f"{value:.3f}"))
    print(f"Saved {config.T6_OUTPUT}")


if __name__ == "__main__":
    main()
