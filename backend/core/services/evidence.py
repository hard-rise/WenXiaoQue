"""Review hints from saved input; never reconstructed from a newer article."""


def analysis_evidence(analysis):
    snapshot = analysis.input_snapshot or {}
    state = snapshot.get("state", "unknown")
    publication = snapshot.get("publication_status", "unknown")
    warnings = []
    if not snapshot.get("content"):
        warnings.append("未保存当次输入材料，无法据此核对 AI 解读。")
    if state in {"summary", "extract_failed", "title_only"}:
        warnings.append("当次材料有限，不能视为已阅读全文或论文。")
    if "publication_status" not in snapshot:
        warnings.append("历史记录未保存发表状态，请另行核对来源。")
    elif publication == "preprint":
        warnings.append("预印本不代表已经同行评审，研究结果应注明作者报告。")
    elif publication == "company_statement":
        warnings.append("公司自述的性能与效果需注明出处，不能视为独立验证。")
    if snapshot.get("truncated"):
        warnings.append("输入材料已截断，模型未读取已保存正文的全部内容。")
    evaluative = (analysis.summary or "") + (analysis.reason or "")
    if any(
        term in evaluative
        for term in ("方法严谨", "显著学术价值", "实质性突破", "商业可行性", "独立证实")
    ):
        warnings.append("含较强评价性表述，请核对依据；此提示不代表已判定内容错误。")
    return {
        "title": snapshot.get("title", ""),
        "content": snapshot.get("content", ""),
        "state": state,
        "publication_status": publication,
        "published_at": snapshot.get("published_at"),
        "truncated": snapshot.get("truncated"),
        "warnings": warnings,
    }
