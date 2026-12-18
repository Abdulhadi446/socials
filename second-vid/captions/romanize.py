"""Roman script output: Urdu or Hindi in, casual Latin spelling out.

Whisper writes Urdu speech in Urdu script ("آپ کیسے ہیں") and Hindi speech in
Devanagari ("आप कैसे हैं"), but many people prefer reading it in Roman letters
("aap kaise hain"). This module does exactly that - a transliteration, never a
translation:

* Urdu: ``urdu-g2p`` turns the word into IPA phonemes (it knows the vowel
  rules of the script, which is the hard part - Urdu rarely writes short
  vowels), then a small IPA -> Roman mapping turns those into letters.
* Hindi: Devanagari is almost phonetic, so a direct letter map plus the
  usual "silent schwa" rule (घर is "ghar", not "ghara") is enough.
* Every other script (Cyrillic, Greek, Arabic, Bengali, Chinese, ...): the
  ``unidecode`` fallback turns it into ASCII. It is not phonetic like the
  Urdu/Hindi paths, but it keeps the text readable instead of dropping it.

Words already written in Latin (Whisper often mixes English in) are left
untouched, and a tiny lexicon fixes the handful of very common Urdu words
whose conventional spelling differs from the rules.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import List

from unidecode import unidecode

# Any letter of the Arabic/Urdu script blocks.
_URDU_CHAR = re.compile(r"[\u0600-\u06FF]")

# Any letter of the Devanagari block (Hindi).
_DEVA_CHAR = re.compile(r"[\u0900-\u097F]")

# Leading/trailing punctuation is kept aside so "ہیں،" still romanizes to
# "hain," and not to an empty token.
_EDGE = "\"'“”‘’()[]{}<>،۔؟!.,;:…-–—_/\\।॥"

# --------------------------------------------------------------------------
# Urdu: urdu-g2p phonemes -> Roman letters
# --------------------------------------------------------------------------

# IPA -> Roman. Longest sequences first (aspirates and dental letters before
# their plain consonants, nasal vowels before their oral counterparts).
_PAIRS = [
    # aspirated / murmured consonants
    ("pʰ", "ph"), ("bʰ", "bh"), ("t̪ʰ", "th"), ("d̪ʰ", "dh"),
    ("ʈʰ", "th"), ("ɖʰ", "dh"), ("kʰ", "kh"), ("ɡʰ", "gh"),
    ("ʧʰ", "chh"), ("ʤʰ", "jh"), ("ɽʰ", "rh"),
    # plain consonants
    ("p", "p"), ("b", "b"), ("t̪", "t"), ("d̪", "d"), ("ʈ", "t"),
    ("ɖ", "d"), ("k", "k"), ("ɡ", "g"), ("ʧ", "ch"), ("ʤ", "j"),
    ("m", "m"), ("n", "n"), ("ɳ", "n"), ("ŋ", "ng"), ("l", "l"),
    ("r", "r"), ("ɾ", "r"), ("ɽ", "r"), ("s", "s"), ("ʃ", "sh"),
    ("z̪", "z"), ("z", "z"), ("x", "kh"), ("ɣ", "gh"), ("q", "q"),
    ("f", "f"), ("v", "v"), ("ʋ", "w"), ("j", "y"), ("h", "h"),
    ("ɦ", "h"), ("ɲ", "n"), ("ʔ", ""),
    # vowels: nasalised and long forms before the short ones
    ("ɛ̃ː", "ain"), ("ẽː", "ain"), ("õː", "oon"), ("ũː", "oon"),
    ("ãː", "aan"), ("ĩː", "in"), ("ã", "an"), ("ĩ", "in"), ("õ", "on"),
    ("ũ", "un"), ("ẽ", "en"), ("ɛ̃", "ain"),
    ("aː", "aa"), ("iːj", "iy"), ("iː", "ee"), ("uː", "u"),
    ("eː", "e"), ("oː", "o"), ("ɛː", "ai"), ("ɔː", "au"), ("ɑː", "aa"),
    ("ə", "a"), ("ɪ", "i"), ("ʊ", "u"), ("e", "e"), ("o", "o"),
    ("a", "a"),
    # ɛ before h is the "e" of meharbani, not the "ai" of hai
    ("ɛh", "eh"), ("ɔh", "oh"), ("ɛ", "ai"), ("ɔ", "au"),
    # leftovers: nasalisation, length marks, stress
    ("̃", "n"), ("ː", ""), ("ˈ", ""), ("ˌ", ""),
]
# "ɛh" must win over "ɛ", so sort purely by length after building the list.
_PAIRS.sort(key=lambda pair: -len(pair[0]))
_IPA = re.compile("|".join(re.escape(k) for k, _ in _PAIRS))
_IPA_MAP = dict(_PAIRS)

# Conventional spellings the rules cannot know (short vowels the script
# does not write). Keyed by the exact Urdu spelling Whisper produces.
_LEXICON = {
    "بہت": "bohat",
    "مجھے": "mujhe",
    "ہاں": "haan",
    "نہیں": "nahi",
    "کہاں": "kahan",
    "یہاں": "yahan",
    "وہاں": "wahan",
}

_g2p = None


def _model():
    """Load urdu-g2p on first use (it carries a few MB of lookup data)."""
    global _g2p
    if _g2p is None:
        from urdu_g2p import UrduG2P

        _g2p = UrduG2P()
        _g2p.ignore_stress = True
    return _g2p


def has_urdu(text: str) -> bool:
    """True when *text* contains at least one Urdu-script letter."""
    return bool(_URDU_CHAR.search(text or ""))


def has_devanagari(text: str) -> bool:
    """True when *text* contains at least one Devanagari (Hindi) letter."""
    return bool(_DEVA_CHAR.search(text or ""))


def has_indic(text: str) -> bool:
    """True when *text* has Urdu or Hindi letters worth romanizing."""
    return has_urdu(text) or has_devanagari(text)


def _non_latin_letter(text: str) -> bool:
    """True when *text* contains a letter outside the Latin script."""
    for ch in text or "":
        if ord(ch) < 128 or not unicodedata.category(ch).startswith("L"):
            continue
        try:
            name = unicodedata.name(ch)
        except ValueError:
            return True
        if "LATIN" not in name:
            return True
    return False


def has_script(text: str) -> bool:
    """True when *text* has letters from any non-Latin script."""
    return has_indic(text) or _non_latin_letter(text)


def _shorten_final(out: str) -> str:
    """Word-final long vowels are usually written short in casual Latin.

    کی -> "ki", ہوتی -> "hoti", کیا / गया -> "kya" / "gaya", लड़की -> "ladki",
    भाई -> "bhai"; but "aap" and "kitaab" keep their long "aa" because it is
    not at the end.
    """
    if len(out) > 2 and out.endswith("aa"):
        out = out[:-1]
    elif len(out) > 2 and out.endswith("ee"):
        out = out[:-2] + "i"
        if out.endswith("aai"):
            out = out[:-3] + "ai"
    return out


def _ipa_to_roman(ipa: str) -> str:
    return _shorten_final(_IPA.sub(lambda m: _IPA_MAP[m.group(0)], ipa))


@lru_cache(maxsize=8192)
def _romanize_core(core: str) -> str:
    if core in _LEXICON:
        return _LEXICON[core]
    try:
        phonemes = _model().predict(core)
    except Exception:
        return core
    roman = "".join(_ipa_to_roman(tok) for tok in phonemes)
    return roman or core


# --------------------------------------------------------------------------
# Hindi: Devanagari letters -> Roman letters
# --------------------------------------------------------------------------

_DEVA_C = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ऱ": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}
# Nukta letters (क़ ज़ ड़ ...) are written either precomposed or as the base
# letter plus the combining dot U+093C.
_DEVA_NUKTA = {
    "क": "q", "ख": "kh", "ग": "gh", "ज": "z", "ड": "r", "ढ": "rh",
    "फ": "f", "न": "n", "य": "y", "ल": "l",
}
_NUKTA = "\u093c"
_DEVA_V = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}
_DEVA_MATRA = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_VIRAMA = "्"
_NASAL_MARKS = "ंँ"
# A nasal mark recolors the vowel before it: मैं -> "main", हूँ -> "hoon".
_NASAL = {
    "a": "an", "aa": "aan", "i": "in", "ee": "in", "u": "un",
    "oo": "oon", "e": "ain", "ai": "ain", "o": "on", "au": "aun",
    "ri": "rin",
}
_VISARGA = "ः"


def _deva_tokens(text: str):
    """Devanagari letters as (kind, text) tokens.

    kind is "C" for a consonant, "V" for an explicit vowel and "S" for the
    inherent short "a" every bare consonant carries.
    """
    toks = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in _DEVA_C:
            letter = _DEVA_C[ch]
            if i + 1 < len(text) and text[i + 1] == _NUKTA:
                letter = _DEVA_NUKTA.get(ch, letter)
                i += 1
            toks.append(("C", letter))
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if nxt == _VIRAMA:
                i += 1  # explicit cluster: no inherent vowel
            elif nxt in _DEVA_MATRA:
                i += 1
                toks.append(("V", _DEVA_MATRA[nxt]))
            elif nxt and nxt in _NASAL_MARKS:
                toks.append(("V", "an"))  # nasalised inherent vowel
                i += 1
            else:
                toks.append(("S", "a"))
        elif ch in _DEVA_V:
            toks.append(("V", _DEVA_V[ch]))
        elif ch in _DEVA_MATRA:
            toks.append(("V", _DEVA_MATRA[ch]))
        elif ch in _NASAL_MARKS:
            if toks and toks[-1][0] == "V":
                vowel = toks[-1][1]
                toks[-1] = ("V", _NASAL.get(vowel, vowel + "n"))
            elif toks and toks[-1][0] == "S":
                toks[-1] = ("V", "an")
            else:
                toks.append(("X", "n"))
        elif ch == _VISARGA:
            toks.append(("X", "h"))
        elif ch == _VIRAMA:
            pass
        else:
            toks.append(("X", ch))
        i += 1
    return toks


def _drop_schwa(toks):
    """Delete the unwritten "a" - Hindi does not pronounce every inherent one.

    Two rules: the word-final one is always silent (घर -> "ghar"), and a
    schwa between two consonants is dropped when the next consonant starts a
    syllable (लड़का -> "ladkaa"). The first schwa of a word is kept: गया is
    "gaya", not "gya", and हवा is "hawa".
    """
    while toks and toks[-1][0] == "S":
        toks.pop()
    i = len(toks) - 2
    while i > 0:
        if (
            toks[i][0] == "S"
            and toks[i - 1][0] == "C"
            and toks[i + 1][0] == "C"
            and i + 2 < len(toks)
            and toks[i + 2][0] == "V"
            and i > 1  # keep the word-initial schwa: गया -> gaya
        ):
            del toks[i]
        i -= 1
    return toks


_LABIALS = "pbm"


def _assimilate_nasal(toks):
    """Anusvara before p/b/m sounds like "m": लंबी is "lambi", not "lanbi"."""
    for i in range(len(toks) - 1):
        kind, text = toks[i]
        nxt = toks[i + 1]
        if (
            kind == "V"
            and text.endswith("n")
            and nxt[0] == "C"
            and nxt[1][0] in _LABIALS
        ):
            toks[i] = ("V", text[:-1] + "m")
    return toks


def _deva_to_roman(text: str) -> str:
    toks = _assimilate_nasal(_deva_tokens(text))
    out = "".join(t for _, t in _drop_schwa(toks))
    # ाई mid-word is the "ai" of हाईकिंग -> "haiking", not "haaeeking".
    return _shorten_final(out.replace("aaee", "ai"))


# --------------------------------------------------------------------------
# Public helpers
# --------------------------------------------------------------------------

# A word may mix scripts ("میں office गया"): handle each script run separately.
_SCRIPT_RUN = re.compile(r"[\u0600-\u06FF]+|[\u0900-\u097F]+")


def _other_run(text: str) -> str:
    """Romanize a stretch that is not Urdu or Devanagari with unidecode.

    Latin text (including accents like "café") is left as it is; anything
    from another script is transliterated to ASCII.
    """
    return unidecode(text) if _non_latin_letter(text) else text


def romanize_word(word: str) -> str:
    """Romanize one word written in a non-Latin script, keeping its punctuation.

    Urdu and Hindi get the phonetic paths above; other scripts fall back to
    unidecode. Latin words and numbers are returned unchanged, so mixed
    English/Urdu/Hindi output stays intact.
    """
    text = word or ""
    if not has_script(text):
        return text
    start, end = 0, len(text)
    while start < end and text[start] in _EDGE:
        start += 1
    while end > start and text[end - 1] in _EDGE:
        end -= 1
    if start >= end:
        return text
    core = text[start:end]
    pieces = []
    pos = 0
    for match in _SCRIPT_RUN.finditer(core):
        if match.start() > pos:
            pieces.append(_other_run(core[pos:match.start()]))
        run = match.group(0)
        if _URDU_CHAR.match(run):
            pieces.append(_romanize_core(run))
        else:
            pieces.append(_deva_to_roman(run))
        pos = match.end()
    if pos < len(core):
        pieces.append(_other_run(core[pos:]))
    return text[:start] + "".join(pieces) + text[end:]


def romanize_words(words: List[dict]) -> List[dict]:
    """Romanize the ``word`` field of ``[{word, start, end}, ...]`` rows."""
    return [{**w, "word": romanize_word(w.get("word", ""))} for w in words]
