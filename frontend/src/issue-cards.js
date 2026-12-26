import { labelsForCard } from "./content-labels.js";

const briefPattern = /^速读[：:]\s*/;
const headingPattern = /^(\d+)[.、]\s+(.+)$/;
const clean = (text) =>
  String(text || "")
    .replace(/\s+/gu, " ")
    .trim();
const normalized = (text) =>
  clean(text)
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]/gu, "");

export function excerpt(text, limit = 50) {
  const normalized = String(text || "")
    .replace(/\s+/gu, " ")
    .trim();
  const chars = Array.from(normalized);
  if (chars.length <= limit) return normalized;
  const sentence = normalized.match(/^.*?[。！？]/u)?.[0];
  if (sentence && Array.from(sentence).length <= limit) return sentence;
  return (
    chars
      .slice(0, limit - 1)
      .join("")
      .replace(/[，、；：\s]+$/u, "") + "…"
  );
}

function legacyBrief(text) {
  const full = clean(text);
  const firstSentence = full.match(/^.*?[。！？]/u)?.[0] || full;
  if (Array.from(firstSentence).length <= 50) return firstSentence;
  let prefix = "";
  for (const clause of firstSentence.match(/[^，；：]+[，；：]?/gu) || []) {
    if (Array.from(prefix + clause).length > 50) break;
    prefix += clause;
  }
  if (
    prefix &&
    !/^(?:据.{1,16}(?:报道|介绍|摘要)|报道称|据了解)[，；：]?$/u.test(prefix)
  )
    return prefix.replace(/[，；：]$/u, "。");
  return excerpt(full);
}

// Ignore punctuation/spacing when finding a repeated brief, but retain exact
// reviewed wording in the remaining detail. Shared names are not duplicates.
function withoutBrief(text, brief) {
  const keys = [brief, ...(brief.match(/[^。！？!?]+[。！？!?]*/gu) || [])]
    .map(normalized)
    .filter((key, i) => key && (i === 0 || key.length >= 8));
  let value = clean(text);
  for (const key of keys) {
    let chars, offsets, plain, at;
    do {
      chars = Array.from(value);
      offsets = [];
      plain = chars
        .map((char, i) => {
          const word = normalized(char);
          for (let j = 0; j < word.length; j++) offsets.push(i);
          return word;
        })
        .join("");
      at = plain.indexOf(key);
      if (at >= 0) {
        chars.splice(
          offsets[at],
          offsets[at + key.length - 1] - offsets[at] + 1,
        );
        value = chars
          .join("")
          .replace(/^[\s。！？!?，；：、]+/u, "")
          .trim();
      }
    } while (at >= 0);
  }
  return value;
}

function detailWithinLimit(lines, limit = 150) {
  const result = [];
  let count = 0,
    shortened = false;
  for (const line of lines) {
    const sentences = line.match(/[^。！？!?]+[。！？!?]*/gu) || [];
    const kept = [];
    for (const sentence of sentences) {
      const length = Array.from(sentence).length;
      if (count + length > limit) {
        shortened = true;
        break;
      }
      kept.push(sentence);
      count += length;
    }
    if (kept.length) result.push(kept.join(""));
    if (shortened) break;
  }
  return { detail: result, shortened };
}

// Read from the approved body, not older AI snapshots. This also preserves
// edits made directly in the full-issue editor.
export function issueCards(issue, catalog = []) {
  const lines = (issue.body || "").split(/\r?\n/);
  const intro = [],
    sections = [];
  let section;
  for (const line of lines) {
    const heading = line.match(headingPattern);
    if (heading) {
      section = { position: Number(heading[1]), title: heading[2], lines: [] };
      sections.push(section);
    } else if (section) {
      section.lines.push(line);
    } else {
      intro.push(line);
    }
  }
  const structured =
    sections.length === issue.items.length &&
    sections.every((s, index) => s.position === index + 1);
  // The reviewed body is numbered consecutively, even after an editor removes
  // an item. Stored item positions may retain gaps; the API keeps their order.
  const cards = issue.items.map((item, index) => {
    const approved = structured ? sections[index] : null;
    const reviewedLines =
      approved?.lines.filter(
        (line) => line.trim() && !briefPattern.test(line),
      ) || [];
    const originalLinks = reviewedLines.filter((line) =>
      /^原文[：:]/u.test(line),
    );
    if (item.reading?.structured) {
      const read = item.reading;
      return {
        item,
        number: index + 1,
        title: read.title,
        brief: read.brief,
        briefKind: "summary",
        detail: read.detail,
        contentLabels: catalog.filter((label) =>
          read.labels.includes(label.id),
        ),
        notes: read.notes,
        originalLinks,
        shortened: read.shortened,
      };
    }
    const explicit = approved?.lines
      .find((line) => briefPattern.test(line))
      ?.replace(briefPattern, "")
      .trim();
    const validBrief = explicit && Array.from(explicit).length <= 50;
    const fallback = reviewedLines.find(
      (line) => !/^(关注点|原文|研究状态|信息性质)[：:]/u.test(line),
    );
    const brief = validBrief ? explicit : legacyBrief(fallback);
    const notes = reviewedLines.filter((line) =>
      /^(研究状态|信息性质)[：:]/u.test(line),
    );
    const supplementary = reviewedLines
      .filter((line) => !/^(原文|研究状态|信息性质)[：:]/u.test(line))
      .filter((line) => !validBrief || !/^关注点[：:]/u.test(line))
      .map((line) => withoutBrief(line.replace(/^关注点[：:]\s*/u, ""), brief))
      .filter(Boolean);
    const { detail, shortened } = detailWithinLimit(supplementary);

    return {
      item,
      number: index + 1,
      title: approved?.title || item.snapshot.title,
      brief: brief || "请展开本期编辑稿，查看审核后的完整内容。",
      briefKind: validBrief ? "summary" : "excerpt",
      detail,
      contentLabels: approved
        ? labelsForCard(approved.title, approved.lines, item.snapshot, catalog)
        : [],
      notes,
      originalLinks,
      shortened,
    };
  });
  return {
    cards,
    intro: structured ? intro.filter((line) => line.trim() && line.trim() !== issue.coverage?.note) : [],
    unstructuredBody: structured ? "" : issue.body || "",
  };
}
