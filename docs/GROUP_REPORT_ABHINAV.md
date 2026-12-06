# SafeStay: Chicago trip planner

Group 53, CS4371 Foundations of Big Data Management and Analytics, Fall 2026, Group Project 2. Team: Abhinav Shorie and Sarah. City: Chicago.

SafeStay helps a traveller choose when and where to stay in Chicago. It combines three years of police reported incident data (2022 to 2024), average temperatures, hotel prices from Xotelo, and attractions from OpenStreetMap. Python computes every number. Language models only read the request and write a short explanation, and a number check blocks any generated figure that is not in the data.

<!-- TABLE WIDTHS: 54,226,188 -->
| Task | What was built | Owner |
| --- | --- | --- |
| 1 | Download, clean and aggregate 764,131 incident rows with Spark into 77 neighbourhoods x 36 months | Abhinav |
| 2 | Monthly outlook (three ranked lists) and a grounded model summary for July and December | Abhinav |
| 3 | Model estimates with and without data for two models, compared with the real data | Abhinav |
| 4 | Hotel comparison with dated quotes, custom geography and nearby alternatives | Sarah |
| 5 | Local Streamlit chat and map assistant with validation and grounded answers | Sarah |
| 6 | Best months to visit from temperature and incident level | Abhinav |
| 7 | Hand labelled evaluation of twenty assistant requests | Abhinav (labels and run), Sarah (runner) |
| 8 | Attractions and neighbourhood rankings with checked summaries for March and July | Sarah |

## Models and checks used

The main model is openai/gpt-oss-120b through Groq. The second model for Task 3 is llama3.2 running locally through Ollama. All calls use temperature 0. Every model summary passes through the same number check (src/numcheck.py and src/grounded.py): each number in the text must occur in the supplied data, otherwise the model is asked again up to three times and then only the table is shown.

Sources: CONVENTIONS.md; outputs/t3_metrics.txt; outputs/t7_runs/20261205T235511914109Z-3df9e58b/t7_metrics.json.

<!-- PAGE -->
# Task 1: data sources and cleaning

Incidents: City of Chicago "Crimes, 2001 to Present" (dataset ijzp-q8t2) through the Socrata API, filtered to 2022-01-01 to 2024-12-31 and paged 50,000 rows at a time. Retrieved on 2026-12-01 between 15:38 and 15:59 US Central (16 pages, timestamps stored in cache/chicago_raw). Boundaries: City of Chicago community area polygons (dataset igwz-8jzy, 77 areas), retrieved 2026-12-01 at 16:05 US Central. Temperature: the supplied city_temperature.csv (Chicago daily observations, 2020 to 2024).

<!-- TABLE WIDTHS: 288,90,90 -->
| Cleaning step | Rows remaining | Removed |
| --- | ---: | ---: |
| Rows downloaded | 764,131 | |
| Duplicate ids dropped | 764,131 | 0 |
| Rows without a date dropped | 764,131 | 0 |
| Rows without a valid community area dropped | 763,034 | 1,097 |
| Rows without coordinates dropped | 753,590 | 9,444 |
| Rows outside the city bounding box dropped | 753,588 | 2 |
| Rows outside every community area polygon dropped | 751,392 | 2,196 |

The final table keeps 751,392 of 764,131 rows (98.3%). The bounding box (latitude 41.60 to 42.05, longitude -87.95 to -87.50) is only a cheap first filter, because that rectangle contains land outside the city. After a teammate flagged this, we added a polygon step: containment is decided by the team's own ray casting function (src/geo.py) against the 77 community area polygons, and an incident is kept only if its coordinate falls inside at least one.

## Reported area against coordinate

The neighbourhood of each incident is the community area reported by the dataset. For 16,965 retained rows (2.3%) the coordinate falls in a different community area than the reported one. We kept the reported area and disclose this count (outputs/t1_polygon_check.json). We did not investigate the cause, so area level counts carry this uncertainty.

Sources: outputs/t1_cleaning_log.json; outputs/t1_polygon_check.json; outputs/t1_summary.txt; cache/chicago_raw page timestamps.

<!-- PAGE -->
# Spark aggregation and Task 6: best months

## Spark processing

The pipeline runs in PySpark (src/t1_ingest.py to src/t1_summarise.py). Raw JSON pages are loaded into Parquet, cleaned (src/t1_clean.py), mapped to categories (src/t1_categorize.py) and aggregated (src/t1_summarise.py). Offence types map to three groups (src/categories.py). Persons: homicide, assault, battery, robbery, criminal sexual assault, sex offense, kidnapping, human trafficking, intimidation, stalking, offense involving children. Property: theft, burglary, motor vehicle theft, criminal damage, arson, criminal trespass, deceptive practice. Everything else is other. Counts after cleaning: persons 243,794, property 414,224, other 93,374 (total 751,392).

The summary table (outputs/neighbourhood_month.parquet) has one row per neighbourhood, year and month: 77 x 3 x 12 = 2,772 rows. Months without incidents are filled with zero, so the grid is complete. Columns are total, persons, property, other and the top three offence types. The script asserts that persons plus property plus other equals total in every row and that the table total equals the cleaned row count.

## Task 6: best months to visit


Method (src/best_months.py, outputs/t6_best_months.csv): average temperature for each calendar month uses every valid daily Chicago observation from 2020 to 2024 (values of -99 are excluded; none were found). Incident level is the city total for each year and month, averaged over 2022 to 2024. Score = 0.60 x min max scaled distance from 70 degrees Fahrenheit + 0.40 x min max scaled average incidents. Lower is better. The weights and the 70 degree target are a team choice, not a measured safety or comfort score.

Result: June ranks first (73.1 degrees, 22,005.7 average incidents, score 0.337), then September (68.6 degrees, 22,410.7, 0.341) and May (62.2 degrees, 21,351.0, 0.359). December ranks last (0.666). The aggregate used is 751,392 incidents over 36 months, after the polygon filter, and the ranking was recomputed from the supplied files by the submission checker.

## Interpretation

Monthly counts depend on month length and on reporting patterns, and temperature is only one reason to choose a month. This is a historical comparison, not a forecast. Because the weights are our own, a different split (for example 50 and 50) could reorder the close months, and the first three months are separated by only 0.022 in score.

Sources: outputs/neighbourhood_month.parquet; src/t1_*.py; src/categories.py; outputs/t6_best_months.csv; src/best_months.py; course temperature file.

<!-- PAGE -->
# Task 2: monthly outlook and grounded summary

Two months were summarised, July and December (outputs/t2_outlook_july.csv, t2_outlook_december.csv, t2_summary_july.md, t2_summary_december.md). For each month there are three lists of five neighbourhoods: the most reported incidents, the fewest, and the largest seasonal ratio (the month's average divided by the neighbourhood's yearly monthly average).

## Prompt

The system message (src/t2_run.py) reads: "You write short, traveler friendly summaries of reported police incident data for Chicago. Use only numbers that appear in the data. Say 'reported incidents', never 'dangerous' or 'safe'. Do not describe the people who live in an area. Mention every neighbourhood in all three lists. Write plain text with no markdown and no bold, and write percentages like 4.9%. Keep it under 180 words." The user message gives the month, defines month_avg, share_pct and seasonal_ratio, and attaches the verified CSV of the three lists.

## Number check

Every number in the summary, including numbers written as words, must occur in the supplied data or in a short allowed list (the years 2022 to 2024 and the count five). Unmatched numbers are named in a retry message, up to three attempts. If all fail, the summary is withheld and the table is shown. The check proves a number exists in the data. It cannot prove the number was attached to the right neighbourhood.

## Results

July: most reported incidents were in Austin (1125.7 a month on average), Near North Side (1090.0), Near West Side (942.3), Loop (915.3) and South Shore (775.7). Fewest were Edison Park, Burnside, Mount Greenwood, Forest Glen and Fuller Park. The largest rise over the neighbourhood's own yearly average was in Oakland (ratio 1.36), Armour Square, Loop, East Side and Montclare. The July summary passed the number check on the second attempt.

December: most were in Austin (968.0), Near North Side (846.7), Near West Side (838.7), South Shore (673.7) and Loop (654.3). Fewest were Edison Park, Burnside, Mount Greenwood, Forest Glen and Montclare. Seasonal ratios are mostly below 1 in December. The December summary passed on the first attempt.

Counts are raw reported incidents, not rates per resident or per visitor, so busy commercial areas such as the Loop and Near North Side rank high partly because of how many people are there.

Sources: outputs/t2_outlook_*.csv; outputs/t2_summary_*.md; src/t2_run.py; src/numcheck.py; src/grounded.py.

<!-- PAGE -->
# Task 3: model estimates with and without data

Each model was asked to rate all 77 neighbourhoods from 1 (fewest reported incidents) to 5 (most) and to estimate incidents per month, once with only the names and once with the real three year averages in the prompt. Metrics compare the answers with the real average for each neighbourhood (outputs/t3_metrics.txt, t3_comparison.csv, t3_llm_answers.json).

The system message (src/t3_lib.py) reads: "You estimate reported police incident levels for Chicago community areas. Reply with a JSON object: {"ratings": [{"neighbourhood": "NAME", "rating": 1 to 5, "incidents_per_month": number}, ...]}. Rating 1 means the fewest reported incidents and 5 the most. Include every neighbourhood from the list, spelled exactly as written." The user message lists the 77 names, and in the with data runs also the real averages.

<!-- TABLE WIDTHS: 128,70,70,80,70,50 -->
| Model | Prompt | Spearman | Top five overlap | Median error | Skipped / invented |
| --- | --- | ---: | ---: | ---: | ---: |
| gpt-oss-120b (Groq) | no data | 0.365 | 1 of 5 | 94.6% | 0 / 0 |
| gpt-oss-120b (Groq) | with data | 0.976 | 5 of 5 | 0.0% | 0 / 0 |
| llama3.2 (Ollama) | no data | 0.064 | 1 of 5 | 52.5% | 0 / 0 |
| llama3.2 (Ollama) | with data | 0.908 | 5 of 5 | 0.0% | 0 / 0 |

## Conclusion

Without data neither model ranks neighbourhoods reliably: Spearman correlation is 0.365 and 0.064, only one of the real top five is found, and the estimated counts are far off. With the real averages supplied, both models rank almost perfectly and reproduce the numbers. The assistant is therefore built to hand the model verified data and never to ask it to recall figures.

## Limits of this comparison

Llama's replies were valid JSON wrapped in an introductory sentence and a code fence. The shared parser rejects that, so the Task 3 code cuts the JSON out of the surrounding text, and the metrics file marks those runs. An earlier run on the table before the polygon filter gave different numbers (for example llama with data 0.883 with three neighbourhoods skipped), so the differences reflect both the data change and the parsing change and should not be read as model improvement. There is one run per prompt at temperature 0, so we have no estimate of run to run variation. The with data result mostly shows that models can copy numbers they are given.

Sources: outputs/t3_metrics.txt; outputs/t3_comparison.csv; outputs/t3_llm_answers.json; src/t3_lib.py; src/t3_run.py.

<!-- PAGE -->
# Task 7: evaluation of the assistant

Method: twenty requests, each in a fresh conversation. Abhinav wrote the expected seven field JSON and the expected behavior (answered, follow up or declined) by hand in docs/T7_Label_Worksheet.html before the final run, and the exported labels were frozen with a SHA 256 hash (outputs/t7_runs/20261205T235511914109Z-3df9e58b/human_labels_frozen.json). Hotel results used the bounded inventory limit of 20. The run used live sources or exact request cached responses, and the cache hits are recorded per request.

<!-- TABLE WIDTHS: 258,110,100 -->
| Measure | Passed / evaluated | Percent |
| --- | ---: | ---: |
| Behavior correct (answer, follow up, decline) | 20 / 20 | 100% |
| Follow up or decline correct | 11 / 11 | 100% |
| Number check passed (answered requests) | 9 / 9 | 100% |
| Field accuracy (seven fields) | 111 / 119 | 93.3% |
| Exact JSON match | 11 / 17 | 64.7% |

Three requests were declined before extraction and are excluded from extraction accuracy. Of the twenty, 9 were answered, 8 produced a follow up question and 3 were declined. Mean application time was 12.7 s and the final run made 20 API calls in total, because answers came from the saved cache. A cold run is slower and makes more calls: the earlier trial run took 15.3 s on average with 56 API calls.

## Failures (six extraction mismatches, no behavior errors)

- Preference wording (T7-03, 05, 07, 20): the model added or reworded preference strings, for example "near Millennium Park" and "cheaper" against the label "Millennium Park", or "comfortable" where the label had none. Exact string matching is stricter than a human reader would be.
- T7-07: the model resolved "next month" to month 1, where the label left month blank.
- T7-16: for the impossible date 2027-02-30 the model returned null for check in and month, while the label kept the stated date. The follow up behavior was still correct.
- T7-12 (most important): the request asked for two rooms. The model dropped it from the preferences, so the application searched with one room and answered with a one room price without saying so. The application supports one room only, and this silent drop is a real limitation.

Sources: outputs/t7_evaluation.csv; outputs/t7_runs/20261205T235511914109Z-3df9e58b/t7_metrics.json; docs/TASK7_EVALUATION.md.

<!-- PAGE -->
# Responsible use

- Incident data are police reported incidents. We never call an area safe or dangerous, and the prompts forbid it. Reporting levels depend on policing and reporting behavior, and the counts are not rates per resident or per visitor. A high count can mean a busy place, not a risky one.
- Neighbourhoods are community areas. Large commercial districts such as the Loop are not comparable with residential areas without more context, and ranking areas can reinforce stereotypes. No demographic fields are used, and the interface explains the criteria.
- About 2.3% of retained incidents (16,965 rows) have a coordinate in a different community area than the reported field, and 2,196 rows were removed for lying outside the city polygons. Both are disclosed instead of silently fixed.
- Model summaries are checked only for invented numbers. A valid number can still be attached to the wrong neighbourhood, and a sentence can make an unsupported qualitative claim. Summaries are always shown beside the source table.
- Task 3 shows that models guess poorly without data, so the application gives the model the verified table and never asks it to recall figures.
- Hotel prices are a retrieved subset, are valid only for the stated dates and retrieval time, and exclude unknown taxes and fees. Every price shows when it was retrieved. The app supports adults in one room and does not book anything. Attractions come from OpenStreetMap, which is incomplete.
- The assistant can silently ignore a request it cannot handle, such as two rooms (case T7-12). Users should read the displayed search dates, guests and price limit before relying on a result.
- The comfort weighting in Task 6 reflects our choice of 70 degrees Fahrenheit and a 60 to 40 split, not a universal definition of a good month.
- Privacy and secrets: no personal data about individuals is stored. API keys live in a local .env file that is not submitted, and .env.example is empty. Hotel, boundary and attraction data are used under their source terms (docs/DATA_SOURCES_AND_LICENSES.md), with OpenStreetMap attribution shown in the app.
- Cost and energy: results are cached, so repeated questions do not repeat model or API calls, and the free tier limits were respected with retries.

Sources: docs/DATA_SOURCES_AND_LICENSES.md; outputs/t1_polygon_check.json; outputs/t7_evaluation.csv; src/assistant.py.

<!-- PAGE -->
# Verification and limits

Automated tests: 221 tests and 12 subtests pass (pytest, run on 2026-12-05 after the final data rebuild). The tests cover the cache, geometry, hotel parsing, request validation, number check, Task 6 and the Task 7 scoring. Tests with test doubles do not count as live evidence.

Live evidence recorded in this repository: six actual application conversations (outputs/t5_transcripts.md, outputs/t5_acceptance.json) including missing field follow ups and an out of scope decline; March and July Task 8 summaries with verified model receipts and a passed number check; two Task 2 summaries; the Task 3 comparison; and the twenty request Task 7 evaluation. Each model call keeps a receipt (provider, model, request hash and response hash).

## Task 7 disclosure

Twenty requests is a small sample, and the wording of the requests was proposed by an AI assistant. Cases T7-04, T7-12, T7-19 and T7-20 exposed number check and routing problems in an earlier trial run (rounded numbers, added decimals, computed totals, and a missing rooms keyword). Those were fixed in the prompts and the router before the final run, and the labels were not changed to match results. The labeller had seen the earlier trial outputs before writing the final labels, so the evaluation is not fully blind. Labeling rules: a monthly incident or places question with a month stated needs nothing else; a neighbourhood recommendation needs a month; a hotel search needs a full date with year, nights and guests; an unsupported city or topic is declined; an impossible or past date is labelled as stated and expects a follow up.

## Limits that affect interpretation

- Reported incidents are police reports, not a visitor's personal risk. Population, visitors, area size, reporting practice and month length affect raw counts, and the scores do not adjust for them.
- Hotel coverage is a retrieved subset (60 properties for each of the two stays). Quotes change, and some places have no hotel within 1 km. In the July Task 8 output, Brooks Park and Edison Park appear in the top ten with 0 hotels within 1 km because the score rewards low incident counts.
- OpenStreetMap coverage and the duplicate handling are imperfect. Distances are straight line, not travel time.
- The number check tests membership in the data, so it cannot prove each sentence true.
- The application searches one room only, and the Task 7 evaluation found it can drop a request for two rooms without saying so.
- Task 3 and Task 7 each use a small, single run sample at temperature 0.
- The incident table is rebuilt with a polygon filter, but 2.3% of rows still disagree between reported area and coordinate.

Sources: outputs/t5_acceptance.json; outputs/t8_provenance_march.json; outputs/t8_provenance_july.json; docs/DEMO_GUIDE.md.

<!-- PAGE -->
# Appendix: AI use, contributions and tools

Development assistants are separate from the application's own Groq and Ollama calls, which are described in the prompt pages that follow. Each member's complete original chats are submitted as PDFs in ai_transcripts/.

<!-- TABLE WIDTHS: 100,200,168 -->
| Tool / member | Use and affected work | Checks and personal work |
| --- | --- | --- |
| Claude (Anthropic) / Abhinav | Planned the task split; explained and gave code in guided fragments for Tasks 1, 2, 3 and 6; debugged errors; proposed the polygon filter after Sarah flagged the bounding box issue; reviewed label consistency for Task 7; checked report numbers against the output files; helped run the final checks. | Abhinav wrote and chose every Task 7 label himself, ran the pipelines on his own machine and checked the outputs against the source files. |
| ChatGPT / Sarah | Rubric and conventions review; cache and geography; hotel and places code; app and assistant integration; tests; documentation; report builder; Task 6 integration helper. | Actual API outputs and automated checks are recorded. |
| ChatGPT parallel agents / Sarah | API research and implementation, geometry and cache review, data contract checks, integration checks and report production. | Development assistance only; no generated code is presented as unaided work. |
| OpenAI Codex / Sarah | Windows debugging, grounded request context, UTF-8 handling, tests, map review and report refresh. | 221 tests plus 12 subtests pass; model receipts retained. |

## Contributions

Abhinav: Task 1 (download, Spark cleaning, polygon check, categories, summary table), Task 2, Task 3, Task 6 (first version; the validated version is src/best_months.py), Task 7 labels and evaluation, the shared conventions file, and report sections for these tasks.

Sarah: Task 4, Task 5, Task 8, the shared cache and geometry code, the Task 7 evaluation runner, tests, and report sections for these tasks.

Shared: integration, the final data rebuild after the polygon filter, the final checks and this report.

## Other tools

Apache Spark (PySpark) for Task 1, Streamlit for the app, pytest for tests, and reportlab to build this PDF. No other AI or code completion tool is claimed.

Sources: assignment AI Use Disclosure; ai_transcripts/.
