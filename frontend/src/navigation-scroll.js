export function navigationScroll(to, from, saved) {
  if (saved) return saved;
  if (to.path === "/read")
    return to.hash || from.path === "/read" ? false : { top: 0 };
  if (
    to.path === from.path &&
    ["/archive", "/me/favorites"].includes(to.path)
  ) {
    if (to.hash) return { el: to.hash, top: 96 };
    if (String(to.query.page || "1") === String(from.query.page || "1"))
      return false;
  }
  return to.hash ? { el: to.hash, top: 96 } : { top: 0 };
}
