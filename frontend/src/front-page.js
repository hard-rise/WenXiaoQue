// Only the latest coherent snapshot can replace what the reader sees.
export function frontPage(request, topics, show, fail) {
  let ticket = 0;
  let ready = false;
  async function refresh() {
    const id = ++ticket;
    try {
      const [sections, issues, featured] = await Promise.all([
        topics("/topics/"),
        request("/issues/"),
        request("/featured/").catch((err) => {
          if (ready) throw err;
          return null;
        }),
      ]);
      if (id !== ticket) return;
      ready = true;
      show({
        sections,
        issues: issues.results.slice(0, 3),
        edition: featured?.edition ?? null,
      });
    } catch (err) {
      if (id === ticket) fail(err.message);
    }
  }
  return {
    refresh,
    cancel() {
      ticket++;
    },
  };
}
