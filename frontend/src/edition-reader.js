// The cache is scoped to one mounted reader and contains public editions only.
export function createEditionReader(
  fetchEdition,
  { ttl = 60_000, limit = 8, now = Date.now } = {},
) {
  const cache = new Map();
  let active = null;
  function cancel() {
    active?.abort();
    active = null;
  }
  function peek(id) {
    const key = String(id);
    const hit = cache.get(key);
    if (!hit || now() - hit.at >= ttl) {
      cache.delete(key);
      return null;
    }
    cache.delete(key);
    cache.set(key, hit);
    return hit.value;
  }
  async function open(id, { force = false } = {}) {
    cancel();
    const key = String(id);
    if (force) cache.delete(key);
    const hit = peek(key);
    if (hit) return hit;
    const controller = new AbortController();
    active = controller;
    try {
      const value = await fetchEdition(id, { signal: controller.signal });
      // Even a transport which ignores abort must never cache a stale response.
      if (controller.signal.aborted)
        throw new DOMException("Superseded", "AbortError");
      cache.set(key, { at: now(), value });
      while (cache.size > limit) cache.delete(cache.keys().next().value);
      return value;
    } finally {
      if (active === controller) active = null;
    }
  }
  return {
    peek,
    open,
    cancel,
    clear() {
      cancel();
      cache.clear();
    },
  };
}
