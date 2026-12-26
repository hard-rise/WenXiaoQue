"""Transparent editorial rubric. Scores do not assert scientific truth."""

DIMENSIONS = {"impact": 30, "progress": 25, "evidence": 25, "relevance": 15, "timeliness": 5}
RUBRIC = {
    "impact": "影响范围：0无明确影响，1局部尝试，3影响一个领域，5跨领域且有广泛实际影响",
    "progress": "实质进展：0重复宣传，1小幅改动，3明确新能力，5有充分依据的关键进展",
    "evidence": "证据充分性：0无来源，1转述不清，2仅宣称，3原始材料支持具体事实与条件，4有独立佐证，5有多方复核或复现",
    "relevance": "读者相关性：0与AI无关，1间接关系，3对目标读者有用，5直接影响学习研究或开发决策",
    "timeliness": "时效性：0旧闻无新进展，1较旧背景，3本期新增细节，5本期首次公开的重要变化",
}


def normalize_assessment(value):
    if not isinstance(value, dict):
        return {}
    scores, reasons = value.get("scores", {}), value.get("reasons", {})
    if set(scores) != set(DIMENSIONS) or any(
        type(scores[k]) is not int or not 0 <= scores[k] <= 5 for k in DIMENSIONS
    ):
        return {}
    if any(
        not isinstance(reasons.get(k), str) or not reasons[k].strip() or len(reasons[k]) > 300
        for k in DIMENSIONS
    ):
        return {}
    return {"scores": scores, "reasons": {k: reasons[k].strip() for k in DIMENSIONS}}


def total_score(value):
    checked = normalize_assessment(value)
    return sum(checked["scores"][k] * w // 5 for k, w in DIMENSIONS.items()) if checked else 0


def importance_prompt():
    return (
        "\n增加 importance 对象：scores 和 reasons 各包含 impact、progress、evidence、relevance、timeliness。"
        "scores为0至5整数，reasons各为300字符内的具体依据。"
        + "；".join(RUBRIC.values())
        + "。仅据提供材料评分；摘要有限时必须降低证据分，不能因标题含‘突破’‘首次’加分。"
        "原始公告可以证实发布事实，但不能独立证实性能宣称。评分是编辑建议，不能冒充已核验事实。"
    )
