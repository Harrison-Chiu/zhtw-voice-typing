"""Taiwan standard glyphs for characters OpenCC s2t leaves in another form (D27).

OpenCC `s2t` writes some characters in forms that are not the Taiwan Ministry of Education
standard (e.g. 剛纔, 因爲, 這裏). Each rule here maps one character to its standard form of
the same word with the same meaning, so it changes how a word is written, never which word
was said (D6). Rules were taken from what OpenCC `t2tw` changes in the 4504 history segments
(2026-10-20) and kept only where every occurrence read correctly after the change; see
docs/decisions.md D27 for the ones left out and why.
"""

from asr_input.processing.pipeline import TextProcessor

TW_GLYPHS = {
    "纔": "才",
    "羣": "群",
    "裏": "裡",
    "喫": "吃",
    "爲": "為",
    "污": "汙",
}
_TABLE = str.maketrans(TW_GLYPHS)


class TaiwanGlyphNormalizer(TextProcessor):
    def process(self, text: str) -> str:
        return text.translate(_TABLE)
