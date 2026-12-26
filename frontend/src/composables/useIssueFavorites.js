import { ref } from "vue";
import { api, allPages, session } from "../api";
import { useRoute, useRouter } from "vue-router";
export function useIssueFavorites() {
  const favorites = ref([]),
    busy = ref(null),
    notice = ref("");
  const router = useRouter(),
    route = useRoute();
  async function loadFavorites() {
    if (!session.user?.is_member) {
      favorites.value = [];
      return;
    }
    try {
      favorites.value = await allPages("/me/favorites/");
    } catch {
      notice.value = "收藏暂时无法加载，可以继续阅读，稍后刷新重试。";
    }
  }
  async function toggle(item) {
    if (!session.user?.is_member) return router.push("/me/membership");

    if (busy.value !== null) return;
    busy.value = item.id;
    notice.value = "";
    try {
      const saved = favorites.value.find((f) => f.item === item.id);
      if (saved) {
        await api("/me/favorites/" + saved.id + "/", { method: "DELETE" });
        favorites.value = favorites.value.filter((f) => f.id !== saved.id);
        item.favorite_count = Math.max(0, (item.favorite_count || 0) - 1);
      } else {
        const result = await api("/me/favorites/", {
          method: "POST",
          body: { item: item.id },
        });
        favorites.value.push(result);
        item.favorite_count = result.favorite_count;
      }
    } catch (e) {
      notice.value = e.message;
    } finally {
      busy.value = null;
    }
  }
  return { favorites, busy, notice, loadFavorites, toggle };
}
