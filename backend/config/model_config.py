from decimal import Decimal
from urllib.parse import urlsplit


def model_config(env):
    provider = env.get("AI_PROVIDER", "qwen").strip().lower()
    if provider not in {"qwen", "deepseek"}:
        raise ValueError("AI_PROVIDER must be qwen or deepseek")
    deepseek = provider == "deepseek"
    base = env.get(
        "AI_BASE_URL",
        "https://api.deepseek.com"
        if deepseek
        else "https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    if deepseek and urlsplit(base).hostname != "api.deepseek.com":
        raise ValueError("DeepSeek provider requires the official api.deepseek.com endpoint")
    return {
        "provider": provider,
        "model": env.get("AI_MODEL", "deepseek-flash" if deepseek else "qwen-flash"),
        "base_url": base,
        # Never send the existing Qwen credential to a different provider.
        "api_key": env.get("DEEPSEEK_API_KEY" if deepseek else "DASHSCOPE_API_KEY", ""),
        "input_price": Decimal(
            env.get(
                "DEEPSEEK_INPUT_PRICE_PER_MILLION" if deepseek else "AI_INPUT_PRICE_PER_MILLION",
                "2" if deepseek else "0",
            )
        ),
        "output_price": Decimal(
            env.get(
                "DEEPSEEK_OUTPUT_PRICE_PER_MILLION" if deepseek else "AI_OUTPUT_PRICE_PER_MILLION",
                "8" if deepseek else "0",
            )
        ),
        "max_tokens": int(env.get("AI_MAX_OUTPUT_TOKENS", "16384" if deepseek else "1600")),
        "thinking": env.get("AI_THINKING", "true" if deepseek else "false").lower() == "true",
        "effort": env.get("AI_REASONING_EFFORT", "max"),
        "timeout": int(env.get("AI_TIMEOUT_SECONDS", "240" if deepseek else "45")),
    }
