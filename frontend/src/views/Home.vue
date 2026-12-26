<script setup>
import { frontPage } from "../front-page.js";
import TopicMascot from "../components/TopicMascot.vue";
import { onMounted, onUnmounted, ref } from "vue";
import { allPages, api } from "../api";
import IssueCard from "../components/IssueCard.vue";
import FeaturedGallery from "../components/FeaturedGallery.vue";
const featured = ref(null);
const focus = {
  "ai-industry": "新工具能帮你做什么？",
  "ai-math": "AI 怎么解题和证明？",
  "ai-medicine": "从读片到新药研发",
  "ai-computing": "编程、智能体与安全",
  "ai-education": "课堂和自学的新方法",
};
const topics = ref([]),
  issues = ref([]),
  loading = ref(true),
  error = ref("");
const refreshError = ref("");
const page = frontPage(
  api,
  allPages,
  (data) => {
    topics.value = data.sections;
    issues.value = data.issues;
    featured.value = data.edition;
    loading.value = false;
    error.value = refreshError.value = "";
  },
  (message) => {
    if (topics.value.length || issues.value.length)
      refreshError.value = "更新未完成，正在显示上次打开的周刊。";
    else error.value = message;
    loading.value = false;
  },
);
let active = false;
async function load() {
  if (active || document.hidden) return;
  active = true;
  try {
    await page.refresh();
  } finally {
    active = false;
  }
}
onMounted(() => {
  load();
  window.addEventListener("focus", load);
  document.addEventListener("visibilitychange", load);
});
onUnmounted(() => {
  page.cancel();
  window.removeEventListener("focus", load);
  document.removeEventListener("visibilitychange", load);
});
</script>
<template>
  <div class="frontpage">
    <p v-if="error" class="alert" role="alert">
      {{ error }} <button class="link-button" @click="load">重试</button>
    </p>
    <p v-else-if="loading" class="press-loading" role="status">正在打开周刊…</p>
    <template v-else>
      <p v-if="refreshError" role="status">
        {{ refreshError }}
        <button class="link-button" @click="load">重试</button>
      </p>
      <FeaturedGallery v-if="featured?.entries?.length" :edition="featured" />
      <h1 v-else class="desk-title">一周 AI，准点报。</h1>
      <section class="desks">
        <div class="desk-heading"><h2>按主题阅读</h2></div>
        <div class="desk-grid">
          <RouterLink
            v-for="t in topics"
            :key="t.id"
            class="desk"
            :to="{ path: '/read', query: { topic: t.slug } }"
          >
            <TopicMascot :topic="t.slug" :size="100" />
            <strong>{{ t.name }}</strong>
            <span>{{
              t.has_published_issue
                ? focus[t.slug] || t.description
                : "首期筹备中"
            }}</span>
          </RouterLink>
        </div>
      </section>
      <section v-if="issues.length" class="desks">
        <div class="desk-heading">
          <h2>最新周刊</h2>
          <RouterLink to="/archive">会员往期 →</RouterLink>
        </div>
        <div class="issue-grid home-issues">
          <IssueCard v-for="issue in issues" :key="issue.id" :issue="issue" />
        </div>
      </section>
    </template>
  </div>
</template>
