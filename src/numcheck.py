"""Numerical value membership check; source tables remain visible for context.

Membership cannot prove a number was associated with the right neighbourhood.
It can prevent displaying invented numeric values. It must not treat CSV field
separators as thousands separators or discard a negative sign.
"""
import csv
import io
import json
import re
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"(?<![\w.])[-+−]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")
WORDS = {word: Decimal(i) for i, word in enumerate(
    ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
     "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"))}
WORDS.update({word: Decimal(value) for word, value in
              (("thirty", 30), ("forty", 40), ("fifty", 50), ("sixty", 60),
               ("seventy", 70), ("eighty", 80), ("ninety", 90))})
SCALES = {"hundred": 100, "thousand": 1000, "million": 1000000, "billion": 1000000000}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
            "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
WORD_PATTERN = re.compile(r"\b(" + "|".join(list(WORDS) + list(SCALES) + list(ORDINALS) +
                                           ["and", "point", "minus", "negative", "half", "quarter"]) + r")\b", re.I)


def _word_values(text):
    """Common English number phrases, including compounds and decimal digits.

    Membership is still a lexical guard, not semantic fact verification. We
    count 'one hundred' as 100, never as 1, and 'twenty-five' as 25, not 20/5.
    """
    groups, group, last_end = [], [], None
    for match in WORD_PATTERN.finditer(str(text)):
        gap = str(text)[last_end:match.start()] if last_end is not None else ""
        if group and not re.fullmatch(r"[\s-]*", gap):
            groups.append(group)
            group = []
        group.append(match.group(0).lower())
        last_end = match.end()
    if group:
        groups.append(group)
    output = set()
    for phrase in groups:
        total, current, sign, previous = Decimal(0), Decimal(0), 1, None
        decimal_digits = None
        have_number = False

        def finish():
            if have_number:
                value = total + current
                if decimal_digits:
                    value += Decimal("0." + decimal_digits)
                output.add(sign * value)

        for token in phrase:
            if token in ("minus", "negative"):
                finish()
                total, current, sign, previous, decimal_digits, have_number = Decimal(0), Decimal(0), -1, None, None, False
                continue
            if token == "and":
                if have_number and total + current >= 100 and decimal_digits is None:
                    continue
                finish()
                total, current, sign, previous, decimal_digits, have_number = Decimal(0), Decimal(0), 1, None, None, False
                continue
            if token == "point":
                if have_number:
                    decimal_digits = ""
                continue
            if token in ("half", "quarter"):
                finish()
                output.add(Decimal("0.5" if token == "half" else "0.25"))
                total, current, sign, previous, decimal_digits, have_number = Decimal(0), Decimal(0), 1, None, None, False
                continue
            if token in SCALES:
                scale = SCALES[token]
                if scale == 100:
                    current = (current or Decimal(1)) * scale
                else:
                    total += (current or Decimal(1)) * scale
                    current = Decimal(0)
                previous, have_number = "scale", True
                continue
            number = WORDS[token] if token in WORDS else Decimal(ORDINALS[token])
            if decimal_digits is not None and 0 <= number <= 9:
                decimal_digits += str(int(number))
                continue
            kind = "tens" if number >= 20 else "unit"
            if have_number and (previous == "unit" or
                    (previous == "tens" and number >= 10) or decimal_digits is not None):
                finish()
                total, current, sign, previous, decimal_digits = Decimal(0), Decimal(0), 1, None, None
            current += number
            previous, have_number = kind, True
        finish()
    return output


def _values(text, words=False):
    result = set()
    normalized = re.sub(r"([-−+])([$£€])", r"\2\1", str(text))
    for match in NUMBER.findall(normalized):
        try:
            result.add(Decimal(match.replace(",", "").replace("−", "-")))
        except InvalidOperation:
            continue
    if words:
        result.update(_word_values(text))
    return result


def extract_numbers(text):
    return {float(n) for n in _values(text)}


def _data_values(text):
    def walk(value):
        if isinstance(value, bool) or value is None:
            return set()
        if isinstance(value, (int, float)):
            try:
                number = Decimal(str(value))
                return {number} if number.is_finite() else set()
            except InvalidOperation:
                return set()
        if isinstance(value, str):
            return _values(value, words=True)
        if isinstance(value, dict):
            return set().union(*(walk(v) for v in value.values())) if value else set()
        if isinstance(value, (list, tuple)):
            return set().union(*(walk(v) for v in value)) if value else set()
        return set()

    if not isinstance(text, str):
        return walk(text)
    try:
        return walk(json.loads(text))
    except (ValueError, TypeError):
        if "," in text:
            return set().union(*(_values(cell, words=True) for row in csv.reader(io.StringIO(text)) for cell in row))
        return _values(text, words=True)


def numbers_ok(summary_text, data_text, allowed=()):
    known = _data_values(data_text) | {Decimal(str(value)) for value in allowed}
    unknown = sorted(_values(summary_text, words=True) - known)
    return not unknown, [float(value) for value in unknown]
