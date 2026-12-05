"""Interface languages. English is the source; other languages are lookup tables.

Only the words folksay itself writes are translated here (headings, labels,
questions, warnings). What the model writes comes back in the language asked
for in the prompt.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List


_DIR = Path(__file__).parent / "lang"


# at most 12 digits, and never starting inside a longer number: no slow search on a long run of digits
_BIG = re.compile(r"(?<![\d.])([\d.]{1,12}) (million|billion)\b")


def _people_ok(words) -> bool:
    """The table that names people types must be complete, or the English names are used."""
    try:
        words["short"].format(age="", place="", income="")
        words["in_country"].format(name="", country="")
        return (
            isinstance(words["label_sep"], str)
            and all(isinstance(words[k], dict) for k in ("age", "place", "income", "place_noun", "age_band", "income_label"))
            and all(isinstance(v, str) for k in ("age", "place", "income", "place_noun", "age_band", "income_label") for v in words[k].values())
            and "adult" in words["age"] and "adult" in words["age_band"]
            and "any" in words["place_noun"] and "" in words["income_label"]
        )
    except (KeyError, IndexError, ValueError, TypeError, AttributeError):
        return False


def _load() -> Dict[str, dict]:
    out = {}
    for path in sorted(_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # a broken language file must not stop the tool
        if isinstance(data, dict) and isinstance(data.get("strings"), dict):
            data["strings"] = {k: v for k, v in data["strings"].items() if isinstance(v, str)}
            if not _people_ok(data.get("people")):
                data.pop("people", None)
            if not isinstance(data.get("disclaimer"), str):
                data.pop("disclaimer", None)
            out[path.stem] = data
    return out


# One file per language in folksay/lang. To add a language, copy es.json, translate the
# values and name the file with the language code. Nothing else needs to change.
TABLES = _load()
# code -> the language's English name, which is what the model is told to write in
LANGS = {"en": "English", **{code: t.get("english", code) for code, t in TABLES.items()}}
NAMES = {"en": "English", **{code: t.get("name", code) for code, t in TABLES.items()}}

DISCLAIMER = {
    "en": (
        "These are simulated people built from public statistics, not real ones, and they did not talk "
        "to each other. Their words were written by an AI model and can be wrong. Nothing here predicts "
        "success or replaces talking to customers. Legal, tax and money points are prompts to check with "
        "a professional, not advice. folksay is an independent project. It is not affiliated with or "
        "endorsed by the World Bank, OpenStreetMap or any model provider."
    ),
    **{code: t["disclaimer"] for code, t in TABLES.items() if t.get("disclaimer")},
}


def pick(lang) -> str:
    return lang if lang in LANGS else "en"


def direction(lang: str) -> str:
    return "rtl" if TABLES.get(lang, {}).get("dir") == "rtl" else "ltr"


def tr(lang: str, text: str) -> str:
    return TABLES.get(lang, {}).get("strings", {}).get(text, text)


def _parts(key: str) -> List[str]:
    return (key.split("-") + ["", "", ""])[:3]


def person_short(person: dict, lang: str) -> str:
    """Everyday name of a people type, e.g. 'adultos de ciudad de ingreso bajo'."""
    short = person.get("short") or person["label"]
    words = TABLES.get(lang, {}).get("people")
    if not words:
        return short
    place, age, tier = _parts(person.get("key", ""))
    name = words["short"].format(
        age=words["age"].get(age, words["age"]["adult"]),
        place=words["place"].get(place, ""),
        income=words["income"].get(tier, ""),
    )
    name = re.sub(r"\s+", " ", name).strip()
    return words["in_country"].format(name=name, country=person["country"]) if " in " in short else name


def person_label(person: dict, lang: str) -> str:
    words = TABLES.get(lang, {}).get("people")
    if not words:
        return person["label"]
    place, age, tier = _parts(person.get("key", ""))
    return words["label_sep"].join([
        words["place_noun"].get(place, words["place_noun"]["any"]),
        words["age_band"].get(age, words["age_band"]["adult"]),
        words["income_label"].get(tier, words["income_label"][""]),
    ])


def fact(line: str, lang: str) -> str:
    """'population: 131.9 million (2025)' in the interface language."""
    if lang not in TABLES:
        return line
    label, sep, value = line.rpartition(": ")
    value = re.sub(_BIG, lambda m: _big(m, lang), value)
    return f"{tr(lang, label)}{sep}{value}"


def _big(m, lang: str) -> str:
    """'131.9 million' in the language's own counting units (亿, करोड़) where it has them."""
    for unit, word in TABLES[lang].get("big") or []:
        try:
            n = float(m.group(1)) * (1e9 if m.group(2) == "billion" else 1e6) / unit
        except (ValueError, TypeError, ZeroDivisionError):
            break
        if n >= 1:
            return f"{n:.2f}".rstrip("0").rstrip(".") + f" {word}" if n < 10 else f"{n:.0f} {word}"
    return f"{m.group(1)} {tr(lang, m.group(2))}"


def number(n: float, lang: str) -> str:
    """A head-count in words: '12.3 million', in the language's own units where it has them."""
    if n >= 1e9:
        text = f"{n / 1e9:.1f} billion"
    elif n >= 1e6:
        text = f"{n / 1e6:.1f} million"
    else:
        return f"{round(n, -3 if n >= 10_000 else 0):,.0f}"
    if lang not in TABLES:
        return text
    return re.sub(_BIG, lambda m: _big(m, lang), text)


def web_tables() -> dict:
    """What the page needs, without the parts only the report uses."""
    return {code: {"name": t.get("name", code), "dir": direction(code), "strings": t["strings"], "people": t.get("people"), "big": t.get("big") or []}
            for code, t in TABLES.items()}
