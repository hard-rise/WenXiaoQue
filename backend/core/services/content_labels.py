"""One extensible catalogue for AI suggestions, editor choices and reader tags."""

import json
from pathlib import Path

CATALOG = json.loads(
    (Path(__file__).resolve().parents[1] / "content_labels.json").read_text(encoding="utf-8")
)
LABEL_BY_ID = {row["id"]: row for row in CATALOG}


def normalize_labels(values):
    if not isinstance(values, list):
        return []
    labels, counts = [], {"field": 0, "focus": 0}
    for value in values:
        if not isinstance(value, str) or value not in LABEL_BY_ID or value in labels:
            continue
        group = LABEL_BY_ID[value]["group"]
        if len(labels) >= 3 or counts[group] >= 2:
            continue
        labels.append(value)
        counts[group] += 1
    return sorted(labels, key=lambda value: LABEL_BY_ID[value]["group"] != "field")


def classification_prompt():
    options = "; ".join(f"{row['id']}={row['label']}({row['group']})" for row in CATALOG)
    return (
        "\ntags为读者分类标签的ID数组，只能从以下词表选择："
        + options
        + "。field是涉及领域，focus是具体重点。合计最多3个，每组最多2个，不必填满；不确定返回空数组。"
        "只按文章实际贡献或应用分类，不能因为出版社或公司名称被提及就贴企业资讯标签。"
        "数学评测不是数学研究突破；形式化器不一定是数学证明；不能按否定句中的词贴标签。"
        "医学、教育仅在材料实际涉及这些应用时选择。不要生成词表外ID。"
    )
