"""Text processing pipeline — chain multiple processors."""

from abc import ABC, abstractmethod


class TextProcessor(ABC):
    """Base class for a text processing step."""

    @abstractmethod
    def process(self, text: str) -> str: ...


class ProcessingPipeline:
    """Run text through a chain of processors in order."""

    def __init__(self) -> None:
        self._steps: list[TextProcessor] = []

    def add(self, step: TextProcessor) -> "ProcessingPipeline":
        self._steps.append(step)
        return self

    def run(self, text: str) -> str:
        for step in self._steps:
            text = step.process(text)
        return text


def fix_misrecognitions_enabled(proc_cfg: dict) -> bool:
    """Whether to apply `data/tw_dict.yaml`, now a table of known misrecognitions only.

    `localize_tw_terms` is the old name from when the table also held imagined
    regional synonyms (D6); it is still honoured so older configs keep working.
    Default on: every entry was checked against the whole history not to change
    correct text (TODO 33, 2026-12-12).
    """
    if "fix_misrecognitions" in proc_cfg:
        return bool(proc_cfg["fix_misrecognitions"])
    return bool(proc_cfg.get("localize_tw_terms", True))


def build_text_pipeline(config: dict) -> ProcessingPipeline:
    """Build the pure-Python text post-processing pipeline without importing ASR/output."""
    from asr_input.config import PROJECT_ROOT
    from asr_input.processing.hesitations import HesitationRemover
    from asr_input.processing.opencc_conv import OpenCCConverter
    from asr_input.processing.punct_norm import PunctuationNormalizer
    from asr_input.processing.tw_glyphs import TaiwanGlyphNormalizer
    from asr_input.processing.tw_terms import TaiwanTermReplacer

    proc_cfg = config.get("processing", {})
    pipeline = ProcessingPipeline()
    pipeline.add(PunctuationNormalizer())
    pipeline.add(OpenCCConverter(proc_cfg.get("opencc_config", "s2t")))
    if proc_cfg.get("tw_glyphs", True):
        pipeline.add(TaiwanGlyphNormalizer())
    if proc_cfg.get("drop_hesitations", False):
        pipeline.add(HesitationRemover())
    if fix_misrecognitions_enabled(proc_cfg):
        dict_path = proc_cfg.get("tw_dict_path")
        pipeline.add(
            TaiwanTermReplacer(PROJECT_ROOT / dict_path) if dict_path else TaiwanTermReplacer()
        )
    return pipeline
