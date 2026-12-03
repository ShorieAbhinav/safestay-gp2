# Data sources, attribution and service boundaries

Documentation reviewed on December 2, 2026. This is a record of sources and project behavior, not a claim that a service guarantees data accuracy or permanent free availability.

## OpenStreetMap

Attraction coordinates, names and tags are © OpenStreetMap contributors and are available under the Open Database License (ODbL). Attribution is shown on the map and in Task 8 outputs. The cached OSM data and OSM-derived attraction tables retain that attribution; distributing them does not remove the original license conditions.

- Copyright and attribution: https://www.openstreetmap.org/copyright
- ODbL: https://opendatacommons.org/licenses/odbl/1-0/
- Primary read-only Overpass service: https://overpass-api.de/api/interpreter
- Public-instance documentation: https://wiki.openstreetmap.org/wiki/Overpass_API

The app uses small bounded queries, an identifying User-Agent and a persistent response cache. A fallback public Overpass endpoint is configured for ordinary availability failures and is identified if used. No Nominatim geocoder or paid map account is required. Streamlit's map uses its map-tile provider; source data and base-map tiles are different services.

## Chicago open data

- Police reported incidents: https://data.cityofchicago.org/resource/ijzp-q8t2.json
- Community areas: https://data.cityofchicago.org/resource/igwz-8jzy.geojson
- Portal: https://data.cityofchicago.org/

This is a student application derived from City of Chicago data, not an official city service or an endorsement by the City. The application transforms the incident data and cannot guarantee completeness, timeliness or fitness for a travel decision. The original incident download receipts should be retained by the member who ran Task 1. The supplied snapshot's derived Parquet was structurally verified; that does not establish every raw row's correctness.

## Hotel quotes

Xotelo's documented free endpoint supplies per-room, per-night booking-site quotes. No reservation, payment, credential harvesting or booking-page scraping is performed by this project. The code retains provider response dates, its own receipt time, occupancy, room count and currency, and treats unknown taxes/fees as unknown.

- Xotelo documentation: https://xotelo.com/
- Optional SerpApi Google Hotels reference: https://serpapi.com/google-hotels-api

The optional backup requires the member's own account/key and is not a reason to enter payment details. Verify any free quota in the provider's console before using it. A provider's listed price is not a confirmed booking.

## Language model

The required main provider/model is Groq / `openai/gpt-oss-120b`, following the assignment. Every call uses a system message, a user data message, temperature zero and the shared response cache. Private keys are never submitted in prompts or shown in the app.

- Groq API compatibility: https://console.groq.com/docs/openai
- Groq Services Agreement: https://console.groq.com/docs/legal/services-agreement

Follow the provider's current account terms, rate limits and model availability. The optional OpenRouter backup is restricted in the code to an explicitly configured free model and identified when used. The app is educational: it does not make legal, financial, housing-eligibility or law-enforcement decisions, and the neighbourhood preference score is not a personal-risk estimate.

## Course-provided data and development assistance

`data/city_temperature.csv` came from the supplied course dataset ZIP. Use it within the course's permitted purpose; no broader third-party license is inferred from the upload.

ChatGPT assisted with Sarah's development and verification. Complete development-chat PDFs and each member's own verification details must accompany the final report. Tests using fake responses are isolated in `tests/`; they are not API observations, Task 3 comparisons, Task 5 live conversations or Task 7 evaluation results.
