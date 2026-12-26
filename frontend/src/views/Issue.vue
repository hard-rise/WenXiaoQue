<script setup>
import { ref, watch, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api } from "../api";
import { useIssueFavorites } from "../composables/useIssueFavorites";
import IssueContent from "../components/IssueContent.vue";
const route = useRoute(),
  router = useRouter(),
  issue = ref(null),
  error = ref("");
const { favorites, busy, notice, loadFavorites, toggle } = useIssueFavorites();
watch(
  () => route.params.id,
  async (id) => {
    issue.value = null;
    error.value = "";
    try {
      issue.value = await api("/issues/" + id + "/");
      await loadFavorites();
      await nextTick();
      if (/^#item-\d+$/.test(route.hash))
        document
          .getElementById(route.hash.slice(1))
          ?.scrollIntoView({ block: "start" });
    } catch (e) {
      error.value = e.status === 404 ? "未找到可阅读的刊期。往期周刊需登录会员账号。" : e.message;
    }
  },
  { immediate: true },
);
</script>
<template>
  <RouterLink to="/read" class="back-link issue-back-link"
    >返回读周刊</RouterLink
  >
  <RouterLink
    v-if="issue"
    class="text-link classic-reader-link"
    :to="{ path: '/read', query: { issue: issue.id }, hash: route.hash }"
    >用翻报方式阅读 →</RouterLink
  >
  <p v-if="error" class="alert" role="alert">{{ error }}</p>
  <p v-else-if="!issue" class="empty">正在打开周刊…</p>
  <IssueContent
    v-else
    :issue="issue"
    :favorites="favorites"
    :busy="busy"
    @favorite="toggle"
  >
    <template #notice
      ><p v-if="notice" class="alert" role="alert">{{ notice }}</p></template
    >
  </IssueContent>
</template>
