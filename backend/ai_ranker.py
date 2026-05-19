"""OpenRouter AI ranker — selects top 5 from scored candidates, adds qualitative context."""


def rank_with_ai(candidates: list[dict]) -> dict:
    """
    Call OpenRouter to select top 5 and add rationale/catalyst/risk analysis.
    Falls back to top-5-by-score with ai_enriched=False on any failure.
    """
    raise NotImplementedError("Phase 4")
