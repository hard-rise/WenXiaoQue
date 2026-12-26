// Keep prose as text nodes; never interpret the issue body as HTML.
export function linkifyText(text) {
  const parts = [];
  const pattern = /https?:\/\/[^\s<>"'“”‘’，。；！？、（）【】《》]+/giu;
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    let candidate = match[0];
    // Sentence punctuation is not part of the destination. Keep balanced URL
    // parentheses, such as a Wikipedia article name.
    while (candidate) {
      const last = candidate.at(-1);
      const opening = { ")": "(", "]": "[", "}": "{" }[last];
      if (/[.,;:!?]/.test(last)) {
        candidate = candidate.slice(0, -1);
      } else if (
        opening &&
        candidate.split(last).length > candidate.split(opening).length
      ) {
        candidate = candidate.slice(0, -1);
      } else {
        break;
      }
    }
    let url;
    try {
      url = new URL(candidate);
      if (
        !["http:", "https:"].includes(url.protocol) ||
        url.username ||
        url.password
      )
        continue;
    } catch {
      continue;
    }
    if (match.index > cursor)
      parts.push({ text: text.slice(cursor, match.index) });
    parts.push({ text: candidate, href: url.href });
    cursor = match.index + candidate.length;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor) });
  return parts;
}
