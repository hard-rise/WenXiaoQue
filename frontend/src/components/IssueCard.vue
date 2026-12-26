<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { computed } from "vue";
import { date } from "../api";
import { periodKey, periodLabel } from "../edition-navigation";
const props = defineProps({ issue: { type: Object, required: true } });
const heading = computed(() => {
  const period = periodLabel(props.issue);
  if (period) return period.slice(5);
  const prefix = props.issue.topic.name + "｜";
  return props.issue.title.startsWith(prefix)
    ? props.issue.title.slice(prefix.length).trim()
    : props.issue.title;
});
</script>
<template>
  <RouterLink
    :to="{ path: '/read', query: { issue: issue.id } }"
    class="issue-card"
    :aria-label="'阅读' + issue.title"
  >
    <div class="issue-cover-line">
      <span>闻小鹊 · 主题周刊</span
      ><span>{{ periodKey(issue.period_start).slice(0, 4) }}</span>
    </div>
    <p class="issue-topic topic-with-mascot">
      <TopicMascot :topic="issue.topic.slug" :size="42" />{{ issue.topic.name }}
    </p>
    <h3>{{ heading }}</h3>
    <p class="issue-excerpt">
      {{
        issue.items[0]?.reading?.brief ||
        issue.items[0]?.snapshot?.summary ||
        "打开周刊"
      }}
    </p>
    <div class="issue-card-meta">
      <span>{{ issue.items.length }} 条精选</span
      ><time :datetime="issue.published_at"
        >{{ date(issue.published_at) }} 发布</time
      >
    </div>
    <span class="read-link">翻开本期 <span aria-hidden="true">→</span></span>
  </RouterLink>
</template>
