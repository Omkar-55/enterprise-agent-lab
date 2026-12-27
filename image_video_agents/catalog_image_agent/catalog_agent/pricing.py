"""Per-1M-token prices for the cost line. Copied from
https://ai.google.dev/gemini-api/docs/pricing in Dec 2026; check before quoting."""
PRICES_PER_M = {
    # DeepSeek peak rates, cache miss (https://api-docs.deepseek.com/quick_start/pricing). Off-peak is half.
    "deepseek-flash": (0.30, 1.20),
    "deepseek/deepseek-v4.1-flash": (0.30, 1.20),
    # OpenRouter ids (openrouter.ai/compare/google/gemini-3.5-flash/google/gemini-3.5-flash-lite), Dec 2026
    "google/gemini-3.5-flash-lite": (0.30, 2.50),
    "google/gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash": (1.50, 9.00),
    "mock": (0.30, 1.20),  # mock runs priced as the default model (deepseek-flash)
}


def cost_usd(model: str, tin: int, tout: int) -> float | None:
    if model not in PRICES_PER_M:
        return None
    a, b = PRICES_PER_M[model]
    return tin / 1e6 * a + tout / 1e6 * b
