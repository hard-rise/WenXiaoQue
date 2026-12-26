// Counts a real visible dwell, never merely a component mount or background tab.
export function observeReading(element, send, onCount, env = globalThis) {
  if (!env.IntersectionObserver) return () => {};
  let timer,
    visible = false,
    sent = false,
    disposed = false;
  const reset = () => {
    env.clearTimeout(timer);
    timer = undefined;
  };
  const update = () => {
    reset();
    if (
      disposed ||
      sent ||
      !visible ||
      env.document.visibilityState !== "visible"
    )
      return;
    timer = env.setTimeout(async () => {
      if (
        disposed ||
        sent ||
        !visible ||
        env.document.visibilityState !== "visible"
      )
        return;
      sent = true;
      try {
        const result = await send();
        if (!disposed) onCount(result.view_count);
      } catch {
        /* Statistics must never interrupt reading. A new visit may retry. */
      }
    }, 2000);
  };
  const observer = new env.IntersectionObserver(
    (entries) => {
      const entry = entries.find((entry) => entry.target === element);
      if (!entry) return;
      const next = entry.isIntersecting && entry.intersectionRatio >= 0.4;
      if (next !== visible) {
        visible = next;
        update();
      }
    },
    { threshold: [0, 0.4] },
  );
  observer.observe(element);
  env.document.addEventListener("visibilitychange", update);
  return () => {
    disposed = true;
    reset();
    observer.disconnect();
    env.document.removeEventListener("visibilitychange", update);
  };
}
