<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { computed, ref } from "vue";
import { api, session, safeUrl } from "../api";
import { useRouter, useRoute } from "vue-router";
import EngagementStats from "./EngagementStats.vue";
const props = defineProps({
  item: { type: Object, required: true },
  favoriteId: Number,
});
const emit = defineEmits(["changed"]);
const router = useRouter(),
  route = useRoute(),
  busy = ref(false),
  error = ref("");
const current = ref(props.favoriteId || null);
const count = ref(props.item.favorite_count || 0);
const reading = computed(() => props.item.reading || {});
const labels = computed(() => props.item.labels || []);
async function toggle() {
  if (!session.user?.is_member) return router.push("/me/membership");

  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    if (current.value) {
      await api("/me/favorites/" + current.value + "/", { method: "DELETE" });
      current.value = null;
      count.value = Math.max(0, count.value - 1);
    } else {
      const value = await api("/me/favorites/", {
        method: "POST",
        body: { item: props.item.id },
      });
      current.value = value.id;
      count.value = value.favorite_count;
    }
    emit("changed", {
      id: props.item.id,
      favoriteId: current.value,
      count: count.value,
    });
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <article class="news-card" :id="'item-' + item.id">
    <div class="news-card-meta">
      <span class="topic-with-mascot"
        ><TopicMascot :topic="item.topic_name" :size="28" />{{
          item.topic_name
        }}</span
      >
      <span v-if="item.snapshot?.publication_status === 'preprint'" class="pill"
        >预印本 · 未经同行评审</span
      >
      <span
        v-else-if="item.snapshot?.publication_status === 'company_statement'"
        class="pill"
        >公司自述 · 待核验</span
      >
    </div>
    <h2>{{ reading.title || item.snapshot?.title }}</h2>
    <div class="news-brief">
      <span class="brief-label">正文速览</span>
      <p>{{ reading.brief }}</p>
    </div>
    <ul v-if="labels.length" class="content-labels" aria-label="内容分类">
      <li v-for="label in labels" :key="label.id" class="pill">
        <TopicMascot
          v-if="label.group === 'field'"
          :topic="label.id"
          :size="24"
        />{{ label.label }}
      </li>
    </ul>
    <div class="news-card-actions">
      <div class="news-original-actions">
        <a
          class="source-button"
          v-if="safeUrl(item.snapshot?.url) !== '#'"
          :href="safeUrl(item.snapshot.url)"
          target="_blank"
          rel="noopener noreferrer"
          >阅读原文</a
        >
        <RouterLink
          class="text-link"
          :to="{
            path: '/read',
            query: { issue: item.issue_id },
            hash: '#item-' + item.id,
          }"
          >所在周刊</RouterLink
        >
      </div>
      <div class="favorite-control">
        <EngagementStats :views="item.view_count || 0" :favorites="count" />
        <button
          class="link-button favorite-button"
          :aria-pressed="!!current"
          :disabled="busy"
          @click="toggle"
        >
          {{ current ? "已收藏" : session.user?.is_member ? "收藏" : "会员收藏" }}
        </button>
      </div>
    </div>
    <p v-if="error" class="alert" role="alert">{{ error }}</p>
    <details v-if="reading.detail?.length" class="report-disclosure">
      <summary><span>AI 解读</span></summary>
      <div class="report-content">
        <div class="report-meta">
          <span>AI 整理 · 人工审核</span
          ><span>{{
            item.snapshot?.content_state === "full" ? "已获取正文" : "源内摘要"
          }}</span
          ><span>以原文为准</span>
        </div>
        <p v-for="line in reading.detail" :key="line">{{ line }}</p>
      </div>
    </details>
  </article>
</template>
