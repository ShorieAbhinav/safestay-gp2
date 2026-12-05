from llm import LLMError, chat
from numcheck import numbers_ok
from config import LLM_MAX_ATTEMPTS

def grounded_summary(system, user_intro, data_text, allowed=(), tries=LLM_MAX_ATTEMPTS, **chat_kwargs):
    if isinstance(tries, bool) or not isinstance(tries, int) or tries < 1:
        raise ValueError("The number of summary attempts must be a positive integer.")
    user = f"{user_intro}\n\nVERIFIED DATA (CSV or JSON):\n{data_text}"
    for attempt in range(1, tries + 1):
        try:
            summary = chat(system, user, **chat_kwargs)
        except LLMError as exc:
            exc.summary_attempts = attempt
            raise
        ok, missing = numbers_ok(summary, data_text, allowed)
        if ok:
            return summary, attempt
        user += (f"\n\nYour previous answer used numbers not in the data: {missing}. "
                 "Copy the exact value from VERIFIED DATA or omit the number. "
                 "Never round, add decimals, or compute totals, averages, or differences.")
    return None, tries
