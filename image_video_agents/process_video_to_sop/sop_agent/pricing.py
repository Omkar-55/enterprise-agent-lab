"""Per-1M-token prices used for the cost line in every run report.

Check https://ai.google.dev/gemini-api/docs/pricing before quoting numbers;
and https://openrouter.ai; these were copied in Dec 2026 and prices change.
"""
PRICES_PER_M = {
    # DeepSeek peak rates, cache miss (https://api-docs.deepseek.com/quick_start/pricing). Off-peak is half.
    "deepseek-flash": (0.30, 1.20),
    "deepseek/deepseek-v4.1-flash": (0.30, 1.20),
    # OpenRouter ids (https://openrouter.ai/google/gemini-3.5-flash), Dec 2026
    "google/gemini-3.5-flash": (1.50, 9.00),
    "google/gemini-3.5-flash-lite": (0.30, 2.50),
    # model: (input $, output $)
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "mock": (0.30, 1.20),  # mock runs are priced as if they used the default model (deepseek-flash)
}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    if model not in PRICES_PER_M:
        return None
    pin, pout = PRICES_PER_M[model]
    return input_tokens / 1e6 * pin + output_tokens / 1e6 * pout
