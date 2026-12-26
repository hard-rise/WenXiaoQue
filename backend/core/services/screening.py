"""Cheap, shared candidate screening. Inclusion is still decided by AI and an editor."""

import re


def matches(text, word):
    word = word.strip().lower()
    if not word:
        return False
    if re.fullmatch(r"[a-z0-9 .+-]+", word):
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text))
    return word in text


def relevant_text(title, content, topic, categories=()):
    # Discard explicitly negated clauses rather than matching "not a mathematical proof".
    text = " ".join([title, content[:12000], *categories]).lower()
    text = " ".join(
        part
        for part in re.split(r"[。！？!?;；\n]", text)
        if not re.search(
            r"不涉及|与.{0,12}无关|\b(?:not related to|unrelated to|without ai)\b", part
        )
    )
    groups = topic.config.get("keyword_groups", [])
    return all(any(matches(text, word) for word in group) for group in groups)


def relevant(article, topic):
    return relevant_text(article.title, article.content, topic)
