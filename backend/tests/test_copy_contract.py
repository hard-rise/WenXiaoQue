import json

import pytest
from core.services.horizon import parse_analysis


def decode(**fields):
    payload = {
        "score": 8,
        "reason": "编辑复核",
        "tags": [],
        "quick_summary": "学校试用新工具。",
        "summary": "老师能在手机上查看批注。",
    }
    return parse_analysis(json.dumps({**payload, **fields}))


@pytest.mark.parametrize("field", ["quick_summary", "summary"])
@pytest.mark.parametrize(
    "text",
    [
        "第一段。\n第二段。",
        "第一行\r\n- 内容",
        "第一段。\u2028第二段。",
        "1. 操作方法",
        "• 已经开放",
        "正文速览：开始试用",
        "对普通人来说，节省时间。",
    ],
)
def test_plain_paragraphs(field, text):
    with pytest.raises(ValueError, match="reader_copy"):
        decode(**{field: text})


@pytest.mark.parametrize(
    "brief", ["新工具发布。明天开放。", "先看提示还是看答案？学校将比较两组表现。"]
)
def test_only_one_sentence_in_brief(brief):
    with pytest.raises(ValueError, match="quick_summary"):
        decode(quick_summary=brief)


def test_preserve_decimal_version_and_quoted_title():
    brief = "“为什么？”栏目采用了 2.5 版工具。"
    assert decode(quick_summary=brief).quick_summary == brief
    assert decode(quick_summary="模型 3.1 可以处理 PDF。").summary


def test_internal_spaces_count_before_cleaning():
    with pytest.raises(ValueError, match="summary_must_be"):
        decode(summary="手册" + " " * 148 + "新")


@pytest.mark.parametrize(
    "key, bad",
    [
        ("quick_summary", "一条消息。另一条消息。"),
        ("summary", "介绍。\n第二段"),
        ("summary", "更多信息 https://example.org"),
    ],
)
def test_editor_and_model_share_layout(key, bad):
    from core.serializers import EditItemInput

    data = dict(
        item_id=1,
        title="标题",
        summary="补充细节",
        relevance="参考",
        quick_summary="学校试用新工具。",
    )
    assert EditItemInput(data=data).is_valid()
    invalid = EditItemInput(data={**data, key: bad})
    assert not invalid.is_valid() and key in invalid.errors


def test_reader_contract_excludes_sample_news():
    from core.services.horizon import READER_GUIDE
    from core.services.reading import BRIEF_LIMIT, REPORT_LIMIT

    for limit in (BRIEF_LIMIT, REPORT_LIMIT):
        assert f"{limit}个字符" in READER_GUIDE
    assert "某会议工具" not in READER_GUIDE
    assert "材料二" not in READER_GUIDE
