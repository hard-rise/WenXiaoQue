<script setup>
import { ref, onMounted } from "vue";
import { api, date, session } from "../api";
import "./membership.css";
const weeks = ref([]),
  week = ref(null),
  rows = ref([]),
  busy = ref(true),
  error = ref("");
async function fetchNews() {
  busy.value = true;
  error.value = "";
  rows.value = [];
  try {
    if (!weeks.value.length) {
      const all = await api("/issues/editions/");
      const seen = new Set();
      weeks.value = all
        .filter(
          (x) =>
            session.user?.member_plan === "all" ||
            x.topic.id === session.user?.member_topic_id,
        )
        .filter((x) => {
          if (seen.has(x.period_start)) return false;
          seen.add(x.period_start);
          return true;
        });
      week.value = weeks.value[0]?.id;
    }
    if (week.value) rows.value = await api("/ranking/?issue=" + week.value);
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(fetchNews);
</script>
<template>
  <section class="member-page">
    <small>闻小鹊　 /　 会员阅读</small>
    <h1>每周新闻榜</h1>
    <p>
      {{
        session.user?.member_plan === "single"
          ? "仅看所选栏目。"
          : "五栏合并，同一事件只上榜一次。"
      }}沿用首页精选评分，按重要程度从高到低排列。
    </p>
    <label v-if="weeks.length"
      >选择刊期　<select v-model="week" @change="fetchNews" :disabled="busy">
        <option v-for="w in weeks" :key="w.id" :value="w.id">
          {{ date(w.period_start) }} 起
        </option>
      </select></label
    >
    <details>
      <summary>怎么算分？</summary>
      影响范围 30 分、实质进展 25 分、证据 25 分、读者相关性 15 分、时效性 5
      分。总分至少 60 分、证据至少 15 分，且正文信息完整才上榜。
    </details>
    <p v-if="busy">正在整理本周新闻…</p>
    <p v-else-if="error">
      {{ error }} <button @click="fetchNews">重试</button>
    </p>
    <p v-else-if="!rows.length">本周暂无达到精选标准的新闻。</p>
    <article v-for="(r, i) in rows" :key="r.id">
      <small
        >第 {{ i + 1 }} 名　 /　 {{ r.topic_name }}　 /　
        {{ r.score }} 分</small
      >
      <h2>
        <RouterLink :to="'/issues/' + r.issue_id + '#item-' + r.id">{{
          r.reading.title || r.snapshot.title
        }}</RouterLink>
      </h2>
      <p>{{ r.reading.brief }}</p>
    </article>
  </section>
</template>
