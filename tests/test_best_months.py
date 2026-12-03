"""Behaviour checks for Task 6 aggregation, data gaps, and score interpretation."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import config
from best_months import best_months, calculate_best_months


def source_tables():
    temperature_rows = []
    for year in config.TEMPERATURE_YEARS:
        for month in config.MONTHS:
            temperature_rows.append({"City": config.CITY, "Year": year, "Month": month, "Day": 1, "AvgTemperature": 70 if month == 6 else 40})
    incident_rows = []
    for year in config.INCIDENT_YEARS:
        for month in config.MONTHS:
            for area, total in (("AREA A", 10 if month == 6 else 40), ("AREA B", 20 if month == 6 else 60)):
                incident_rows.append({"neighbourhood": area, "year": year, "month": month, "total": total})
    return pd.DataFrame(temperature_rows), pd.DataFrame(incident_rows)


def test_city_totals_are_summed_before_years_are_averaged():
    temp, incidents = source_tables()
    result = calculate_best_months(temp, incidents)
    june = result[result.month == 6].iloc[0]
    assert june.avg_incidents == 30
    assert june.avg_temp_f == 70
    assert june.distance_from_70f == 0
    assert june['rank'] == 1
    assert june.score == 0
    assert len(result) == 12


def test_missing_zero_count_neighbourhood_month_is_not_silently_averaged():
    temp, incidents = source_tables()
    with pytest.raises(ValueError, match="including zero months"):
        calculate_best_months(temp, incidents.iloc[1:])


def test_duplicate_incident_keys_are_rejected():
    temp, incidents = source_tables()
    with pytest.raises(ValueError, match="duplicate"):
        calculate_best_months(temp, pd.concat([incidents, incidents.iloc[:1]], ignore_index=True))


def test_missing_temperature_month_cannot_create_a_complete_ranking():
    temp, incidents = source_tables()
    with pytest.raises(ValueError, match="every historical year/month"):
        calculate_best_months(temp[temp.Month != 1], incidents)


def test_temperature_sentinel_is_excluded_not_interpreted_as_extreme_cold():
    temp, incidents = source_tables()
    bad = temp.iloc[0].to_dict()
    bad.update(Day=2, AvgTemperature=-99)
    result = calculate_best_months(pd.concat([temp, pd.DataFrame([bad])]), incidents)
    assert result[result.month == 1].iloc[0].avg_temp_f == 40
    assert result.attrs['temperature_rows_excluded'] == 1


def test_daily_observations_have_equal_weight_and_other_cities_are_ignored():
    temp, incidents = source_tables()
    extra = pd.DataFrame([
        {"City": config.CITY, "Year": config.TEMPERATURE_YEARS[0], "Month": 6, "Day": 2, "AvgTemperature": 100},
        {"City": "Seattle", "Year": config.TEMPERATURE_YEARS[0], "Month": 6, "Day": 2, "AvgTemperature": -10},
    ])
    result = calculate_best_months(pd.concat([temp, extra]), incidents)
    assert result[result.month == 6].iloc[0].avg_temp_f == 75


def test_constant_criteria_are_zero_and_ties_use_calendar_order():
    temp, incidents = source_tables()
    temp['AvgTemperature'] = 70
    incidents['total'] = 0
    result = calculate_best_months(temp, incidents)
    assert result.month.tolist() == list(config.MONTHS)
    assert result.score.tolist() == [0.0] * 12
    assert result['rank'].tolist() == list(range(1, 13))


def test_real_supplied_sources_match_contract_and_total():
    table = best_months()
    assert list(table.columns) == list(config.BEST_MONTHS_COLUMNS)
    assert len(table) == 12
    assert set(table.month) == set(config.MONTHS)
    assert (table.distance_from_70f >= 0).all()
    assert table.score.between(0, 1).all()
    assert table.avg_incidents.sum() == pytest.approx(753588 / 3)
    assert table.attrs['temperature_rows_used'] == 1827
