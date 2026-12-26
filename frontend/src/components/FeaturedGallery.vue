<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { computed, ref, watch } from "vue";

const props = defineProps({ edition: Object });
const current = ref(0);
const entries = computed(() => props.edition?.entries || []);
const active = computed(() => entries.value[current.value] || entries.value[0]);
watch(
  () => props.edition?.id,
  () => (current.value = 0),
);
function move(step) {
  current.value =
    (current.value + step + entries.value.length) % entries.value.length;
}
let origin;
function startSwipe(event) {
  const point = event.touches[0];
  origin = event.touches.length === 1 && !event.target.closest("button")
    ? { x: point.clientX, y: point.clientY }
    : null;
}
function endSwipe(event) {
  const start = origin;
  origin = null;
  if (!start || event.touches.length || entries.value.length < 2) return;
  const point = event.changedTouches[0];
  const dx = point.clientX - start.x;
  if (Math.abs(dx) >= 50 && Math.abs(dx) > 2 * Math.abs(point.clientY - start.y))
    move(dx < 0 ? 1 : -1);
}
function period(value) {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "long",
    day: "numeric",
  }).format(new Date(value));
}
const range = computed(() =>
  props.edition
    ? period(props.edition.period_start) +
      "—" +
      period(new Date(new Date(props.edition.period_end).getTime() - 86400000))
    : "",
);
const link = (item) => "/read?issue=" + item.issue_id + "#item-" + item.id;
</script>
<template>
  <section class="front-edit" aria-label="本期精选" aria-roledescription="轮播">
    <div class="press-story" @touchstart.passive="startSwipe" @touchend.passive="endSwipe" @touchcancel="origin = null">
      <div class="press-copy" aria-live="polite">
        <div class="press-date"><b>本期精选</b><span>{{range}}</span></div>
        <h1><RouterLink :to="link(active)">{{ active.reading.title }}</RouterLink></h1>
        <p>{{active.reason || active.reading.brief}}</p>
        <div class="press-links">
          <RouterLink class="press-read" :to="link(active)">查看解读 <span aria-hidden="true">→</span></RouterLink>
          <RouterLink class="press-topic" :to="'/read?issue='+active.issue_id">
            <TopicMascot :topic="active.topic" :size="40" />{{active.topic_name}}
          </RouterLink>
        </div>
      </div>
      <div class="press-art" :data-cover="active.cover">
        <RouterLink :to="link(active)" tabindex="-1" aria-hidden="true">
          <i class="press-sun"></i>
          <i class="press-dots"></i>
          <TopicMascot :key="active.id" :topic="active.topic_name" :size="400"/>
        </RouterLink>
        <div v-if="entries.length>1" class="press-controls">
          <button aria-label="上一条精选" @click="move(-1)">←</button>
          <span>{{current+1}} / {{entries.length}}</span>
          <button aria-label="下一条精选" @click="move(1)">→</button>
        </div>
      </div>
    </div>
    <div v-if="entries.length>1" class="press-rail">
      <button v-for="(e,i) in entries" :key="e.id" :aria-pressed="current===i" @click="current=i">
        <span>{{ String(i+1).padStart(2,'0') }}</span>{{e.reading.title}}
      </button>
    </div>
  </section>
</template>
