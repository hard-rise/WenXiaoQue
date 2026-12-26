<script setup>
import { computed, ref, watch } from "vue";
import { previewPublication, describeDelivery } from "../publication.js";
import { api } from "../api";
const props = defineProps({ issues: Array, busy: Boolean, dirty: Boolean });
const emit = defineEmits(["publish", "records", "reload"]);
const weeks = computed(() =>
  [...new Set(props.issues.map((i) => i.period_start))].sort().reverse(),
);
const week = ref(weeks.value[0]);
const day = (ms) => new Date(ms + 28800000).toISOString().slice(0, 10);
const range = (w) =>
  day(Date.parse(w)) + " 至 " + day(Date.parse(w) + 6 * 86400000);
const list = computed(() =>
  props.issues
    .filter((i) => i.period_start === week.value)
    .sort((a, b) => a.id - b.id),
);
const available = (i) =>
  i.status === "draft" && i.body.trim() && i.items.length;
const ids = ref([]),
  preview = ref(null),
  failure = ref("");
watch(
  list,
  (rows) => {
    ids.value = rows.filter(available).map((i) => i.id);
  },
  { immediate: true },
);
watch(
  ids,
  async (value, _, cleanup) => {
    let active = true;
    cleanup(() => {
      active = false;
    });
    preview.value = null;
    failure.value = "";
    if (!value.length) return;
    try {
      const result = await previewPublication(api, value);
      if (active) preview.value = result;
    } catch (e) {
      if (active) failure.value = e.message;
    }
  },
  { immediate: true },
);
const row = (id) => preview.value?.rows.find((r) => r.id === id);
function confirmPublish() {
  const p = preview.value;
  if (!p || props.dirty || props.busy) return;
  const action = describeDelivery(p);
  if (
    window.confirm(
      range(week.value) +
        "\n" +
        p.rows.map((r) => r.title + " · " + r.count + " 封").join("\n") +
        "\n\n" +
        action +
        "。发布后正文锁定，确认已审核并发布？",
    )
  ) {
    emit("publish", { ids: [...ids.value], revision: p.revision });
  }
}
</script>
<template>
  <section v-if="week" class="weekly-send" aria-label="周刊发布">
    <header>
      <h2>周刊发布</h2>
      <select v-model="week" aria-label="选择周刊日期" :disabled="busy">
        <option v-for="w in weeks" :key="w" :value="w">{{ range(w) }}</option>
      </select>
    </header>
    <div v-for="i in list" :key="i.id" class="issue-line">
      <label
        ><input
          v-model="ids"
          type="checkbox"
          :value="i.id"
          :disabled="busy || !available(i)"
        />{{ i.topic.name }}</label
      >
      <small>{{
        i.status === "published"
          ? "已发布"
          : !available(i)
            ? "暂无内容"
            : row(i.id)
              ? row(i.id).count + " 封"
              : "未选或待核对"
      }}</small>
      <details v-if="row(i.id)" :key="preview.revision">
        <summary>看稿</summary>
        <div>{{ row(i.id).body }}</div>
      </details>
    </div>
    <p v-if="dirty" class="alert">请先保存正在编辑的草稿。</p>
    <p v-if="failure" role="alert">
      {{ failure }}
      <button class="text-link" @click="emit('reload')">刷新</button>
    </p>
    <footer>
      <div aria-live="polite">
        <strong v-if="preview"
          >{{ ids.length }} 个栏目 · {{ preview.readers }} 位读者 ·
          {{ preview.emails }} 封邮件</strong
        >
        <span v-else>{{
          ids.length
            ? failure
              ? "请重新核对"
              : "正在核对收件名单…"
            : list.some(available)
              ? "请选择要发布的栏目"
              : "本期没有待发布的草稿"
        }}</span>
        <small v-if="preview && !preview.smtp">本地模拟投递</small>
        <small v-else-if="preview?.rows.some((r) => !r.count)"
          >0 封的栏目只在网站发布</small
        >
      </div>
      <button
        v-if="list.some(available)"
        class="button"
        :disabled="!preview || busy || dirty"
        @click="confirmPublish"
      >
        {{
          busy
            ? "处理中…"
            : preview && !preview.smtp
              ? "发布并模拟投递"
              : preview && !preview.emails
                ? "仅发布到网站"
                : "一键发布并发送"
        }}
      </button>
      <button v-else class="small-button" @click="emit('records')">
        查看投递记录
      </button>
    </footer>
  </section>
</template>
<style scoped>
.weekly-send {
  border: 1px solid #dcd8d0;
  padding: clamp(14px, 3vw, 28px);
  border-top: 3px solid #ad412e;
  margin: 0 0 24px;
  background: #fffefa;
  border-radius: 8px;
}
header,
footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
header {
  padding-bottom: 12px;
}
h2 {
  margin: 0;
  font-size: 1.4rem;
}
select {
  width: auto;
  max-width: 100%;
  font-size: 0.92rem;
}
.issue-line {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: center;
  gap: 0 12px;
  border-top: 1px solid #e7e3dc;
  padding: 10px 0;
  position: relative;
}
label {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 1rem;
  cursor: pointer;
}
input[type="checkbox"] {
  width: 17px;
  height: 17px;
  margin: 0;
  accent-color: #ad412e;
}
.issue-line small {
  margin-right: 54px;
  color: #625e57;
}
details {
  grid-column: 1/-1;
}
summary {
  cursor: pointer;
  position: absolute;
  right: 0;
  top: 10px;
  font-size: 0.9rem;
  color: #a13825;
  list-style: none;
  padding: 0;
}
details div {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.85;
  background: #f6f4ef;
  padding: 16px;
  margin-top: 10px;
  font-size: 0.95rem;
}
footer {
  border-top: 1px solid #dcd8d0;
  padding-top: 16px;
}
footer small {
  display: block;
}
@media (max-width: 520px) {
  footer .button,
  select {
    width: 100%;
  }
  .issue-line {
    grid-template-columns: 1fr;
  }
  .issue-line small {
    margin-left: 27px;
  }
}
</style>
