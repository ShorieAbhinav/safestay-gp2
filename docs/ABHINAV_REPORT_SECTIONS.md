# Abhinav's report sections (Tasks 1, 2, 3, 6, 7)

Group 53, Chicago, CS4371 Group Project 2. Every number below comes from the files named in its source line. Items marked CONFIRM need Abhinav's own confirmation before submission.

## 1. Data sources and cleaning (Task 1)

Incidents: City of Chicago "Crimes, 2001 to Present" (dataset ijzp-q8t2) through the Socrata API, filtered to 2022-01-01 to 2024-12-31, paged 50,000 rows at a time ordered by id. Retrieved on 2026-12-01 between 15:38 and 15:59 US Central (16 pages, timestamps stored in cache/chicago_raw). Boundaries: City of Chicago community area polygons (dataset igwz-8jzy, 77 areas), retrieved 2026-12-01 at 16:05 US Central. Temperature: the supplied city_temperature.csv (Chicago daily observations, 2020 to 2024).

Cleaning steps and row counts (outputs/t1_cleaning_log.json):

| Step | Rows remaining | Removed |
|---|---:|---:|
| Rows downloaded | 764,131 | |
| Duplicate ids dropped | 764,131 | 0 |
| Rows without a date dropped | 764,131 | 0 |
| Rows without a valid community area dropped | 763,034 | 1,097 |
| Rows without coordinates dropped | 753,590 | 9,444 |
| Rows outside the city bounding box dropped | 753,588 | 2 |
| Rows outside every Chicago community area polygon dropped | 751,392 | 2,196 |

The final table keeps 751,392 of 764,131 rows (98.3%). The bounding box (latitude 41.60 to 42.05, longitude minus 87.95 to minus 87.50) is only a cheap first filter, because that rectangle contains land outside the city. Containment is decided by the team's own ray casting function (src/geo.py), run against the 77 community area polygons. An incident is kept only if its coordinate falls inside at least one polygon.

The neighbourhood of each incident is the community area reported by the dataset. For 16,965 retained rows (2.3%) the coordinate falls in a different community area than the one reported. We kept the reported area and disclose this count (outputs/t1_polygon_check.json). We did not investigate the cause.

Sources: outputs/t1_cleaning_log.json, outputs/t1_polygon_check.json, outputs/t1_summary.txt, cache/chicago_raw page timestamps.

## 2. Spark processing

The pipeline runs in PySpark (src/t1_ingest.py to src/t1_summarise.py). Raw JSON pages are loaded into Parquet, cleaned (src/t1_clean.py), mapped to categories (src/t1_categorize.py) and aggregated (src/t1_summarise.py).

Category mapping (src/categories.py): offence types are mapped to three groups. Crimes against persons: homicide, assault, battery, robbery, criminal sexual assault, sex offense, kidnapping, human trafficking, intimidation, stalking, offense involving children. Crimes against property: theft, burglary, motor vehicle theft, criminal damage, arson, criminal trespass, deceptive practice. Everything else is "other". Counts after cleaning: persons 243,794, property 414,224, other 93,374 (total 751,392).

The summary table (outputs/neighbourhood_month.parquet) has one row per neighbourhood, year and month: 77 neighbourhoods times 3 years times 12 months equals 2,772 rows. Months with no incidents are filled with zero, so the grid is complete. Columns: total, persons, property, other and the top three offence types. The script asserts that persons plus property plus other equals total in every row and that the table total equals the cleaned row count.

## 3. Prompts and checks

All model calls use temperature 0. The main model is openai/gpt-oss-120b through Groq with reasoning effort set to low. The second provider is llama3.2 running locally through Ollama.

Task 2 prompt (src/t2_run.py, system message): "You write short, traveler friendly summaries of reported police incident data for Chicago. Use only numbers that appear in the data. Say 'reported incidents', never 'dangerous' or 'safe'. Do not describe the people who live in an area. Mention every neighbourhood in all three lists. Write plain text with no markdown and no bold, and write percentages like 4.9%. Keep it under 180 words." The user message gives the month and defines month_avg, share_pct and seasonal_ratio, followed by the verified CSV of three lists of five neighbourhoods.

Number check (src/numcheck.py, src/grounded.py): every number in the summary, including numbers written as words, must occur in the supplied data or an allowed list (the years 2022 to 2024 and the count five). If it does not, the model is told which numbers were not in the data and asked again, up to three attempts. If all attempts fail, the summary is withheld and only the table is shown. The check proves a number exists in the data. It cannot prove the number was attached to the right neighbourhood.

Task 3 prompt (src/t3_lib.py, system message): "You estimate reported police incident levels for Chicago community areas. Reply with a JSON object: {"ratings": [{"neighbourhood": "NAME", "rating": 1 to 5, "incidents_per_month": number}, ...]}. Rating 1 means the fewest reported incidents and 5 the most. Include every neighbourhood from the list, spelled exactly as written." The user message lists the 77 neighbourhood names. In the "with data" runs it also contains the real average reported incidents per month for 2022 to 2024.

## 4. Task 2 results

Two months were summarised: July and December (outputs/t2_outlook_july.csv, t2_outlook_december.csv, t2_summary_july.md, t2_summary_december.md). The three lists for each month are the five neighbourhoods with the most reported incidents, the five with the fewest, and the five with the largest seasonal ratio.

July: most reported incidents were in Austin (1125.7 a month on average), Near North Side (1090.0), Near West Side (942.3), Loop (915.3) and South Shore (775.7). Fewest were Edison Park, Burnside, Mount Greenwood, Forest Glen and Fuller Park. The largest rise over the neighbourhood's yearly average was in Oakland (ratio 1.36), Armour Square, Loop, East Side and Montclare. The July summary passed the number check on the second attempt and the December summary on the first.

December: most were in Austin (968.0), Near North Side (846.7), Near West Side (838.7), South Shore (673.7) and Loop (654.3). Fewest were Edison Park, Burnside, Mount Greenwood, Forest Glen and Montclare. Seasonal ratios are mostly below 1 in December.

## 5. Task 3: language model estimates with and without data

Method: each model was asked to rate all 77 neighbourhoods from 1 to 5 and estimate incidents per month, once with only the names and once with the real averages in the prompt. Metrics compare against the real three year monthly average per neighbourhood (outputs/t3_metrics.txt, t3_comparison.csv, t3_llm_answers.json).

| Model | Prompt | Spearman | Top five overlap | Median error | Skipped / invented |
|---|---|---:|---:|---:|---:|
| gpt-oss-120b (Groq) | no data | 0.365 | 1 of 5 | 94.6% | 0 / 0 |
| gpt-oss-120b (Groq) | with data | 0.976 | 5 of 5 | 0.0% | 0 / 0 |
| llama3.2 (Ollama) | no data | 0.064 | 1 of 5 | 52.5% | 0 / 0 |
| llama3.2 (Ollama) | with data | 0.908 | 5 of 5 | 0.0% | 0 / 0 |

Conclusion: without data neither model ranks neighbourhoods reliably and both miss the real top five, with large errors in the estimated counts. With the real averages supplied, both rank almost perfectly and reproduce the numbers. An assistant should therefore be given the data and should not be asked to recall it.

Notes for honest interpretation. Llama's replies were valid JSON wrapped in an introductory sentence and a code fence. The shared parser rejects that, so the Task 3 code cuts the JSON out of the surrounding text, and the metrics file marks those runs. An earlier run on the table before the polygon filter gave different numbers (for example Llama with data 0.883 and three neighbourhoods skipped), so the differences reflect both the data change and the parsing change and should not be read as model improvement. One run per prompt at temperature 0 means we have no estimate of run to run variation.

## 6. Task 6: best months to visit

Method (src/best_months.py, outputs/t6_best_months.csv): for each calendar month, average temperature uses every valid daily Chicago observation from 2020 to 2024 (values of minus 99 excluded, none found). Incident level is the city total for each year and month, averaged over 2022 to 2024. Score equals 0.60 times the min max scaled distance from 70 degrees Fahrenheit plus 0.40 times the min max scaled average incidents. Lower is better. The weights are a team choice, not a measured safety score.

Result: June ranks first (73.1 degrees, 22,005.7 average incidents, score 0.337), then September (68.6 degrees, 22,410.7, 0.341) and May (62.2 degrees, 21,351.0, 0.359). December ranks last (0.666). Monthly counts are affected by month length and reporting patterns. This is a historical comparison, not a forecast.

## 7. Task 7: evaluation of the assistant

Method: twenty requests in fresh conversations. Abhinav wrote the expected seven field JSON and the expected behavior (answered, follow up or declined) by hand in docs/T7_Label_Worksheet.html before the evaluation run, and the exported labels were frozen with a SHA 256 hash (outputs/t7_runs/20261205T213222002232Z-9c2cdac5/). Hotel results used the bounded inventory limit of 20. Live sources or exact request cached responses were used, and the cache hit counts are recorded per request.

| Measure | Passed / evaluated | Percent |
|---|---:|---:|
| Behavior correct (answer, follow up, decline) | 20 / 20 | 100% |
| Follow up or decline correct | 11 / 11 | 100% |
| Number check passed (answered requests) | 9 / 9 | 100% |
| Field accuracy | 111 / 119 | 93.3% |
| Exact JSON match | 11 / 17 | 64.7% |

Requests declined before extraction (3) are excluded from extraction accuracy. Mean application time was 15.3 seconds and the run made 56 API calls (2.8 per request).

Failures (six extraction mismatches, none of them behavior errors):
- Preference wording: in five cases (T7-03, 05, 07, 12, 20) the model's preference strings differed from the label, for example "near Millennium Park" and "cheaper" against "Millennium Park". Exact string matching is stricter than a human reader would be.
- T7-07: the model resolved "next month" to month 1 where the label left month blank.
- T7-16: for the impossible date 2027-02-30 the model returned null, so check in and month mismatch the label, although the follow up behavior was correct.
- T7-12 (most important): the request asked for two rooms. The model returned no preference, the application searched with one room and answered with a one room price. The assistant silently dropped the rooms request.

Limitations and disclosure. Twenty requests is a small sample and the request wording was proposed by an AI assistant. Some requests resembled earlier development examples, and cases T7-04, T7-12, T7-19 and T7-20 had exposed grounding or routing problems during development, which were fixed before this run. An earlier trial run used draft labels, so the labeller had seen model outputs before writing final labels. Final labels were written from the request text and the rules below, not edited to match results. Labeling rules: a monthly incident or places question with a month stated needs nothing else; a neighbourhood recommendation needs a month; a hotel search needs a full date with year, nights and guests; an unsupported city or topic is declined; an impossible or past date is labelled as stated and expects a follow up.

## 8. Responsible use

- Incident data describes police reported incidents. We never call an area safe or dangerous, and prompts forbid it. Reporting levels depend on policing and reporting behavior, and counts are not rates per resident or per visitor.
- Neighbourhoods are community areas. Counts for areas with small populations or large commercial districts (such as the Loop) are not comparable to residential areas without further context.
- About 2.3% of retained incidents fall in a different community area by coordinate than by the reported field, and 2,196 rows were removed for lying outside the city polygons.
- Model summaries are checked only for invented numbers. A number can still be attached to the wrong neighbourhood. Summaries are shown beside the source table.
- Task 3 shows that models guess poorly without data, so the application gives the model the verified table.
- The comfort weighting in Task 6 reflects the team's choice of 70 degrees Fahrenheit and a 60 to 40 split, not a universal definition of a good month.
- No personal data about individuals is stored. API keys live in a local .env file that is not committed, and keys used during development were rotated before submission (CONFIRM after rotating).

## 9. Contribution and AI use (Abhinav)

Abhinav: Task 1 (download, Spark cleaning and polygon check, categories, summary table), Task 2 (outlook and grounded summaries), Task 3, Task 6 (his first version; the validated version is in src/best_months.py), Task 7 labels and evaluation, and the shared conventions file.

AI use (CONFIRM, and attach complete original chats in ai_transcripts): Abhinav used Claude to plan the task split, to explain and give code in guided fragments for Tasks 1, 2, 3 and 6, to debug errors, to propose the polygon filter after Sarah flagged the bounding box issue, to review label consistency for Task 7 (Abhinav wrote and chose every label himself), and to check this report's numbers against the output files. List any other tools actually used.
