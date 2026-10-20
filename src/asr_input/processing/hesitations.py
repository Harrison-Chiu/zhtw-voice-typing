"""Drop the hesitation sounds 呃 and 嗯 from the output (`processing.drop_hesitations`, off by default).

docs/nightly/2026-10-20_正規化/progress.md item 6 and fill-time item 9. In a sample of 12
places each from the history, no 呃 and no 嗯 carried meaning; the other interjections
(啊、喔、欸…) and the sentence particles (嗎、吧、呢…) often do, so they are left alone.

The comparison step `eval.normalize` drops punctuation together with fillers; output keeps
punctuation, so what a removed filler leaves behind is tidied: a hesitation at the start or right
after a mark goes together with the pause marks (，、；：…) that follow it (好。嗯，那 → 好。那),
a pause mark that is then followed by another mark or by the end is dropped (所以，呃。 → 所以。),
and so are marks at the start.
"""

import re

from asr_input.processing.pipeline import TextProcessor

_HESITATION = re.compile(r"[呃嗯]+")
_PAUSE = "，、；：…"
_MARKS = _PAUSE + "。！？"
_AFTER_MARK = re.compile(rf"(^|(?<=[{_MARKS}]))\s*[呃嗯]+[{_PAUSE}\s]*")
_DANGLING_PAUSE = re.compile(rf"[{_PAUSE}]+\s*(?=[{_MARKS}]|$)")
_LEADING = re.compile(rf"^[\s{_MARKS}]+")


class HesitationRemover(TextProcessor):
    def process(self, text: str) -> str:
        if not _HESITATION.search(text):
            return text
        text = _HESITATION.sub("", _AFTER_MARK.sub("", text))
        text = _DANGLING_PAUSE.sub("", text)
        return _LEADING.sub("", text).strip()
