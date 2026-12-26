// Advance pagination only after a successful response, never after a failed attempt.
export function createArchiveFeed(fetchPage) {
  let active,
    revision = 0;
  let committed = { topic: null, page: 0, rows: [], count: 0, next: false };
  return {
    async load(topic = "", { append = false } = {}) {
      const seq = ++revision;
      active?.abort();
      const controller = new AbortController();
      active = controller;
      const previous = committed;
      const continuing =
        append && previous.topic === topic && previous.page > 0;
      const page = continuing ? previous.page + 1 : 1;
      try {
        const data = await fetchPage({
          topic,
          page,
          signal: controller.signal,
        });
        if (seq !== revision || controller.signal.aborted) return null;
        const rows = continuing
          ? [...previous.rows, ...data.results]
          : data.results;
        committed = {
          topic,
          page,
          rows: [...new Map(rows.map((row) => [row.id, row])).values()],
          count: data.count,
          next: !!data.next,
        };
        return committed;
      } catch (error) {
        if (
          seq !== revision ||
          controller.signal.aborted ||
          error.name === "AbortError"
        )
          return null;
        throw error;
      } finally {
        if (active === controller) active = null;
      }
    },
    cancel() {
      revision++;
      active?.abort();
      active = null;
    },
  };
}
