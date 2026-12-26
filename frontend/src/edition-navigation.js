const beijing = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
export function periodKey(value) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "";
  const parts = Object.fromEntries(
    beijing.formatToParts(date).map((x) => [x.type, x.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}
export function periodLabel(edition) {
  if (!edition) return "";
  const start = periodKey(edition.period_start);
  const end = periodKey(
    new Date(new Date(edition.period_end).getTime() - 86400000),
  );
  if (!start || !end) return "";
  return (
    start.replaceAll("-", ".") +
    " — " +
    (end.slice(0, 4) === start.slice(0, 4) ? end.slice(5) : end).replaceAll(
      "-",
      ".",
    )
  );
}
export function editionPeriods(editions) {
  return [
    ...new Map(
      editions
        .filter((e) => periodKey(e.period_start))
        .map((e) => [periodKey(e.period_start), e]),
    ).entries(),
  ]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([key, e]) => ({ key, label: periodLabel(e) }));
}
export function resolveEdition(editions, query, topics) {
  if (query.issue) {
    const issue = editions.find((e) => String(e.id) === String(query.issue));
    return {
      issue: issue || null,
      topic: issue?.topic.slug || "",
      week: issue ? periodKey(issue.period_start) : "",
      invalid: !issue,
    };
  }
  const topic = String(
    query.topic || editions[0]?.topic.slug || topics[0]?.slug || "",
  );
  const candidates = editions.filter((e) => e.topic.slug === topic);
  const week = String(
    query.week ||
      periodKey(candidates[0]?.period_start || editions[0]?.period_start),
  );
  return {
    topic,
    week,
    issue: candidates.find((e) => periodKey(e.period_start) === week) || null,
    invalid: !!topic && !topics.some((t) => t.slug === topic),
  };
}
export function adjacentEditions(editions, topic, week) {
  const rows = editions
    .filter((e) => e.topic.slug === topic)
    .sort((a, b) =>
      periodKey(b.period_start).localeCompare(periodKey(a.period_start)),
    );
  return {
    older: rows.find((e) => periodKey(e.period_start) < week) || null,
    newer: rows.filter((e) => periodKey(e.period_start) > week).at(-1) || null,
  };
}
export const readerLink = (issue, item) => ({
  path: "/read",
  query: { issue: String(issue) },
  ...(item ? { hash: "#item-" + item } : {}),
});
