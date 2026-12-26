<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { computed, onMounted, ref } from "vue";
import { api, session, date, labels, safeUrl } from "../api";
import { issueCards } from "../issue-cards";
import LinkedText from "./LinkedText.vue";
import EngagementStats from "./EngagementStats.vue";
import { vReadView } from "../view-tracking";
const viewCounts = ref({});
const outsidePlan = computed(()=>session.user?.is_member && session.user.member_plan==="single" && session.user.member_topic_id!==props.issue.topic.id);
const props = defineProps({
  issue: { type: Object, required: true },
  preview: Boolean,
  newspaper: Boolean,
  catalog: { type: Array, default: null },
  readOnly: Boolean,
  favorites: { type: Array, default: () => [] },
  busy: { type: Number, default: null },
});
const labelCatalog = ref([]);
onMounted(async () => {
  if (props.catalog !== null) return;
  try {
    labelCatalog.value = (await api("/content-labels/")).labels;
  } catch {
    labelCatalog.value = [];
  }
});
const reading = computed(() =>
  issueCards(props.issue, props.catalog ?? labelCatalog.value),
);
defineEmits(["favorite"]);
</script>
<template>
  <article
    class="reading card-reading"
    :class="{ 'draft-preview': preview, 'newspaper-body': newspaper }"
  >
    <header v-if="!newspaper" class="page-head">
      <p class="eyebrow topic-with-mascot">
        <TopicMascot :topic="issue.topic.slug" :size="36" />{{
          issue.topic.name
        }}
        · 主题周刊
      </p>
      <h1>{{ issue.title || "未填写标题" }}</h1>
      <p>
        {{
          preview ? "草稿预览 · 尚未发布" : date(issue.published_at) + " 发布"
        }}
        · {{ issue.items.length }} 条精选动态
      </p>
    </header>
    <details v-if="reading.intro.length" class="editor-note">
      <summary>本期编者说明</summary>
      <p v-for="(line, i) in reading.intro" :key="i">
        <LinkedText :text="line" />
      </p>
    </details>
    <slot name="notice" />
    <div class="news-card-list">
      <section
        v-for="card in reading.cards"
        :key="issue.id + '-' + card.item.id"
        class="news-card"
        :id="'item-' + card.item.id"
        v-read-view="{
          id: card.item.id,
          enabled: !preview && !readOnly,
          onCount: (count) => (viewCounts[card.item.id] = count),
        }"
      >
        <div class="news-card-meta">
          <span
            >{{ String(card.number).padStart(2, "0") }} ·
            {{ issue.topic.name }}</span
          >
          <span
            v-if="card.item.snapshot.publication_status === 'preprint'"
            class="pill"
            :title="card.notes.join(' ')"
            >预印本</span
          >
          <span
            v-else-if="
              card.item.snapshot.publication_status === 'company_statement'
            "
            class="pill"
            :title="card.notes.join(' ')"
            >公司披露</span
          >
        </div>
        <h2>{{ card.title }}</h2>
        <div class="news-brief">

          <p>{{ card.brief }}</p>
        </div>
        <ul
          v-if="card.contentLabels.length"
          class="content-labels"
          aria-label="内容分类"
        >
          <li
            v-for="label in card.contentLabels"
            :key="label.id"
            class="pill"
            :title="label.group === 'field' ? '涉及领域' : '内容重点'"
          >
            <TopicMascot
              v-if="label.group === 'field'"
              :topic="label.id"
              :size="24"
            />{{ label.label }}
          </li>
        </ul>
        <div class="news-card-actions">
          <EngagementStats
            v-if="!preview"
            class="card-count"
            :views="viewCounts[card.item.id] ?? card.item.view_count ?? 0"
            :favorites="card.item.favorite_count || 0"
          />
          <div class="news-original-actions">
            <a
              v-if="safeUrl(card.item.snapshot.url) !== '#'"
              class="source-button"
              :href="safeUrl(card.item.snapshot.url)"
              target="_blank"
              rel="noopener noreferrer"
              :aria-label="'阅读原文：' + card.title + '（新标签页）'"
              >阅读原文</a
            >
            <a
              v-for="(source, i) in (card.item.snapshot.sources || []).filter(
                (source) =>
                  source.url !== card.item.snapshot.url &&
                  safeUrl(source.url) !== '#',
              )"
              :key="source.url"
              class="source-button source-secondary"
              :href="safeUrl(source.url)"
              :title="source.title"
              :aria-label="'补充来源：' + source.title + '（新标签页）'"
              target="_blank"
              rel="noopener noreferrer"
              >补充来源 {{ i + 1 }}</a
            >
          </div>
          <button
            class="link-button favorite-button"
            :disabled="outsidePlan || preview || readOnly || busy === card.item.id"
            :aria-pressed="favorites.some((f) => f.item === card.item.id)"
            @click="$emit('favorite', card.item)"
          >
            {{
              preview
                ? "发布后可收藏"
                : readOnly
                  ? "请在公开页面收藏"
                  : favorites.some((f) => f.item === card.item.id)
                    ? "已收藏 · 取消"
                    : outsidePlan ? "未开通此栏" : session.user?.is_member ? "收藏" : "会员收藏"
            }}
          </button>
        </div>
        <details
          v-if="card.detail.length || card.shortened || card.notes.length"
          class="report-disclosure"
        >
          <summary>
            <span class="report-closed">展开 AI 解读</span
            ><span class="report-open">收起 AI 解读</span
            ><span class="report-indicator" aria-hidden="true"></span>
          </summary>
          <div class="report-content">
            <div class="report-meta" aria-label="内容说明">
              <span v-if="preview || !newspaper" class="pill">{{
                preview ? "草稿 · 待审核" : "AI 整理 · 人工审核"
              }}</span>
              <span class="pill">{{
                labels[card.item.snapshot.content_state] || "材料完整性未知"
              }}</span>

              <template
                v-if="
                  !['preprint', 'company_statement'].includes(
                    card.item.snapshot.publication_status,
                  )
                "
              >
                <span v-for="(note, i) in card.notes" :key="i" class="pill">{{
                  note
                }}</span>
              </template>
            </div>
            <p v-for="(line, i) in card.detail" :key="i">
              <LinkedText :text="line" />
            </p>
            <p v-if="card.shortened" class="report-caption">
              <span class="pill">更多细节请阅读原文</span>
            </p>
          </div>
        </details>
      </section>
    </div>
    <p v-if="issue.coverage?.note" class="coverage-caption">
      {{ issue.coverage.note }}
    </p>
    <details
      v-if="reading.unstructuredBody"
      class="report-disclosure full-editor-report"
    >
      <summary>
        本期完整编辑稿<span class="report-indicator" aria-hidden="true"></span>
      </summary>
      <div class="report-content">
        <p v-for="(line, i) in reading.unstructuredBody.split('\n')" :key="i">
          <LinkedText :text="line" />
        </p>
      </div>
    </details>
  </article>
</template>
