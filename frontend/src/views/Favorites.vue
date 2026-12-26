<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { computed, onMounted, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api } from "../api";
import NewsCard from "../components/NewsCard.vue";
const route = useRoute(),
  router = useRouter(),
  catalog = ref([]),
  rows = ref([]),
  count = ref(0);
const loading = ref(true),
  error = ref(""),
  facets = ref({}),
  search = ref(String(route.query.q || ""));
let sequence = 0,
  timer,
  controller;
onBeforeUnmount(() => {
  clearTimeout(timer);
  sequence++;
  controller?.abort();
});
const fieldLabels = computed(() =>
  catalog.value.filter((x) => x.group === "field"),
);
const focusLabels = computed(() =>
  catalog.value.filter((x) => x.group === "focus"),
);
const page = computed(() => Math.max(1, Number(route.query.page) || 1));
function change(values) {
  clearTimeout(timer);
  router.replace({
    path: "/me/favorites",
    query: {
      ...route.query,
      q: search.value.trim() || undefined,
      ...values,
      page: values.page || undefined,
    },
  });
}
function find() {
  clearTimeout(timer);
  timer = setTimeout(
    () => change({ q: search.value.trim() || undefined }),
    300,
  );
}
async function load() {
  const seq = ++sequence;
  controller?.abort();
  const current = new AbortController();
  controller = current;
  loading.value = true;
  error.value = "";
  const params = new URLSearchParams();
  for (const key of ["q", "field", "focus", "ordering", "page"])
    if (route.query[key]) params.set(key, String(route.query[key]));
  try {
    const [data, f] = await Promise.all([
      api("/me/favorites/?" + params, { signal: current.signal }),
      api(
        "/me/favorites/facets/?q=" +
          encodeURIComponent(String(route.query.q || "")),
        { signal: current.signal },
      ),
    ]);
    if (seq !== sequence) return;
    rows.value = data.results;
    count.value = data.count;
    facets.value = f.counts;
    if (!rows.value.length && page.value > 1 && count.value)
      change({ page: page.value - 1 });
  } catch (e) {
    if (seq !== sequence || e.name === "AbortError") return;
    current.abort();
    if (seq === sequence && e.status === 404 && page.value > 1) {
      change({ page: 1 });
      return;
    }
    if (seq === sequence) error.value = e.message;
  } finally {
    if (controller === current) controller = null;
    if (seq === sequence) loading.value = false;
  }
}
function item(row) {
  return {
    id: row.item,
    issue_id: row.issue_id,
    reading: row.reading,
    snapshot: row.snapshot,
    topic_name: row.topic_name,
    favorite_count: row.favorite_count,
    view_count: row.view_count,
    labels: catalog.value.filter((x) => row.reading?.labels?.includes(x.id)),
  };
}
function changed(value) {
  if (!value.favoriteId) load();
}
onMounted(async () => {
  try {
    catalog.value = (await api("/content-labels/")).labels;
  } catch {}
});
watch(
  () => route.fullPath,
  () => {
    search.value = String(route.query.q || "");
    load();
  },
  { immediate: true },
);
</script>
<template>
  <div class="favorites-shell">
    <section class="page-head">
      <p class="eyebrow">把值得读的，留给自己</p>
      <h1>我的收藏</h1>

    </section>
    <form
      class="collection-search"
      @submit.prevent="change({ q: search.trim() || undefined })"
    >
      <label class="search-field"
        ><span class="sr-only">搜索收藏</span
        ><input
          v-model="search"
          maxlength="100"
          type="search"
          placeholder="搜索标题、速览或解读…"
          @input="find"
      /></label>
      <button class="button" type="submit">查找</button>
    </form>
    <div class="collection-filters">
      <div class="filter-chips" aria-label="领域筛选">
        <button
          :class="{ selected: !route.query.field }"
          :aria-pressed="!route.query.field"
          @click="change({ field: undefined })"
        >
          全部
        </button>
        <button
          v-for="label in fieldLabels"
          :key="label.id"
          :class="{ selected: route.query.field === label.id }"
          :aria-pressed="route.query.field === label.id"
          @click="change({ field: label.id })"
        >
          <TopicMascot :topic="label.id" :size="30" />{{ label.label }}
          <small>{{ facets[label.id] || 0 }}</small>
        </button>
        <button
          :class="{ selected: route.query.field === 'unclassified' }"
          :aria-pressed="route.query.field === 'unclassified'"
          @click="change({ field: 'unclassified' })"
        >
          <TopicMascot topic="general" :size="30" />未分类
        </button>
      </div>
      <div class="collection-selects">
        <label
          >内容重点<select
            :value="route.query.focus || ''"
            @change="change({ focus: $event.target.value || undefined })"
          >
            <option value="">全部重点</option>
            <option v-for="l in focusLabels" :key="l.id" :value="l.id">
              {{ l.label }}
            </option>
          </select></label
        >
        <label
          >排列顺序<select
            :value="route.query.ordering || '-created_at'"
            @change="change({ ordering: $event.target.value })"
          >
            <option value="-created_at">最近收藏</option>
            <option value="created_at">最早收藏</option>
          </select></label
        >
      </div>
    </div>
    <section
      class="collection-results"
      aria-label="收藏结果"
      :aria-busy="loading"
    >
      <p v-if="error" class="alert" role="alert">
        {{ error }} <button class="link-button" @click="load">重试</button>
      </p>
      <p v-else-if="loading" class="empty" role="status">正在查找收藏…</p>
      <template v-else>
        <p class="result-count">找到 {{ count }} 条收藏</p>
        <div v-if="!rows.length" class="empty bordered">
          <h2>
            {{
              Object.keys(route.query).length
                ? "暂时没有匹配的收藏"
                : "把想再读的，留在这里"
            }}
          </h2>
          <p>阅读周刊时点击“收藏”，也可以换个关键词再找找。</p>
          <RouterLink class="text-link" to="/read">去读周刊</RouterLink>
        </div>
        <div class="news-card-list">
          <NewsCard
            v-for="row in rows"
            :key="row.id"
            :item="item(row)"
            :favorite-id="row.id"
            @changed="changed"
          />
        </div>
        <nav v-if="count > 20" class="pagination" aria-label="收藏分页">
          <button
            class="button secondary"
            :disabled="page <= 1"
            @click="change({ page: page - 1 })"
          >
            上一页</button
          ><span>{{ page }} / {{ Math.ceil(count / 20) }}</span
          ><button
            class="button secondary"
            :disabled="page * 20 >= count"
            @click="change({ page: page + 1 })"
          >
            下一页
          </button>
        </nav>
      </template>
    </section>
  </div>
</template>
