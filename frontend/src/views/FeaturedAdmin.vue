<script setup>
import { ref, onMounted } from "vue";
import { api } from "../api";
import FeaturedGallery from "../components/FeaturedGallery.vue";
const week = ref(""),
  allowCurrentWeek = ref(false),
  data = ref(null),
  error = ref(""),
  notice = ref(""),
  busy = ref(false);
const names = {
  impact: "影响范围",
  progress: "实质进展",
  evidence: "证据充分性",
  relevance: "读者相关性",
  timeliness: "时效性",
};
async function load() {
  error.value = "";
  busy.value = true;
  try {
    data.value = await api(
      "/admin/featured/?allow_current_week=" +
        allowCurrentWeek.value +
        (week.value ? "&week_start=" + week.value : ""),
    );
    week.value = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date(data.value.period_start));
    for (const row of data.value.candidates) {
      const a = row.assessment || row.suggestion || {};
      row.form = {
        scores: Object.fromEntries(
          Object.keys(names).map((k) => [k, a.scores?.[k] ?? 0]),
        ),
        reasons: Object.fromEntries(
          Object.keys(names).map((k) => [k, a.reasons?.[k] || ""]),
        ),
        event_key: a.event_key || "article-" + row.id,
        reason: a.reason || "",
        excluded: a.excluded || false,
        exclusion_reason: a.exclusion_reason || "",
      };
    }
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
async function save(row) {
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await api("/admin/featured/" + row.id + "/assess/", {
      method: "POST",
      body: row.form,
    });
    notice.value = "已保存评分：" + row.reading.title;
    row.assessment = { ...row.form };
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
async function prepare() {
  busy.value = true;
  error.value = "";
  try {
    data.value.edition = await api("/admin/featured/prepare/", {
      method: "POST",
      body: {
        week_start: week.value,
        allow_current_week: allowCurrentWeek.value,
      },
    });
    notice.value = "已生成精选草稿，请核对下方入选清单。";
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
async function publish() {
  if (!confirm("确认发布这份首页精选？它不会再次发送周刊邮件。")) return;
  busy.value = true;
  error.value = "";
  try {
    data.value.edition = await api(
      "/admin/featured/" + data.value.edition.id + "/publish/",
      { method: "POST" },
    );
    notice.value = "首页精选已发布。";
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(load);
</script>
<template>
  <section class="page-head">
    <p class="eyebrow">内容管理端</p>
    <h1>每周精选审核</h1>
    <p>评分提供理由，原文提供证据。收藏数不参与重要性排序。</p>
    <RouterLink class="text-link" to="/manage">返回编辑台</RouterLink>
  </section>
  <form class="actions" @submit.prevent="load">
    <label class="check-row"
      ><input
        type="checkbox"
        v-model="allowCurrentWeek"
      />包含本周已截稿周刊</label
    >
    <label>周一日期<input type="date" v-model="week" /></label
    ><button class="button secondary" :disabled="busy">查看该周</button>
  </form>
  <p v-if="error" class="alert" role="alert">{{ error }}</p>
  <p v-if="notice" class="notice" role="status">{{ notice }}</p>
  <template v-if="data">
    <p class="muted">
      总分至少60，证据至少3分；相同事件请填写相同事件编号。仅审核已发布条目。
    </p>
    <p v-if="!data.candidates.length" class="empty">
      该周暂无已发布的候选新闻。请先完成周刊审核与发布。
    </p>
    <details
      class="assessment-card"
      v-for="row in data.candidates"
      :key="row.id"
    >
      <summary>
        {{ row.assessment ? "已评分 · " : "待评分 · " }}{{ row.reading.title }}
      </summary>
      <p>{{ row.reading.brief }}</p>
      <RouterLink
        class="text-link"
        :to="'/issues/' + row.issue_id + '#item-' + row.id"
        >核对审核稿和原文</RouterLink
      >
      <form @submit.prevent="save(row)">
        <div class="score-row" v-for="(name, key) in names" :key="key">
          <label
            >{{ name }}（{{ data.weights[key] }}%）<input
              type="number"
              min="0"
              max="5"
              step="1"
              v-model.number="row.form.scores[key]"
              required /></label
          ><label
            >具体依据<textarea
              v-model="row.form.reasons[key]"
              maxlength="300"
              required
              :placeholder="data.rubric[key]"
            ></textarea>
          </label>
        </div>
        <label
          >同一事件编号<input
            v-model.trim="row.form.event_key"
            maxlength="120"
            required
        /></label>
        <label
          >给读者的入选理由（50字以内）<input
            v-model.trim="row.form.reason"
            maxlength="50"
            required
        /></label>
        <label class="checkbox-label"
          ><input type="checkbox" v-model="row.form.excluded" />排除本条</label
        >
        <label v-if="row.form.excluded"
          >排除原因<input
            v-model.trim="row.form.exclusion_reason"
            maxlength="200"
            required
        /></label>
        <button class="button" :disabled="busy">保存审核评分</button>
      </form>
    </details>
    <div class="section">
      <button
        class="button secondary"
        :disabled="busy || data.edition?.status === 'published'"
        @click="prepare"
      >
        按规则生成精选草稿
      </button>
    </div>
    <section v-if="data.edition" class="panel">
      <h2>
        {{ data.edition.status === "published" ? "已发布精选" : "精选草稿" }}
      </h2>
      <p v-if="!data.edition.entries.length">
        没有通过门槛的条目，请完善评分与证据。
      </p>
      <ol class="featured-review">
        <li v-for="entry in data.edition.entries" :key="entry.id">
          <strong>{{ entry.reading.title }}</strong>
          <p>{{ entry.assessment.total }}分 · {{ entry.reason }}</p>
        </li>
      </ol>
      <button
        v-if="data.edition.status !== 'published'"
        class="button"
        :disabled="busy || !data.edition.entries.length"
        @click="publish"
      >
        审核并更新首页
      </button>
    </section>
    <FeaturedGallery
      v-if="data.edition?.entries.length"
      :edition="data.edition"
    />
  </template>
</template>
