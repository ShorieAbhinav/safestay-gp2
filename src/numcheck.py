import re

THOUSANDS = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"
PLAIN = r"\d+(?:\.\d+)?"
NUMBER = re.compile(f"{THOUSANDS}|{PLAIN}")

def extract_numbers(text):
    return {float(m.replace(",", "")) for m in NUMBER.findall(text)}

def numbers_ok(summary_text, data_text, allowed=()):
    known = extract_numbers(data_text.replace(",", " ")) | {float(a) for a in allowed}
    missing = sorted(n for n in extract_numbers(summary_text) if n not in known)
    return (not missing, missing)