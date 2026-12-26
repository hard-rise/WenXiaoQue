<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { computed, ref, watch, onMounted, onBeforeUnmount } from "vue";
import { useRoute } from "vue-router";
import { allPages, api, session } from "../api";
import IssueCard from "../components/IssueCard.vue";
import { createArchiveFeed } from "../archive-feed";
const route = useRoute(),
  topics = ref([]),
  issues = ref([]),
  count = ref(0),
  next = ref(false),
  loading = ref(true),
  error = ref(""),
  topicsError = ref("");
let request = 0;
let lastAppend = false;
const feed = createArchiveFeed(({ topic, page, signal }) =>
  api(`/issues/?archive=1&page=${page}&topic=${encodeURIComponent(topic)}`, { signal }),
);
const topicName = computed(
  () =>
    topics.value.find((t) => t.slug === route.query.topic)?.name || "全部主题",
);
const readerTarget = computed(() => ({
  path: "/read",
  query: route.query.topic ? { topic: route.query.topic } : {},
}));
async function load(reset = true) {
  const id = ++request;
  lastAppend = !reset;
  if (reset) {
    issues.value = [];
    next.value = false;
    count.value = 0;
  }
  loading.value = true;
  error.value = "";
  try {
    const d = await feed.load(String(route.query.topic || ""), {
      append: !reset,
    });
    if (id !== request || !d) return;
    issues.value = d.rows;
    next.value = d.next;
    count.value = d.count;
  } catch (e) {
    if (id === request) error.value = e.message;
  } finally {
    if (id === request) loading.value = false;
  }
}
async function more() {
  if (loading.value || !next.value) return;
  await load(false);
}
async function loadTopics() {
  topicsError.value = "";
  try {
    topics.value = (await allPages("/topics/")).filter(t=>session.user?.member_plan==="all"||t.id===session.user?.member_topic_id);
  } catch (e) {
    topicsError.value = e.message;
  }
}
watch(
  () => route.query.topic,
  () => load(),
  { immediate: true },
);
onMounted(loadTopics);
onBeforeUnmount(() => {
  request++;
  feed.cancel();
});
</script>
<template>
  <div class="archive-shell">
    <section class="page-head archive-head">
      <div>

        <h1>周刊归档</h1>

      </div>
      <RouterLink class="text-link archive-reader-link" :to="readerTarget"
        >去翻报阅读 →</RouterLink
      >
    </section>
    <nav class="tabs archive-tabs" aria-label="按主题筛选">
      <RouterLink
        to="/archive"
        :aria-current="!route.query.topic ? 'page' : undefined"
        :class="{ selected: !route.query.topic }"
        >{{session.user?.member_plan==="single"?"我的栏目":"全部主题"}}</RouterLink
      ><RouterLink
        v-for="t in topics"
        :key="t.id"
        :to="{ path: '/archive', query: { topic: t.slug } }"
        :class="{ selected: route.query.topic === t.slug }"
        :aria-current="route.query.topic === t.slug ? 'page' : undefined"
        ><TopicMascot :topic="t.slug" :size="30" />{{ t.name }}</RouterLink
      >
    </nav>
    <p v-if="topicsError" class="alert" role="alert">
      主题列表暂未加载。<button class="link-button" @click="loadTopics">
        重试
      </button>
    </p>
    <p v-if="error" class="alert" role="alert">
      {{ error }}
      <button class="link-button" @click="load(!lastAppend)">重试</button>
    </p>
    <div class="archive-results-head" aria-live="polite">
      <span>{{ topicName }}</span
      ><span>{{
        loading && !issues.length ? "正在查找…" : `共 ${count} 期`
      }}</span>
    </div>
    <div class="archive-results" :aria-busy="loading">
      <div class="issue-grid" v-if="issues.length">
        <IssueCard v-for="i in issues" :key="i.id" :issue="i" />
      </div>
      <p v-if="loading" class="empty" role="status">正在加载周刊…</p>
      <div v-else-if="!issues.length && !error" class="empty bordered">
        <h2>这个方向的周刊还在准备中</h2>
        <p>发布后即可阅读；你也可以先订阅，等待邮件提醒。</p>
        <RouterLink to="/me" class="text-link">选择订阅主题</RouterLink>
      </div>
      <button
        v-if="next && !error"
        class="button secondary load-more"
        :disabled="loading"
        @click="more"
      >
        加载更多
      </button>
    </div>
  </div>
</template>
