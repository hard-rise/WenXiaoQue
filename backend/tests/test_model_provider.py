from decimal import Decimal
from unittest.mock import patch

import pytest
from config.model_config import model_config
from core.models import APICall, BudgetMonth, Run
from core.services.ai import complete, fingerprint, request_payload


def test_deepseek_does_not_reuse_qwen_key_or_low_prices():
    cfg = model_config(
        {
            "AI_PROVIDER": "deepseek",
            "DASHSCOPE_API_KEY": "qwen-only",
            "AI_INPUT_PRICE_PER_MILLION": "0.15",
        }
    )
    assert cfg["api_key"] == ""
    assert cfg["model"] == "deepseek-flash"
    assert cfg["input_price"] == Decimal("2") and cfg["output_price"] == Decimal("8")
    assert cfg["thinking"] and cfg["effort"] == "max"
    with pytest.raises(ValueError):
        model_config({"AI_PROVIDER": "deepseek", "AI_BASE_URL": "https://example.org"})


def test_qwen_default_remains_compatible():
    cfg = model_config({"DASHSCOPE_API_KEY": "local-test-key"})
    assert cfg["provider"] == "qwen" and cfg["model"] == "qwen-flash"
    assert cfg["api_key"] == "local-test-key" and not cfg["thinking"]


def test_provider_specific_request_parameters(settings):
    settings.AI_PROVIDER = "deepseek"
    settings.AI_MODEL = "deepseek-flash"
    settings.AI_THINKING = True
    settings.AI_REASONING_EFFORT = "max"
    body = request_payload("Return JSON", "source")
    assert body["thinking"] == {"type": "enabled"}
    assert body["reasoning_effort"] == "max"
    assert "enable_thinking" not in body and "temperature" not in body
    settings.AI_PROVIDER = "qwen"
    assert request_payload("s", "u")["enable_thinking"] is False


@pytest.mark.django_db
def test_reasoning_mode_changes_analysis_cache(settings, article, topic):
    before = fingerprint(article, topic)
    settings.AI_THINKING = not settings.AI_THINKING
    assert fingerprint(article, topic) != before


@pytest.mark.django_db
def test_only_final_answer_is_used_and_truncated_output_still_billed(settings):
    settings.AI_ENABLED = True
    settings.AI_API_KEY = "test-only"
    settings.AI_INPUT_PRICE = Decimal("2")
    settings.AI_OUTPUT_PRICE = Decimal("8")
    run = Run.objects.create(kind="analyze")
    with patch("core.services.ai.httpx.Client") as client:
        response = client.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {
            "usage": {"prompt_tokens": 100, "completion_tokens": 80},
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": '{"summary":"final"}',
                        "reasoning_content": "not-a-report",
                    },
                }
            ],
        }
        assert complete(run, "analyze", "s", "u") == '{"summary":"final"}'
        response.json.return_value["choices"][0]["finish_reason"] = "length"
        with pytest.raises(ValueError, match="truncated"):
            complete(run, "analyze", "s", "u")
    assert APICall.objects.count() == 2
    assert BudgetMonth.objects.get().spent > 0
