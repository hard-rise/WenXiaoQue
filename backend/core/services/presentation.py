"""Derived reading index from approved issue text, never a rewrite of source snapshots."""

import hashlib
import json
import re

from core.models import ItemReading

from .content_labels import CATALOG, normalize_labels
from .reading import clean_reading_text

VERSION = 1


def excerpt(text, limit=50):
    text = clean_reading_text(text)
    if len(text) <= limit:
        return text
    sentence = re.split(r"(?<=[。！？])", text)[0]
    if len(sentence) <= limit:
        return sentence
    clauses = re.findall(r"[^，；：]+[，；：]?", sentence)
    prefix = ""
    for clause in clauses:
        if len(prefix + clause) > limit:
            break
        prefix += clause
    if prefix and not re.match(r"^(据.{1,16}(报道|介绍|摘要)|报道称|据了解)[，；：]?$", prefix):
        return re.sub(r"[，；：]$", "。", prefix)
    return text[: limit - 1].rstrip("，、；： ") + "…"


def infer_labels(text):
    scores = []
    for order, entry in enumerate(CATALOG):
        score = 0
        for i, line in enumerate(text.splitlines()):
            line = " ".join(
                s
                for s in re.split(r"[。！？!?]", line)
                if not re.search(
                    r"不应|不能|不代表|不涉及|不属于|并非|不是|尚不足|不等于|\b(?:not|neither)\b",
                    s,
                    re.I,
                )
            )
            if any(re.search(p, line, re.I) for p in entry.get("patterns", [])):
                score += 100 if i == 0 else 20 if i == 1 else 1
        if score:
            scores.append((entry["group"] != "field", -score, order, entry["id"]))
    return normalize_labels([r[3] for r in sorted(scores)])


def remove_brief(text, brief):
    def normalized(value):
        return "".join(c.lower() for c in value if c.isalnum())

    keys = [brief] + re.findall(r"[^。！？!?]+[。！？!?]*", brief)
    for i, key in enumerate(keys):
        key = normalized(key)
        if not key or (i > 0 and len(key) < 8):
            continue
        while True:
            offsets, plain = [], ""
            for pos, char in enumerate(text):
                part = normalized(char)
                plain += part
                offsets.extend([pos] * len(part))
            at = plain.find(key)
            if at < 0:
                break
            text = text[: offsets[at]] + text[offsets[at + len(key) - 1] + 1 :]
    return text.strip(" 。！？!?，；：、")


def reading_cards(issue):
    items = list(issue.items.all())
    sections = []
    for line in issue.body.splitlines():
        match = re.match(r"^(\d+)[.、]\s+(.+)$", line)
        if match:
            sections.append({"number": int(match[1]), "title": match[2], "lines": []})
        elif sections:
            sections[-1]["lines"].append(line)
    structured = len(sections) == len(items) and all(
        s["number"] == i + 1 for i, s in enumerate(sections)
    )
    result = []
    for i, item in enumerate(items):
        snap = item.snapshot
        if not structured:
            result.append(
                (
                    item,
                    {
                        "title": snap.get("title", "周刊条目"),
                        "brief": "请查看本期审核后的完整编辑稿。",
                        "detail": [],
                        "labels": [],
                        "notes": [],
                        "shortened": False,
                        "structured": False,
                    },
                )
            )
            continue
        section = sections[i]
        lines = [x.strip() for x in section["lines"] if x.strip()]
        explicit = next(
            (re.sub(r"^速读[：:]\s*", "", x) for x in lines if re.match(r"^速读[：:]", x)), ""
        )
        valid = bool(explicit and len(explicit) <= 50)
        content = [
            x for x in lines if not re.match(r"^(速读|关注点|原文|研究状态|信息性质)[：:]", x)
        ]
        brief = explicit if valid else excerpt(content[0] if content else "")
        supplementary = [
            x
            for x in lines
            if not re.match(r"^(速读|原文|研究状态|信息性质)[：:]", x)
            and not (valid and re.match(r"^关注点[：:]", x))
        ]
        detail, count, shortened = [], 0, False
        for line in supplementary:
            text = remove_brief(re.sub(r"^关注点[：:]\s*", "", line), brief)
            kept = ""
            for sentence in re.findall(r"[^。！？!?]+[。！？!?]*", text):
                if count + len(sentence) > 150:
                    shortened = True
                    break
                count += len(sentence)
                kept += sentence
            if kept:
                detail.append(kept)
            if shortened:
                break
        same = (
            section["title"] == snap.get("title")
            and snap.get("summary")
            and clean_reading_text(snap["summary"]) in clean_reading_text("\n".join(lines))
        )
        same = same and (
            not snap.get("quick_summary")
            or clean_reading_text(snap["quick_summary"]) in clean_reading_text("\n".join(lines))
        )
        label_text = (
            section["title"]
            + "\n"
            + "\n".join(x for x in lines if not re.match(r"^(原文|研究状态|信息性质)[：:]", x))
        )
        labels = (
            normalize_labels(snap["content_labels"])
            if same and isinstance(snap.get("content_labels"), list)
            else infer_labels(label_text)
        )
        result.append(
            (
                item,
                {
                    "title": section["title"],
                    "brief": brief,
                    "detail": detail,
                    "labels": labels,
                    "structured": True,
                    "shortened": shortened,
                    "notes": [x for x in lines if re.match(r"^(研究状态|信息性质)[：:]", x)],
                },
            )
        )
    return result


def index_issue(issue):
    for item, data in reading_cards(issue):
        digest = hashlib.sha256(
            json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        ItemReading.objects.update_or_create(
            item=item,
            defaults={
                "data": data,
                "search_text": "\n".join([data["title"], data["brief"], *data["detail"]]),
                "labels": data["labels"],
                "version": VERSION,
                "digest": digest,
            },
        )
