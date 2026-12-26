"""Rules for independently authored reader briefs and detail reports."""

import re
from dataclasses import dataclass

BRIEF_LIMIT = 50
REPORT_LIMIT = 150


def require_paragraph(text, *, brief=False):
    value = text.strip()
    if len(value.splitlines()) > 1 or re.search(
        r"https?://|^#{1,6}\s|^(?:[-*+]\s|•|\d+[.)、]\s)|^\*\*|"
        r"^(?:速读|速览|正文速览|解读|AI\s*解读|摘要|原文)\s*[：:]|^对普通人来说[，,]",
        value,
        re.I,
    ):
        raise ValueError("reader_copy_requires_plain_text")
    if brief and re.search(r"[。！？!?]\s*[\w\u3400-\u9fff]", value):
        raise ValueError("quick_summary_requires_one_sentence")


def clean_reading_text(text):
    return " ".join(text.split())


def repeats_brief(brief, report):
    def normalized(value):
        return "".join(c.lower() for c in value if c.isalnum())

    detail = normalized(report)
    whole = normalized(brief)
    if whole and whole in detail:
        return True
    # Reusing subject names is fine; copying a complete substantial sentence is not.
    return any(
        len(part) >= 8 and part in detail
        for part in (normalized(s) for s in re.split(r"[。！？!?]", brief))
    )


class CopyProblem(ValueError):
    def __init__(self, field, code, hint):
        super().__init__(code)
        self.field = field
        self.hint = hint


TERMS = {
    "PPG": ("脉搏波", "光电容积"),
    "ICD": ("疾病分类", "疾病编码"),
    "EHR": ("电子病历", "电子健康记录"),
    "AUROC": ("区分能力", "区分度", "曲线下面积"),
    "CLI": ("命令行", "输入指令"),
    "LSEG": ("伦敦证券交易所", "伦交所"),
    "GenAI": ("生成式人工智能", "生成式 AI", "生成式AI"),
}
TERM_KEYS = {term.casefold(): term for term in TERMS}
TERM = re.compile(r"(?<![a-z0-9])(?:" + "|".join(map(re.escape, TERMS)) + r")(?![a-z0-9])", re.I)
# Count measurements, not the digits inside product names, dates or a single range.
BRIEF_NUMBERS = 2
REPORT_NUMBERS = 3
_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?[%％]?"
_QUANTITY = re.compile(
    rf"(?<![A-Za-z\d.])(?:\d{{4}}[-年/]\d{{1,2}}[-月/]\d{{1,2}}日?|"
    rf"{_NUMBER}(?:\s*(?:[-—–~/至到]|比)\s*{_NUMBER})?)(?![A-Za-z\d])"
)


def check_figures(field, text):
    limit = BRIEF_NUMBERS if field == "quick_summary" else REPORT_NUMBERS
    if len(_QUANTITY.findall(text)) > limit:
        raise CopyProblem(
            field,
            "reader_copy_too_many_figures",
            f"请最多保留{limit}组关键数字，优先保留比较对象、样本量与结论，省去次要指标。",
        )


@dataclass(frozen=True)
class SourceNote:
    line: str
    redundant: re.Pattern[str]


SOURCE_NOTES = {
    "preprint": SourceNote(
        "研究状态：预印本，研究结果为作者报告，不代表已通过同行评审。",
        re.compile(
            r"(?:尚未|未经|未经过|未通过|未获|没有经过|尚未经过)同行评审|(?:只见|仅有|仅见|仅据|仅|属)预印本摘要"
        ),
    ),
    "company_statement": SourceNote(
        "信息性质：公司自述，性能与效果尚需独立核验。",
        re.compile(r"性能与效果尚需独立核验|材料未见独立复核|数据来自公司自述"),
    ),
}


def check_source_note(status, brief, detail):
    note = SOURCE_NOTES.get(status)
    if note:
        for field, text in (("quick_summary", brief), ("summary", detail)):
            if note.redundant.search(text or ""):
                raise CopyProblem(
                    field,
                    "reader_copy_repeats_source_note",
                    "来源状态已单列。请保留具体证据、适用范围和限制，省去重复的来源套话。",
                )


READER_GUIDE = (
    f"写给大学生和非技术读者。quick_summary 用一句话写清谁能做什么或研究发现了什么，最多{BRIEF_LIMIT}个字符。"
    f"summary 最多{REPORT_LIMIT}个字符，说明对学习、工作或生活的影响，或说明实验条件，不得重复速览。"
    f"速览至多{BRIEF_NUMBERS}组数字，解读至多{REPORT_NUMBERS}组。优先保留样本量和关键对比，省去次要指标。"
    "两段均用中文纯文本。先讲日常动作，专业缩写用中文解释或省略。不要把选稿理由写进正文。"
    "预印本和公司公告的来源标记由系统另列，不在解读里重复通用免责声明。保留具体限制，如只访谈了哪些人。"
    "区分试用与正式开放、研究计划与结果。公司数据和作者自述须注明来源，不推测材料未说明的效果。"
)


def _field(field, value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise CopyProblem(
            field, f"{field}_must_be_1_to_{limit}_characters", f"请写 1 至 {limit} 字。"
        )
    try:
        require_paragraph(value, brief=field == "quick_summary")
    except ValueError as exc:
        hint = (
            "速览只写一句。"
            if str(exc).startswith("quick_summary")
            else "请写成一段正文，去掉标题、列表、链接和套话。"
        )
        raise CopyProblem(field, str(exc), hint) from exc
    text = clean_reading_text(value)
    if not re.search(r"[\u3400-\u9fff]", text):
        raise CopyProblem(field, "reader_copy_requires_chinese", "请用中文解释具体变化。")
    if text.rstrip("。！.! ") in {
        "值得持续关注",
        "值得关注",
        "赋能千行百业",
        "敬请期待",
        "意义重大",
    }:
        raise CopyProblem(field, "reader_copy_missing_detail", "请具体说明变化或适用条件。")
    check_figures(field, text)
    return text


@dataclass(frozen=True)
class ReaderCopy:
    quick_summary: str | None
    summary: str

    def __post_init__(self):
        brief = (
            None
            if self.quick_summary is None
            else _field("quick_summary", self.quick_summary, BRIEF_LIMIT)
        )
        detail = _field("summary", self.summary, REPORT_LIMIT)
        if brief and repeats_brief(brief, detail):
            raise CopyProblem(
                "summary",
                "summary_must_not_repeat_quick_summary",
                "请补充细节，去掉重复的速览原句。",
            )
        earlier = ""
        for field, text in (("quick_summary", brief or ""), ("summary", detail)):
            for match in TERM.finditer(text):
                key = TERM_KEYS[match[0].casefold()]
                context = earlier + text[: match.start()]
                after = text[match.end() :].lstrip()
                if after.startswith(("(", "（", "即", "是指", "，即")):
                    context += re.split(r"[)）。；]", after, 1)[0]
                if not any(term in context for term in TERMS[key]):
                    raise CopyProblem(
                        field,
                        "reader_copy_unexplained_term",
                        f"请用中文解释 {key}（如“{TERMS[key][0]}”），或省去这个缩写。",
                    )
            earlier += text
        object.__setattr__(self, "quick_summary", brief)
        object.__setattr__(self, "summary", detail)
