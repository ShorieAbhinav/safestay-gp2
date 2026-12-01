from llm import chat
from numcheck import numbers_ok

def grounded_summary(system, user_intro, data_text, allowed=(), tries=3):
    user = f"{user_intro}\n\nDATA (CSV):\n{data_text}"
    for attempt in range(1, tries + 1):
        summary = chat(system, user)
        ok, missing = numbers_ok(summary, user_intro + "\n" + data_text, allowed)
        if ok:
            return summary, attempt
        user += f"\n\nYour previous answer used numbers not in the data: {missing}. Use only numbers from the data."
    return None, tries