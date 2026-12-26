<script setup>
import {
  computed,
  ref,
  watch,
  onMounted,
  onBeforeUnmount,
  nextTick,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, allPages, session } from "../api";
import {
  periodKey,
  periodLabel,
  editionPeriods,
  resolveEdition,
  adjacentEditions,
  readerLink,
} from "../edition-navigation";
import { createEditionReader } from "../edition-reader";
import TopicMascot from "../components/TopicMascot.vue";
import IssueContent from "../components/IssueContent.vue";
import { useIssueFavorites } from "../composables/useIssueFavorites";
const shortTopics = {
  "ai-industry": "产品",
  "ai-math": "数学",
  "ai-medicine": "医疗",
  "ai-computing": "计算机",
  "ai-education": "教育",
};

const route = useRoute(),
  router = useRouter();
const editions = ref([]),
  topics = ref([]),
  contentLabels = ref([]);
const initialized = ref(false),
  loadingIndex = ref(true),
  loading = ref(false);
const issue = ref(null),
  error = ref(""),
  indexError = ref("");
const draftYear = ref(""),
  draftMonth = ref(""),
  draftWeek = ref("");
const { favorites, busy, notice, loadFavorites, toggle } = useIssueFavorites();
const reader = createEditionReader((id, options) =>
  api("/issues/" + id + "/", options),
);
let request = 0,
  touch = null,
  scrollAfterTurn = false;
const selection = computed(() =>
  resolveEdition(editions.value, route.query, topics.value),
);
const activeTopic = computed(() =>
  topics.value.find((t) => t.slug === selection.value.topic),
);
const topicEditions = computed(() =>
  editions.value.filter((e) => e.topic.slug === selection.value.topic),
);
const periods = computed(() => editionPeriods(topicEditions.value));
const years = computed(() => [
  ...new Set(periods.value.map((p) => p.key.slice(0, 4))),
]);
const months = computed(() => [
  ...new Set(
    periods.value
      .filter((p) => p.key.startsWith(draftYear.value + "-"))
      .map((p) => p.key.slice(5, 7)),
  ),
]);
const weeks = computed(() =>
  periods.value.filter((p) =>
    p.key.startsWith(draftYear.value + "-" + draftMonth.value),
  ),
);
const adjacent = computed(() =>
  adjacentEditions(editions.value, selection.value.topic, selection.value.week),
);
const selectedLabel = computed(() =>
  selection.value.issue ? periodLabel(selection.value.issue) : "",
);
const locateChanged = computed(
  () => draftWeek.value && draftWeek.value !== selection.value.week,
);
const latestWeek = computed(() => periods.value[0]?.key || "");

async function loadIndex() {
  loadingIndex.value = true;
  indexError.value = "";
  try {
    [topics.value, editions.value] = await Promise.all([
      allPages("/topics/"),
      api("/issues/editions/"),
    ]);
    initialized.value = true;
  } catch (e) {
    indexError.value = e.message;
  } finally {
    loadingIndex.value = false;
  }
}
function setDraft(week) {
  draftYear.value = week.slice(0, 4);
  draftMonth.value = week.slice(5, 7);
  draftWeek.value = week;
}
watch(
  () => [selection.value.topic, selection.value.week, periods.value],
  () => {
    setDraft(
      periods.value.some((p) => p.key === selection.value.week)
        ? selection.value.week
        : latestWeek.value,
    );
  },
);
function choose(topic, week) {
  if (
    topic === selection.value.topic &&
    week === selection.value.week &&
    !selection.value.invalid
  )
    return;
  router.push({ path: "/read", query: { topic, ...(week ? { week } : {}) } });
}
function chooseTopic(topic) {
  if (topic === selection.value.topic) return;
  const available = editionPeriods(
    editions.value.filter((e) => e.topic.slug === topic),
  );
  const target =
    available.find((p) => p.key === selection.value.week) || available[0];
  choose(topic, target?.key || "");
}
function chooseYear(value) {
  const available = periods.value.filter((p) => p.key.startsWith(value + "-"));
  setDraft(
    (
      available.find((p) => p.key.slice(5, 7) === draftMonth.value) ||
      available[0]
    )?.key || "",
  );
}
function chooseMonth(value) {
  setDraft(
    periods.value.find((p) => p.key.startsWith(draftYear.value + "-" + value))
      ?.key || "",
  );
}
function locate() {
  if (periods.value.some((p) => p.key === draftWeek.value))
    choose(selection.value.topic, draftWeek.value);
}
function turn(way) {
  const target = adjacent.value[way];
  if (!target) return;
  scrollAfterTurn =
    (document.querySelector(".paper-desk")?.getBoundingClientRect().top ?? 0) <
    -120;
  router.push(readerLink(target.id));
}
function keyTurn(event) {
  if (
    event.target.closest(
      "input,select,textarea,button,a,summary,[contenteditable]",
    ) ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey ||
    event.repeat
  )
    return;
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    turn(event.key === "ArrowLeft" ? "newer" : "older");
  }
}
function startTouch(event) {
  if (
    event.pointerType === "touch" &&
    !event.target.closest("input,select,textarea,button,a,summary")
  )
    touch = { x: event.clientX, y: event.clientY };
}
function endTouch(event) {
  if (!touch) return;
  const x = event.clientX - touch.x,
    y = event.clientY - touch.y;
  touch = null;
  if (Math.abs(x) > 70 && Math.abs(x) > Math.abs(y) * 1.8)
    turn(x < 0 ? "older" : "newer");
}
async function openIssue(force = false) {
  const seq = ++request;
  reader.cancel();
  error.value = "";
  if (!initialized.value || !selection.value.issue) {
    issue.value = null;
    loading.value = false;
    return;
  }
  const id = selection.value.issue.id;
  const cached = !force && reader.peek(id);
  if (cached) {
    issue.value = cached;
    loading.value = false;
    await nextTick();
    afterPageEnter();
    return;
  }
  loading.value = true;
  try {
    const data = await reader.open(id, { force });
    if (seq === request) issue.value = data;
  } catch (e) {
    if (seq === request && e.name !== "AbortError")
      error.value =
        e.status === 404 ? "这期周刊暂不可阅读，请刷新期次目录。" : e.message;
  } finally {
    if (seq === request) {
      loading.value = false;
      await nextTick();
      afterPageEnter();
    }
  }
}
async function scrollToItem() {
  if (!/^#item-\d+$/.test(route.hash) || !issue.value || loading.value) return;
  await nextTick();
  document
    .getElementById(route.hash.slice(1))
    ?.scrollIntoView({ block: "start" });
}
function repeatItemJump(event, id) {
  if (
    event.button !== 0 ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    event.altKey
  )
    return;
  // The hash watcher does not run when the same directory link is chosen again.
  if (route.hash === "#item-" + id) scrollToItem();
}
function afterPageEnter() {
  if (loading.value || error.value) return;
  if (route.hash) scrollToItem();
  else if (scrollAfterTurn)
    document.querySelector(".paper-desk")?.scrollIntoView({ block: "start" });
  scrollAfterTurn = false;
}
watch(
  () => [
    initialized.value,
    selection.value.issue?.id,
    selection.value.topic,
    selection.value.week,
  ],
  () => openIssue(),
);
watch(() => route.hash, scrollToItem);
onMounted(() => {
  loadIndex();
  loadFavorites();
  api("/content-labels/")
    .then((data) => (contentLabels.value = data.labels || []))
    .catch(() => {});
});
onBeforeUnmount(() => {
  request++;
  reader.clear();
});
</script>

<template>
  <div class="reader-shell">
    <section class="reader-intro">
      <div>
        <h1>读周刊</h1>
      </div>
      <RouterLink
        class="text-link"
        :to="{
          path: '/archive',
          query: activeTopic ? { topic: activeTopic.slug } : {},
        }"
        >周刊归档 <span aria-hidden="true">↗</span></RouterLink
      >
    </section>
    <div class="reader-shelf">
      <nav class="reader-topics" aria-label="选择周刊方向">
        <button
          v-for="t in topics"
          :key="t.id"
          :aria-pressed="selection.topic === t.slug"
          :aria-label="t.name"
          @click="chooseTopic(t.slug)"
        >
          <TopicMascot :topic="t.slug" :size="48" />
          <span class="long-topic">{{ t.name }}</span>
          <span class="short-topic">{{ shortTopics[t.slug] || t.name }}</span>
        </button>
      </nav>
      <p v-if="indexError" class="alert" role="alert">
        {{ indexError }}
        <button class="link-button" @click="loadIndex">重新加载目录</button>
      </p>
      <p v-else-if="loadingIndex" class="empty" role="status">
        正在整理报刊架…
      </p>
      <form
        v-else-if="periods.length"
        class="edition-locator"
        @submit.prevent="locate"
        aria-label="按日期定位周刊"
      >
        <div class="locator-heading">
          <strong>选择刊期</strong>
        </div>
        <div class="locator-fields">
          <label
            ><span>年份</span
            ><select
              :value="draftYear"
              @change="chooseYear($event.target.value)"
            >
              <option v-for="y in years" :key="y" :value="y">{{ y }} 年</option>
            </select></label
          >
          <label
            ><span>月份</span
            ><select
              :value="draftMonth"
              @change="chooseMonth($event.target.value)"
            >
              <option v-for="m in months" :key="m" :value="m">
                {{ Number(m) }} 月
              </option>
            </select></label
          >
          <label class="week-picker"
            ><span>周刊日期</span
            ><select v-model="draftWeek">
              <option v-for="p in weeks" :key="p.key" :value="p.key">
                {{ p.label.slice(5) }}
              </option>
            </select></label
          >
          <button
            type="submit"
            class="button locator-submit"
            :disabled="!locateChanged"
          >
            打开周刊
          </button>
          <button
            type="button"
            class="locator-latest"
            :disabled="selection.week === latestWeek"
            @click="choose(selection.topic, latestWeek)"
          >
            最新一期
          </button>
        </div>
        <small>跨月周刊按周一所在月份归档</small>
      </form>
      <p v-else class="reader-shelf-note">
        {{
          activeTopic?.name || "本栏目"
        }}的首期周刊正在准备，发布后即可按日期查找。
      </p>
    </div>
    <template v-if="!loadingIndex && !indexError">
      <div v-if="periods.length" class="paper-controls" aria-label="翻阅期次">
        <button
          class="paper-turn"
          :disabled="!adjacent.newer"
          @click="turn('newer')"
        >
          <span aria-hidden="true">←</span> 较新一期
        </button>
        <div class="current-edition">
          <span>{{ activeTopic?.name }}</span
          ><strong>{{ selectedLabel || "本期尚未发布" }}</strong>
          <label class="mobile-period">
            {{ selectedLabel ? selectedLabel.slice(5).replace(/\d{4}\./, "") : "选择刊期" }}
            <span aria-hidden="true">⌄</span>
            <select
              aria-label="选择周刊日期"
              :value="selection.week"
              @change="choose(selection.topic, $event.target.value)"
            >
              <option v-if="!selection.issue" disabled :value="selection.week">选择刊期</option>
              <option v-for="p in periods" :key="p.key" :value="p.key">
                {{ p.label }}
              </option>
            </select>
          </label>
        </div>
        <button
          class="paper-turn"
          :disabled="!adjacent.older"
          @click="turn('older')"
        >
          较早一期 <span aria-hidden="true">→</span>
        </button>
      </div>
      <section
        class="paper-desk"
        tabindex="0"
        :aria-busy="loading"
        aria-label="周刊阅读区，可用左右方向键翻期"
        @keydown="keyTurn"
        @pointerdown="startTouch"
        @pointerup="endTouch"
        @pointercancel="touch = null"
      >
        <div v-if="loading && issue" class="paper-loading-notice" role="status">
          正在打开{{ activeTopic?.name }}周刊…
        </div>
        <div
          v-if="loading && !issue"
          class="newspaper paper-loading"
          role="status"
        >
          <TopicMascot :topic="selection.topic" :size="96" />
          <p>正在打开这份周刊…</p>
        </div>
        <div v-else-if="error" class="newspaper paper-empty">
          <h2>这份周刊暂时没能打开</h2>
          <p role="alert">{{ error }}</p>
          <div class="actions">
            <button class="button secondary" @click="openIssue(true)">
              重试</button
            ><button class="link-button" @click="loadIndex">
              刷新期次目录
            </button>
          </div>
        </div>
        <article
          v-else-if="issue"
          :key="issue.id"
          class="newspaper"
          :class="{ 'paper-updating': loading }"
          :inert="loading || undefined"
          :aria-hidden="loading ? true : undefined"
        >
          <header class="paper-masthead">
            <TopicMascot
              :topic="issue.topic.slug"
              :size="88"
              :label="issue.topic.name + '栏目小鹊'"
            />
            <div>
              <p class="paper-kicker">一周 AI，准点报</p>
              <h2 class="paper-name">闻小鹊</h2>
              <p class="paper-topic-title">{{ issue.topic.name }}</p>
            </div>
            <div class="paper-stamp">
              <span>本期精选</span><strong>{{ issue.items.length }} 则</strong>
            </div>
          </header>
          <div class="paper-dateline">
            <time :datetime="issue.period_start">{{ periodLabel(issue) }}</time
            ><span>AI 整理 · 人工审核</span>
          </div>
          <details v-if="issue.items.length > 1" class="paper-contents">
            <summary>
              本期目录 <span>{{ issue.items.length }} 条</span>
            </summary>
            <ol>
              <li v-for="item in issue.items" :key="item.id">
                <RouterLink
                  @click="repeatItemJump($event, item.id)"
                  :to="{
                    path: '/read',
                    query: route.query,
                    hash: '#item-' + item.id,
                  }"
                  >{{ item.reading?.title || item.snapshot.title }}</RouterLink
                >
              </li>
            </ol>
          </details>
          <IssueContent
            :issue="issue"
            :catalog="contentLabels"
            newspaper
            :read-only="loading"
            :favorites="favorites"
            :busy="busy"
            @favorite="toggle"
          >
            <template #notice
              ><p v-if="notice" class="alert" role="alert">
                {{ notice }}
              </p></template
            >
          </IssueContent>
          <footer class="paper-colophon">
            <span>闻小鹊</span
            ><RouterLink to="/me/subscriptions">订阅这个方向 →</RouterLink>
          </footer>
        </article>
        <div v-else class="newspaper paper-empty">
          <TopicMascot :topic="selection.topic" :size="120" />
          <p class="eyebrow">{{ activeTopic?.name || "闻小鹊报刊架" }}</p>
          <h2>
            {{
              selection.invalid
                ? "没有找到这份周刊"
                : latestWeek
                  ? "这个日期还没有周刊"
                  : "第一份周刊，正在准备中"
            }}
          </h2>
          <p>
            {{
              latestWeek
                ? "可以打开本栏目的最新一期，或重新选择日期。"
                : "订阅后，新一期会发到你的邮箱。"
            }}
          </p>
          <div class="actions">
            <button
              v-if="latestWeek"
              class="button"
              @click="choose(selection.topic, latestWeek)"
            >
              阅读最新一期</button
            ><RouterLink v-else class="button" to="/me/subscriptions"
              >选择订阅</RouterLink
            ><RouterLink class="button secondary" to="/archive"
              >查看已发布周刊</RouterLink
            >
          </div>
        </div>
      </section>
      <div class="paper-controls paper-controls-bottom" v-if="issue && !error">
        <button
          class="paper-turn"
          :disabled="!adjacent.newer"
          @click="turn('newer')"
        >
          ← 较新一期</button
        ><span v-if="session.user?.is_member && (session.user.member_plan==='all'||session.user.member_topic_id===issue.topic.id)">翻阅其他刊期</span><RouterLink v-else to="/me/membership">{{session.user?.is_member?"本栏仅开放当期":"会员可翻阅往期"}}</RouterLink
        ><button
          class="paper-turn"
          :disabled="!adjacent.older"
          @click="turn('older')"
        >
          较早一期 →
        </button>
      </div>
      <p v-if="session.user?.is_member" class="paper-help">左右按钮翻期 · 手机可在报纸空白处横滑</p>
    </template>
  </div>
</template>
