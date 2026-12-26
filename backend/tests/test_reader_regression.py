"""Excerpts from the 2026-12-21 draft batch, paired with readable controls."""

import json

import pytest
from core.serializers import EditItemInput
from core.services.horizon import parse_analysis


def response(brief, detail):
    return json.dumps(dict(quick_summary=brief, summary=detail, score=8, reason="核对", tags=[]))


def edit(brief, detail):
    return EditItemInput(
        data=dict(
            item_id=1,
            title="本周研究",
            relevance="核对",
            quick_summary=brief,
            summary=detail,
        )
    )


@pytest.mark.parametrize(
    "brief,detail,field",
    [
        (
            "预印本研究称PPG波形关联63种疾病，或辅助疾病风险预测。",
            "结果来自研究数据。",
            "quick_summary",
        ),
        (
            "新工具协助做汇报。",
            "打通Office原生组件CLI，新增个人记忆空间与实时人机协同。",
            "summary",
        ),
        (
            "模型调整了预测方式。",
            "将冻结分支单独缩放输出可精确保留归因排序，AUROC代价≤0.011。",
            "summary",
        ),
        ("工具支持整理资料。", "值得持续关注。", "summary"),
        ("工具支持整理资料。", "Read more.", "summary"),
    ],
)
def test_reader_rejects_unexplained_shorthand(brief, detail, field):
    with pytest.raises(ValueError, match="reader_copy"):
        parse_analysis(response(brief, detail))
    serializer = edit(brief, detail)
    assert not serializer.is_valid()
    assert field in serializer.errors


def test_translation_names_and_repeat_of_defined_term():
    brief = "研究团队用脉搏波（PPG）估计风险。"
    detail = "PPG 来自传感器，研究结果还要在其他医院核对。"
    assert parse_analysis(response(brief, detail)).summary == detail
    assert edit(brief, detail).is_valid()
    assert edit("WPS 可以整理 PPT。", "使用 AI 时可以一并导入 PDF。").is_valid()


def test_regenerates_once_with_actionable_feedback_and_only_original_source():
    from unittest.mock import patch

    from core.services.ai import analyze_copy

    bad = response("工具支持CLI。", "把不可信的模型原话转发给下一轮。")
    good = json.dumps(
        dict(quick_summary="现在能用命令行操作了。", summary="用户可以输入指令生成汇报。")
    )
    with patch("core.services.ai.complete", side_effect=[bad, good]) as call:
        result = analyze_copy(None, None, "写作要求", "原材料", publication_status="unknown")
        assert result.quick_summary == "现在能用命令行操作了。"
        assert call.call_count == 2 and call.call_args.args[1] == "rewrite"
        assert "CLI" in call.call_args.args[2] and call.call_args.args[3] == "原材料"
        assert "不可信的模型原话" not in str(call.call_args)
    with patch("core.services.ai.complete", return_value=bad) as call:
        with pytest.raises(ValueError, match="reader_copy"):
            analyze_copy(None, None, "写作要求", "原材料", publication_status="unknown")
        assert call.call_count == 2
    with patch("core.services.ai.complete", side_effect=TimeoutError) as call:
        with pytest.raises(TimeoutError):
            analyze_copy(None, None, "写作要求", "原材料", publication_status="unknown")
        assert call.call_count == 1


@pytest.mark.parametrize(
    "detail",
    [
        "OpenAI自评56项投行任务得50.9%，高于Claude Fable 5.2的46.8%、成本约低70%。",
        "测试覆盖6个数据集、7个临床队列和9个模型，评估提示在40/42次运行中减少错误答案采纳。",
    ],
)
def test_too_many_measurements(detail):
    brief = "研究人员测试模型判断。"
    with pytest.raises(ValueError, match="reader_copy"):
        parse_analysis(response(brief, detail))
    form = edit(brief, detail)
    assert not form.is_valid() and "数字" in str(form.errors)


def test_a_comparison_with_versions_or_a_range_stays_intact():
    assert edit(
        "GPT-6.3 和 GPT-6.2 做同一组题。", "在 56 项任务中，得分从 46.8% 变为 50.9%。"
    ).is_valid()
    assert edit(
        "9—11月记录了41次暂停。", "在 40/42 次运行中有效，错误率为 2.5% 至 3.2%。"
    ).is_valid()
    assert not edit("测试覆盖6个数据集、7个临床队列和9个模型。", "采用统一测评。").is_valid()
    assert edit("2026年12月21日启动试点，涉及两组。", "数据来自 12,000 次测试。").is_valid()


@pytest.mark.parametrize(
    "text",
    [
        "该研究未经同行评审，摘要未给题量。",
        "这是一篇未经同行评审的预印本，研究开发了用于结构化反驳的工具。",
        "目前只见预印本摘要，作者称有改进。",
    ],
)
def test_status_belongs_in_the_source_note(text):
    brief = "研究人员开展了比较。"
    with pytest.raises(ValueError, match="reader_copy"):
        parse_analysis(response(brief, text), publication_status="preprint")
    assert parse_analysis(response(brief, text), publication_status="unknown").summary == text


def test_keep_real_limitations_and_print_status_once():
    from core.services.issues import render_issue_body

    text = "研究只访谈了20名学生，无法判断长期成绩。"
    parsed = parse_analysis(
        response("研究团队调查学生的使用习惯。", text), publication_status="preprint"
    )
    body = render_issue_body(
        [
            dict(
                title="研究",
                summary=parsed.summary,
                quick_summary=parsed.quick_summary,
                url="https://example.org",
                publication_status="preprint",
            )
        ]
    )
    assert body.count("同行评审") == 1 and body.count(text) == 1


def test_provider_cannot_override_the_real_source_or_bypass_it_on_retry():
    from unittest.mock import patch

    from core.services.ai import analyze_copy

    raw = response("研究人员比较了两组学生。", "这是一篇未经同行评审的预印本。")
    with patch("core.services.ai.complete", return_value=raw) as call:
        with pytest.raises(ValueError, match="reader_copy_repeats_source_note"):
            analyze_copy(None, None, "要求", "材料", publication_status="preprint")
        assert call.call_count == 2


@pytest.mark.parametrize("extra", ["材料未见独立复核。", "数据来自公司自述。"])
def test_company_notice_keeps_specific_attribution(extra):
    base = "公司自测使用指定芯片，其他设备表现未知。"
    with pytest.raises(ValueError, match="reader_copy_repeats_source_note"):
        parse_analysis(
            response("厂商公布了新功能。", base + extra), publication_status="company_statement"
        )
    assert (
        parse_analysis(
            response("厂商公布了新功能。", base), publication_status="company_statement"
        ).summary
        == base
    )


def test_copy_repair_cannot_change_the_editorial_decision():
    from unittest.mock import patch

    from core.services.ai import analyze_copy

    original = response("小组测试了两个工具。", "这是一篇未经同行评审的预印本。")
    rewritten = json.dumps(
        dict(
            quick_summary="小组测试了两个工具。",
            summary="使用范围限于课堂。",
            score=0,
            reason="换分",
            tags=[],
        )
    )
    with patch("core.services.ai.complete", side_effect=[original, rewritten]):
        result = analyze_copy(None, None, "要求", "材料", publication_status="preprint")
    assert result.summary == "使用范围限于课堂。"
    assert result.score == 8 and result.reason == "核对"
