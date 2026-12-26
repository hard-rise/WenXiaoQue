const clean = (text) =>
  String(text || "")
    .replace(/\s+/gu, " ")
    .trim();

export function selectContentLabels(ids, catalog) {
  const found = [],
    counts = { field: 0, focus: 0 };
  for (const id of Array.isArray(ids) ? ids : []) {
    const label = catalog.find((entry) => entry.id === id);
    if (
      !label ||
      found.some((entry) => entry.id === id) ||
      found.length >= 3 ||
      counts[label.group] >= 2
    )
      continue;
    counts[label.group]++;
    found.push(label);
  }
  return found.sort(
    (a, b) => Number(a.group !== "field") - Number(b.group !== "field"),
  );
}

export function inferContentLabels(text, catalog) {
  // Legacy hints only: exclude negative/caution sentences instead of matching
  // isolated keywords in them. A topic subscription itself is not evidence.
  const evidence = String(text || "")
    .split(/\n/u)
    .map((line, index) => ({
      weight: index === 0 ? 100 : index === 1 ? 20 : 1,
      text: line
        .split(/[。！？!?]/u)
        .filter(
          (sentence) =>
            !/不应|不能|不代表|不涉及|不属于|并非|不是|尚不足|不等于|\b(?:not|neither)\b/iu.test(
              sentence,
            ),
        )
        .join("\n"),
    }));
  const ids = catalog
    .map((entry) => ({
      entry,
      score: evidence.reduce(
        (score, line) =>
          score +
          (entry.patterns?.some((pattern) => {
            try {
              return new RegExp(pattern, "iu").test(line.text);
            } catch {
              return false;
            }
          })
            ? line.weight
            : 0),
        0,
      ),
    }))
    .filter((match) => match.score > 0)
    .sort(
      (a, b) =>
        Number(a.entry.group !== "field") - Number(b.entry.group !== "field") ||
        b.score - a.score,
    )
    .map(({ entry }) => entry.id);
  return selectContentLabels(ids, catalog);
}

export function labelsForCard(title, lines, snapshot, catalog) {
  const text = lines
    .filter((line) => !/^(原文|研究状态|信息性质)[：:]/u.test(line))
    .join("\n");
  const sameReviewedContent =
    title === snapshot.title &&
    !!snapshot.summary &&
    clean(text).includes(clean(snapshot.summary)) &&
    (!snapshot.quick_summary ||
      clean(text).includes(clean(snapshot.quick_summary)));
  // An explicit empty list is an editorial choice. Changed full-issue text
  // must not inherit labels from an older AI snapshot.
  if (sameReviewedContent && Array.isArray(snapshot.content_labels))
    return selectContentLabels(snapshot.content_labels, catalog);
  return inferContentLabels(title + "\n" + text, catalog);
}
