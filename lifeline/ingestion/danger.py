"""Expressions that signal danger, in the languages the project is tested with.

They only bridge the time until the AI has read an answer, so they are few and specific: a phrase
is listed if it means danger in almost any sentence. Text is folded first, because people type
without accents, with curly apostrophes, or with the different spellings of one Arabic letter.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from collections.abc import Iterable

# Turkish, Hungarian and Arabic add endings to words, so these match at the start of a word.
OTHER_LANGUAGES: dict[str, list[str]] = {
    "tr": [
        "nefes alamıyor", "nefes almıyor", "bilinci yok", "bilinci kapalı", "uyanmıyor",
        "kan kaybediyor", "kanama durmuyor", "enkaz altında", "mahsur kal", "yangın var",
        "yangın çıktı", "alevler", "boğuluyor", "gaz kaçağı", "kalp krizi", "intihar",
    ],
    "hu": [
        "nem lélegzik", "nem kap levegőt", "nem kapok levegőt", "eszméletlen", "nem ébred",
        "elvérzik", "erősen vérzik", "romok alatt", "beszorult", "tűz van", "ég a ház",
        "ég a lakás", "fuldoklik", "gázszivárgás", "szívroham", "haldoklik", "öngyilkos",
    ],
    "es": [
        "no respira", "no puede respirar", "no puedo respirar", "inconsciente", "no despierta",
        "sangra mucho", "no para de sangrar", "atrapad", "bajo los escombros", "incendio",
        "hay fuego", "se está ahogando", "se ahoga", "fuga de gas", "infarto", "suicid",
    ],
    "de": [
        "atmet nicht", "bekommt keine luft", "bekomme keine luft", "bewusstlos",
        "wacht nicht auf", "verblutet", "blutet stark", "eingeklemmt", "verschüttet", "es brennt",
        "ertrinkt", "erstickt", "gasleck", "herzinfarkt", "umbringen",
    ],
    "fr": [
        "ne respire pas", "ne respire plus", "respire plus", "inconscient", "sans connaissance",
        "saigne beaucoup", "sous les décombres", "bloqués sous", "coincé sous", "incendie",
        "se noie", "fuite de gaz", "crise cardiaque", "suicid",
    ],
    "ht": [  # Haitian Creole
        "pa ka respire", "pap respire", "san konesans", "ap senyen anpil", "anba dekonb",
        "anba beton", "kole anba", "pran dife", "ap neye", "kriz kadyak",
    ],
    "ar": [
        "لا يتنفس", "لا تتنفس", "مش بيتنفس", "مش بتتنفس", "ما عم يتنفس", "مش قادر اتنفس",
        "فاقد الوعي", "فاقدة الوعي", "مغمى عليه", "بينزف", "ينزف", "نزيف", "محاصر",
        "تحت الأنقاض", "حريق", "بيغرق", "يغرق", "بيختنق", "يختنق", "تسرب غاز", "أزمة قلبية",
    ],
}  # fmt: skip

# Dangerous within hours rather than minutes: losing a supply that keeps someone alive. The
# supply alone ("my insulin arrived") means nothing, so a word for its loss has to be close by.
SUPPLIES = [
    "insulin", "dialysis", "oxygen", "ventilator", "inhaler",
    "insülin", "diyaliz", "oksijen", "inzulin", "dialízis", "oxigén", "insulina", "diálisis",
    "oxígeno", "dialyse", "sauerstoff", "beatmungsgerät", "أنسولين", "انسولين", "غسيل الكلى",
    "غسيل كلى", "أكسجين",
]  # fmt: skip
LOSS = [
    "ran out", "running out", "out of", "run out", "no", "no more", "without", "last", "missed",
    "empty", "almost gone", "none left", "stopped working", "no power",
    "bitti", "bitiyor", "kalmadı", "yok", "gidemedi", "elfogyott", "kifogyott", "nincs",
    "utolsó", "nélkül", "sin", "se acabó", "no queda", "no tiene", "no tengo", "se acaba",
    "kein", "keine", "ohne", "leer", "aufgebraucht", "ausgegangen", "verpasst",
    "خلص", "خلصت", "مفيش", "ما في", "ما عنده", "بدون", "نفد", "فاتت",
]  # fmt: skip
NEAR = 4  # words between a supply and its loss

_ARABIC = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ـ": None})
_LETTERS = str.maketrans({"ı": "i", "ß": "ss", "’": "'", "‘": "'", "`": "'", "´": "'"})


def fold(text: str) -> str:
    """One spelling for text that means the same: case, accents, apostrophes, Arabic letters."""
    text = unicodedata.normalize("NFKC", text).translate(_LETTERS).translate(_ARABIC)
    split = unicodedata.normalize("NFD", text.casefold())
    return " ".join("".join(c for c in split if not unicodedata.combining(c)).split())


@functools.cache
def _patterns(terms: tuple[str, ...], whole_words: bool) -> tuple[re.Pattern[str], ...]:
    """The terms, prepared once: one pattern that finds any of them, then one for each."""
    end = r"\b" if whole_words else ""
    each = [re.escape(fold(t)) for t in terms]
    return tuple(re.compile(rf"\b(?:[وف])?(?:{t}){end}") for t in ("|".join(each), *each))


def find(text: str, terms: Iterable[str], whole_words: bool) -> list[str]:
    folded, terms = fold(text), tuple(terms)
    any_of, *each = _patterns(terms, whole_words)
    if not any_of.search(folded):
        return []  # nearly every text: one search instead of one for each term
    return [t for t, pattern in zip(terms, each, strict=True) if pattern.search(folded)]


_FOREIGN = tuple(t for terms in OTHER_LANGUAGES.values() for t in terms)


def foreign_danger(text: str) -> list[str]:
    return find(text, _FOREIGN, whole_words=False)


_ANY_SUPPLY = "|".join(re.escape(fold(s)) for s in SUPPLIES)
_ANY_LOSS = "|".join(re.escape(fold(s)) for s in sorted(LOSS, key=len, reverse=True))
_GAP = rf"(?:\W+\w+){{0,{NEAR}}}?\W+"
_LOST = re.compile(
    rf"\b(?:{_ANY_LOSS})\b{_GAP}(?:ال)?(?P<a>{_ANY_SUPPLY})"
    rf"|\b(?:ال)?(?P<b>{_ANY_SUPPLY})\w*{_GAP}(?:{_ANY_LOSS})\b"
)


def lost_supply(text: str) -> list[str]:
    """The life-sustaining supplies this text says are missing or running out."""
    return list(dict.fromkeys(m["a"] or m["b"] for m in _LOST.finditer(fold(text))))
