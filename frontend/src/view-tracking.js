import { api } from "./api";
import { observeReading } from "./view-dwell";
let ready;
const states = new WeakMap();
async function record(id) {
  // One shared bootstrap prevents simultaneous visible cards replacing the cookie.
  if (!ready)
    ready = api("/reading-session/").catch((error) => {
      ready = null;
      throw error;
    });
  await ready;
  return api("/items/" + id + "/view/", { method: "POST" });
}
function connect(element, binding) {
  const value = binding.value;
  const previous = states.get(element);
  if (
    previous &&
    previous.id === value.id &&
    previous.enabled === value.enabled
  ) {
    previous.onCount = value.onCount;
    return;
  }
  previous?.stop();
  const state = { ...value, stop: () => {} };
  if (value.enabled)
    state.stop = observeReading(
      element,
      () => record(value.id),
      (count) => state.onCount(count),
    );
  states.set(element, state);
}
export const vReadView = {
  mounted: connect,
  updated: connect,
  unmounted(element) {
    states.get(element)?.stop();
    states.delete(element);
  },
};
