"""Conservative checks for source text, not a claim that an article is trustworthy."""

import re

from bs4 import BeautifulSoup

BLOCK_TITLES = re.compile(
    r"client challenge|just a moment|access denied|verify (?:you|your)|captcha|"
    r"security check|sign in|log in|登录|人机验证|安全验证",
    re.I,
)
BLOCK_TEXT = re.compile(
    r"verify you are human|enable javascript and cookies to continue|"
    r"checking your browser before accessing|unusual traffic from your computer|"
    r"please complete the security check|请完成.{0,8}验证",
    re.I,
)


def plain(value):
    return BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True)


def usable_content(content, title=""):
    if not content or BLOCK_TEXT.search(content[:2500]):
        return False
    # Nature and some other feeds put title/date/DOI in content:encoded.
    remaining = content.replace(title, "") if title else content
    remaining = re.sub(r"https?://\S+|doi\s*:\s*\S+", "", remaining, flags=re.I)
    remaining = re.sub(
        r"npj digital medicine|published online|published|\d+|november|october|"
        r"january|february|march|april|may|june|july|august|september|december",
        "",
        remaining,
        flags=re.I,
    )
    return len(re.sub(r"[\W_]", "", remaining, flags=re.UNICODE)) >= 60


def feed_content(entry, title, preprint=False):
    full = entry.get("content") or []
    rich = full[0].get("value", "") if full else ""
    summary = entry.get("summary", entry.get("description", ""))
    text = plain(rich or summary)
    usable = usable_content(text, title)
    # content:encoded can be a teaser: require substantial, non-truncated text.
    substantial = len(text) >= 600 and not re.search(
        r"(?:read more|continue reading|阅读更多|阅读全文|…|\.\.\.)\s*$", text, re.I
    )
    state = "full" if rich and substantial and usable and not preprint else "summary"
    if not usable:
        state = "title_only"
    return text, state, usable


def valid_page(html, text, title):
    soup = BeautifulSoup(html, "html.parser")
    page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if BLOCK_TITLES.search(page_title) or BLOCK_TEXT.search(soup.get_text(" ", strip=True)[:2500]):
        return False
    if len(text) < 200 or not usable_content(text, title):
        return False
    # A successful HTTP response must still be the requested article, not a feed index.
    if title:
        words = re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", title.lower())
        haystack = (page_title + " " + text[:2000]).lower()
        if words and not any(word in haystack for word in words):
            return False
    return True
