"""SafeStay local Streamlit app. Run: streamlit run app.py"""
from __future__ import annotations

import calendar
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import pandas as pd
import streamlit as st

import config
from assistant import current_date, export_transcripts, new_conversation, process_message
from best_months import best_months
from cache import get_stats
from facts import load_saved_hotels, refresh_saved_prices
from grounded import grounded_summary
from llm import LLMError
from hotels import HotelService, hotel_frame, nearby_hotels, write_hotel_outputs
from outlook import outlook, top_lists
from places import PlacesService, rank_places


st.set_page_config(page_title="SafeStay | Chicago", page_icon="🏙️", layout="wide")
st.markdown("""<style>
    .stApp {background: #f7f9fc;}
    [data-testid="stSidebar"] {background: #edf2f9;}
    h1, h2, h3 {color: #152b4a;}
    div[data-testid="stMetric"] {background: white; border: 1px solid #dce4f1; padding: 16px; border-radius: 12px;}
    .block-container {padding-top: 2rem; max-width: 1320px;}
</style>""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def cached_outlook(month, data_mtime):
    return outlook(month), top_lists(outlook(month))


@st.cache_data(show_spinner=False)
def cached_months(data_mtime, temperature_mtime):
    return best_months()


@st.cache_data(show_spinner=False)
def cached_attractions(offline):
    service = PlacesService(offline=offline)
    return service.attractions(), service.sources, service.warnings


def source_caption(price_context=None):
    st.caption(config.SOURCE_INCIDENTS)
    if price_context:
        query = price_context.get("query", {})
        st.caption(f"Hotel source: Xotelo (or explicitly identified backup), USD, "
                   f"{query.get('check_in')} to {query.get('check_out')}, "
                   f"{query.get('guests')} adult guests, {query.get('rooms', config.HOTEL_ROOMS)} room. "
                   "Each quote carries its own retrieved_at, cache status, and age. "
                   "Taxes and mandatory fees are not confirmed.")
        displayed = refresh_saved_prices(price_context)
        priced = [row for row in displayed.get("hotels", []) if row.get("cheapest_nightly") is not None]
        stamps = sorted({row["retrieved_at"] for row in priced if row.get("retrieved_at")})
        ages = [row["age_seconds"] for row in priced if row.get("age_seconds") is not None]
        if stamps:
            age_text = f"{min(ages) / 3600:.2f} to {max(ages) / 3600:.2f} hours old" if ages else "age unavailable"
            st.caption(f"Price receipts: {stamps[0]} to {stamps[-1]} · {age_text}. "
                       "Saved or reused views are cached; the Hotels page identifies a fresh live acquisition.")


def table_with_source(title, rows, price_context=None):
    st.subheader(title)
    frame = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if frame.empty:
        st.info("No qualifying records are available for these settings.")
    else:
        st.dataframe(frame, hide_index=True, width="stretch")
    source_caption(price_context)


def show_hotel_result(result, freshly_searched=False):
    result = result if freshly_searched else refresh_saved_prices(result)
    rows, query = result["hotels"], result["query"]
    priced = [row for row in rows if row.get("cheapest_nightly") is not None]
    cols = st.columns(3)
    cols[0].metric("Hotels in this search", len(rows))
    cols[1].metric("Hotels with returned quotes", len(priced))
    cols[2].metric("Nightly budget", f"${query['max_price_per_night']:,.2f}")
    for label, row in (("Cheapest within budget", result.get("cheapest")),
                       ("Cheapest outside the five areas with most reported incidents", result.get("cheapest_outside_top5"))):
        if row:
            st.success(f"{label}: {row['hotel']} · {row['neighbourhood']} · "
                       f"${row['cheapest_nightly']:,.2f}/night via {row['cheapest_site']} · "
                       f"${row['total_stay']:,.2f} quoted stay total")
            age = row.get("age_seconds")
            age_text = f"{age / 3600:.2f} hours" if age is not None else "unknown"
            st.caption(f"Retrieved {row.get('retrieved_at')} · "
                       f"{'cached' if row.get('from_cache') else 'live acquisition'} · age {age_text}.")
        else:
            st.info(f"{label}: no qualifying returned quote.")
    table_with_source("Hotel prices by booking site", hotel_frame(rows), result)
    if result["warnings"]:
        with st.expander("Coverage and availability notes"):
            for warning in result["warnings"]:
                st.write(warning)
    if rows:
        selected = st.selectbox("Choose a hotel for every alternative within 2 km", rows,
                                format_func=lambda row: row["hotel"], key="nearby_selected")
        alternatives = nearby_hotels(rows, selected["hotel_key"])
        table_with_source("Nearby alternatives, cheapest first", hotel_frame(alternatives), result)
        st.caption("Distances use our haversine implementation. Alternatives are drawn from the fetched hotel inventory; unavailable prices remain blank.")
    return result


def chat_page(offline, hotel_limit):
    st.title("Plan a Chicago stay")
    st.write("Ask about reported-incident patterns, hotel prices, places to visit, or the best month to travel.")
    st.caption("This is a search and comparison assistant. Reported incidents do not measure a visitor’s personal risk.")
    state = st.session_state.setdefault("conversation", new_conversation())
    left, right = st.columns([1, 4])
    if left.button("New conversation", width="stretch"):
        st.session_state.conversation = new_conversation()
        st.rerun()
    with right.expander("Example requests"):
        st.write('“Which areas had more reported incidents in July?”')
        st.write('“When is the best month to visit Chicago?”')
        st.write('“What are the best places to visit in July?”')
        st.write('“Find a hotel in Chicago.” Then supply the exact dates, nights, adults and budget when asked.')
    if not os.environ.get("GROQ_API_KEY"):
        st.info("Live language extraction needs GROQ_API_KEY configured on the server. "
                "Exact cached model requests can still work. The hotel, map and data pages use the available factual data.")
    for message in state["messages"]:
        with st.chat_message(message["role"]):
            st.write(message["content"])
            if message["role"] == "assistant":
                if message.get("facts"):
                    with st.expander("Sources and verified facts for this answer"):
                        st.json(message["facts"])
                    st.caption("Source: the verified data shown above. Hotel facts include exact stay dates and quote retrieval times.")
                else:
                    st.caption("Source: your request and the application's supported scope and input rules.")
                metadata = message.get("llm_metadata", {})
                if metadata.get("provider"):
                    st.caption(f"Model: {metadata.get('provider')} / {metadata.get('model', 'request extraction')} · "
                               f"{'cached model response' if metadata.get('from_cache') else 'model response'}")
                if metadata.get("warning"):
                    st.warning(metadata["warning"])
    if state.get("last_tables"):
        with st.expander("Verified result tables", expanded=True):
            for title, rows in state["last_tables"].items():
                table_with_source(title, rows, state.get("hotel_result"))
    text = st.chat_input("Ask about Chicago…")
    if text:
        with st.spinner("Collecting your request and checking source data…"):
            process_message(state, text, offline=offline, hotel_limit=hotel_limit)
        st.rerun()


def hotel_page(offline, hotel_limit):
    st.title("Compare hotel prices")
    st.write("Enter an exact stay to compare the nightly rates returned by each booking site.")
    fresh = False
    with st.form("hotel_search"):
        cols = st.columns(4)
        arrival = cols[0].date_input("Check-in", value=None, min_value=current_date())
        nights = cols[1].number_input("Nights", min_value=1, max_value=config.HOTEL_MAX_NIGHTS, value=2)
        guests = cols[2].number_input("Adult guests, one room", min_value=1, max_value=config.HOTEL_MAX_GUESTS, value=2)
        budget = cols[3].number_input("Nightly budget (USD)", min_value=1.0, value=config.APP_DEFAULT_BUDGET, step=25.0)
        refresh = st.checkbox("Refresh live rates for these dates; use matching cached prices if unavailable", value=False, disabled=offline)
        submit = st.form_submit_button("Search hotels", type="primary")
    if submit:
        if arrival is None:
            st.warning("Choose an exact future check-in date first.")
        else:
            progress = st.progress(0, text="Loading Chicago hotel inventory…")
            try:
                with st.spinner("Retrieving dated quotes with the shared API cache…"):
                    excluded = outlook(arrival.month).nlargest(config.TOP_NEIGHBOURHOODS, "month_avg")["neighbourhood"].tolist()
                    result = HotelService(offline=offline).search(
                        arrival.isoformat(), int(nights), int(guests), budget, top5_ids=excluded,
                        limit=hotel_limit, force_refresh=refresh,
                        progress=lambda index, count, name: progress.progress(index / max(count, 1), text=name))
                    st.session_state.hotel_result = result
                    fresh = True
            except (ValueError, RuntimeError, OSError) as exc:
                st.error(str(exc))
            progress.empty()
    saved_cols = st.columns(2)
    for column, month in zip(saved_cols, (3, 7)):
        if column.button(f"Open saved {calendar.month_name[month]} example", width="stretch"):
            result = load_saved_hotels(month)
            if result:
                st.session_state.hotel_result = result
            else:
                st.info("That example has not been prepared yet.")
    result = st.session_state.get("hotel_result")
    if result:
        shown = show_hotel_result(result, fresh)
        if st.button("Export this search as Task 4 outputs"):
            write_hotel_outputs(shown)
            st.success("Saved t4_hotels.csv, t4_nearby.csv and their source metadata in outputs/.")


def map_page(offline):
    st.title("Places and neighbourhoods")
    st.write("Explore OpenStreetMap places with the chosen month's reported-incident context and dated hotel quotes.")
    cols = st.columns(3)
    month = cols[0].selectbox("Month", config.MONTHS, index=6, format_func=lambda m: calendar.month_name[m])
    budget = cols[1].number_input("Map nightly budget (USD)", min_value=1.0, value=config.APP_DEFAULT_BUDGET, step=25.0)
    preference = cols[2].selectbox("Places to include", ("All categories", "museums", "galleries", "parks", "viewpoints", "zoos", "aquariums"))
    result = st.session_state.get("hotel_result")
    if not result or result["query"].get("month") != month:
        result = load_saved_hotels(month)
    else:
        result = refresh_saved_prices(result)
    hotel_rows = result["hotels"] if result else []
    if result:
        q = result["query"]
        st.info(f"Hotel context: saved quotes for {q['check_in']} to {q['check_out']}, {q['guests']} adult guests. "
                "These prices apply to that stay only. Use the Hotels page for different dates.")
    else:
        st.info("No dated hotel search is available for this month. Attraction and incident data can be shown; search hotels to add price and stay recommendations.")
    try:
        with st.spinner("Loading cached map data and calculating neighbourhood context…"):
            attractions, sources, warnings = cached_attractions(offline)
            monthly, _ = cached_outlook(month, config.NEIGHBOURHOOD_MONTH.stat().st_mtime_ns)
            ranked = rank_places(attractions, hotel_rows, monthly, month, budget,
                                 () if preference == "All categories" else (preference,))
    except (RuntimeError, ValueError, OSError) as exc:
        st.error("Attraction data could not be loaded from Overpass or its cache. "
                 "Prepare the Task 8 cache using the README instructions.")
        source_caption(result)
        return
    mapped_hotels = [{"lat": row["lat"], "lon": row["lon"], "color": config.MAP_HOTEL_COLOR}
                     for row in hotel_rows if row.get("cheapest_nightly") is not None and row["cheapest_nightly"] <= budget]
    mapped_places = [{"lat": row["lat"], "lon": row["lon"], "color": config.MAP_ATTRACTION_COLOR}
                     for row in ranked["attractions"] if row.get("matches_preferences")]
    st.caption("🔵 Hotels with returned quotes within the budget  ·  🟠 OpenStreetMap places")
    map_frame = pd.DataFrame(mapped_hotels + mapped_places)
    if not map_frame.empty:
        st.map(map_frame, latitude="lat", longitude="lon", color="color",
               size=config.MAP_MARKER_SIZE, zoom=config.MAP_DEFAULT_ZOOM, height=config.MAP_HEIGHT)
    st.caption(f"{config.OSM_ATTRIBUTION} · [Copyright and license]({config.OSM_COPYRIGHT_URL}). "
               "Base map tiles are provided by Streamlit's map provider.")
    source_caption(result)
    stamps = sorted({str(row.get("retrieved_at")) for row in attractions})
    st.caption("Attractions retrieved: " + "; ".join(stamps))
    table_with_source("Top 10 places to visit", ranked["top_attractions"], result)
    st.caption(f"Place source: OpenStreetMap Overpass · {config.OSM_ATTRIBUTION}")
    table_with_source("Top 5 neighbourhoods for this stay", ranked["top_neighbourhoods"], result)
    with st.expander("Ranking method, full neighbourhood table and limitations"):
        st.json(ranked["scoring"])
        st.dataframe(pd.DataFrame(ranked["neighbourhoods"]), hide_index=True, width="stretch")
        for warning in warnings + ranked["warnings"]:
            st.write(warning)
        st.write("OSM way/relation centers are representative coordinates. Counts are not adjusted for population, visitors, area size or reporting differences.")


def months_page():
    st.title("When to visit Chicago")
    data = cached_months(config.NEIGHBOURHOOD_MONTH.stat().st_mtime_ns, config.TEMPERATURE_FILE.stat().st_mtime_ns)
    top = data.head(3)
    for column, (_, row) in zip(st.columns(3), top.iterrows()):
        column.metric(calendar.month_name[int(row["month"])], f"{row['avg_temp_f']:.1f} °F",
                      help="Average daily Chicago temperature from the supplied 2020–2024 file.")
    st.caption(config.SOURCE_TEMPERATURE + "; " + config.SOURCE_INCIDENTS)
    st.write("The score combines normalized distance from 70 °F with normalized reported-incident averages. Lower is better. "
             "This is a transparent planning preference, not a personal-risk prediction.")
    table_with_source("Monthly comparison", data.round(4))
    st.caption(config.SOURCE_TEMPERATURE + f". Scoring weights: {config.BEST_MONTHS_WEIGHTS}.")


def outlook_page(offline):
    st.title("Monthly reported-incident outlook")
    month = st.selectbox("Incident month", config.MONTHS, index=6, format_func=lambda m: calendar.month_name[m])
    with st.spinner("Reading the processed incident table…"):
        monthly, selected = cached_outlook(month, config.NEIGHBOURHOOD_MONTH.stat().st_mtime_ns)
    st.write("Compare historical reported counts and seasonal changes. These counts do not measure individual visitor risk.")
    labels = {"most_incidents": "Five areas with the most reported incidents",
              "largest_seasonal_increase": "Five largest seasonal increases",
              "fewest_incidents": "Five areas with the fewest reported incidents"}
    for group, label in labels.items():
        table_with_source(label, selected[selected["list"] == group].drop(columns=["list"]))
    st.caption("month_avg is the three-year mean for the selected calendar month; share_pct is its share of the city total; "
               "seasonal_ratio compares it with the area's average over all months. Persons/property columns are category averages.")
    if st.button("Generate a checked explanation of this outlook"):
        from assistant import ANSWER_SYSTEM
        data = json.dumps({"month": month, "historical_years": list(config.INCIDENT_YEARS),
                           "source": config.SOURCE_INCIDENTS, "rows": selected.to_dict("records")})
        try:
            with st.spinner("Checking the explanation against the source rows…"):
                summary, attempts = grounded_summary(
                    ANSWER_SYSTEM, "Explain the monthly outlook from these rows.", data,
                    offline=offline, max_tokens=config.LLM_MAX_OUTPUT_TOKENS,
                    timeout=config.LLM_TIMEOUT_SECONDS, allow_fallback=True)
            if summary:
                st.write(summary)
                source_caption()
            else:
                st.info("The explanation did not pass the numerical check. The source tables above remain available.")
        except LLMError as exc:
            st.info(str(exc))
    with st.expander("All community areas for this month"):
        st.dataframe(monthly.round(3), hide_index=True, width="stretch")
        source_caption()


def setup_page():
    st.title("Data & setup")
    st.write("Run this app locally. Keep credentials in the server environment or the git-ignored .env file; no key is entered in this interface.")
    checks = {"Processed incident table": config.NEIGHBOURHOOD_MONTH.exists(),
              "Temperature file": config.TEMPERATURE_FILE.exists(),
              "Groq key configured": bool(os.environ.get("GROQ_API_KEY")),
              "Optional backup hotel key configured": bool(os.environ.get("SERPAPI_KEY"))}
    st.dataframe(pd.DataFrame([{"Dependency": name, "Ready": value} for name, value in checks.items()]), hide_index=True)
    st.caption("Source: local file availability and credential presence checks. Credential values are never displayed.")
    st.subheader("Application evidence")
    st.write("Actual chat conversations are recorded locally. Export them after completing the required conversations. "
             "This file does not replace your complete ChatGPT and Claude development-chat PDFs.")
    if st.button("Export recorded application conversations"):
        try:
            path = export_transcripts()
            st.success(f"Saved {path.name}.")
        except ValueError as exc:
            st.info(str(exc))
    st.subheader("Verification")
    st.code("python -m pytest -q\npython src/submission_check.py", language="bash")
    st.write("The submission checker reports missing evidence and manual requirements. Passing automated checks does not verify attendance or complete AI transcripts.")
    with st.expander("API cache activity in this app process"):
        st.json(get_stats())
    if st.button("Reload in-memory data views"):
        st.cache_data.clear()
        st.success("The view cache was cleared. Persistent API responses are still available.")


with st.sidebar:
    st.title("SafeStay")
    st.caption("CHICAGO · GROUP 53")
    page = st.radio("Explore", ("Chat", "Monthly outlook", "Hotels", "Map & places", "Best months", "Data & setup"))
    offline = st.toggle("Use saved API responses only", value=False)
    demo_subset = st.toggle("Short live-demo hotel search", value=False,
                            help="The rubric allows a smaller live-demo search. Full deliverables still need at least 50 hotels.")
    st.caption("Reported incidents are context, not a guarantee about safety.")
hotel_limit = config.HOTEL_DEMO_LIMIT if demo_subset else config.HOTEL_DEFAULT_LIMIT

if not config.NEIGHBOURHOOD_MONTH.exists() and page != "Data & setup":
    st.error("The processed incident table is missing. Follow the Task 1 setup instructions or restore Abhinav's output.")
elif page == "Chat":
    chat_page(offline, hotel_limit)
elif page == "Hotels":
    hotel_page(offline, hotel_limit)
elif page == "Monthly outlook":
    outlook_page(offline)
elif page == "Map & places":
    map_page(offline)
elif page == "Best months":
    months_page()
else:
    setup_page()
