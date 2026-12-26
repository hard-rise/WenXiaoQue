<script setup>
import { computed, ref, onMounted, onUnmounted } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { api, allPages, labels, date, safeUrl } from "../api";
import { lastCompletedWeek, currentWeek } from "../periods";
import { analysisLabel, budgetNotice } from "../editor-policy";
import { issueCards } from "../issue-cards";
import IssueContent from "../components/IssueContent.vue";
import { previewPublication, describeDelivery } from "../publication.js";
import WeeklySend from "../components/WeeklySend.vue";
const weekStart = ref(lastCompletedWeek()),
  allowCurrentWeek = ref(false),
  replaceDraft = ref(false),
  preview = ref(false);
const tab = ref("overview"),
  metrics = ref(null),
  topics = ref([]),
  sources = ref([]),
  runs = ref([]),
  issues = ref([]),
  articles = ref([]),
  deliveries = ref([]),
  error = ref(""),
  notice = ref(""),
  busy = ref(false),
  loading = ref(true),
  selected = ref(null),
  confirmation = ref(""),
  editor = ref({ title: "", body: "" }),
  articlePage = ref(1),
  articleNext = ref(false),
  query = ref(""),
  state = ref("");
const analyses = ref([]),
  labelCatalog = ref([]),
  initialItemLabels = ref([]),
  removeId = ref(null),
  itemEditor = ref(null);
const budgetText = computed(() => budgetNotice(metrics.value?.budget_policy));
const mailNotice = computed(() =>
  metrics.value?.mail_mode === "smtp"
    ? "当前为 SMTP 模式，邮件将实际发送。"
    : "当前为本地预览模式，不会发出邮件。",
);
const itemDirty = computed(() => {
  if (!itemEditor.value) return false;
  const original = selected.value.items.find(
    (item) => item.id === itemEditor.value.item_id,
  )?.snapshot;
  return (
    JSON.stringify(itemEditor.value.content_labels) !==
      JSON.stringify(initialItemLabels.value) ||
    ["title", "summary", "relevance", "quick_summary"].some(
      (key) => (itemEditor.value[key] || "") !== (original?.[key] || ""),
    )
  );
});
const dirty = computed(
  () =>
    selected.value?.status === "draft" &&
    (itemDirty.value ||
      editor.value.title !== selected.value.title ||
      editor.value.body !== selected.value.body),
);
const approval = ref(null);
const draftHeaders = () => ({ "If-Match": '"' + selected.value.revision + '"' });
const previewIssue = computed(() =>
  selected.value ? { ...selected.value, ...editor.value,
      items: dirty.value ? selected.value.items.map(item => ({...item, reading: null})) : selected.value.items } : null,
);
function canLeave() {
  return (
    !dirty.value || window.confirm("草稿有未保存的修改。确定放弃这些修改吗？")
  );
}
function beforeUnload(event) {
  if (dirty.value) {
    event.preventDefault();
    event.returnValue = "";
  }
}
onBeforeRouteLeave(canLeave);
const tabs = [
  ["overview", "运行概览"],
  ["sources", "信息来源"],
  ["articles", "资讯与质量"],
  ["analyses", "AI 解读"],
  ["issues", "周刊审核"],
  ["runs", "任务记录"],
  ["deliveries", "投递记录"],
];
let timer,
  closed = false;
async function refresh() {
  const [m, r] = await Promise.all([
    api("/admin/metrics/"),
    api("/admin/runs/"),
  ]);
  metrics.value = m;
  runs.value = r.results;
}
async function publishBatch(body) {
  if (busy.value || dirty.value) return;
  busy.value = true;
  notice.value = error.value = "";
  try {
    const result = await api("/admin/issues/batch-publish/", { method: "POST", body });
    if (!result.published) throw new Error("请刷新核对发布状态。");
    selected.value = itemEditor.value = removeId.value = null;
    confirmation.value = "";
    notice.value = "已发布 " + result.rows.length + " 份周刊。" +
      (result.smtp ? (result.emails ? result.emails + " 封邮件已排队，请在投递记录查看结果。" : "本次没有有效收件人。") : "本次为模拟投递。");
    await load();
  } catch (e) {
    error.value = e.message + " 请刷新状态后核对周刊及投递记录。";
  } finally {
    busy.value = false;
  }
}
async function load() {
  loading.value = true;
  error.value = "";
  try {
    await refresh();
    const [loadedTopics, loadedSources, loadedIssues, loadedLabels] =
      await Promise.all([
        allPages("/topics/"),
        allPages("/admin/sources/"),
        allPages("/admin/issues/"),
        api("/content-labels/"),
      ]);
    topics.value = loadedTopics;
    sources.value = loadedSources;
    issues.value = loadedIssues;
    labelCatalog.value = loadedLabels.labels;
    deliveries.value = (await api("/admin/deliveries/")).results;
    analyses.value = (await api("/admin/analyses/")).results;
    await loadArticles(true);
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
async function loadArticles(reset = true) {
  if (reset) articlePage.value = 1;
  const d = await api(
    "/admin/articles/?page=" +
      articlePage.value +
      "&q=" +
      encodeURIComponent(query.value) +
      "&state=" +
      encodeURIComponent(state.value),
  );
  articles.value = reset ? d.results : [...articles.value, ...d.results];
  articleNext.value = !!d.next;
}
async function act(fn) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function queue(kind, topic, forWeek = false) {
  if (kind === "generate" || forWeek) {
    if (!weekStart.value) {
      error.value = "请先选择周刊开始日期（星期一）。";
      return;
    }
    if (
      kind === "generate" &&
      replaceDraft.value &&
      !window.confirm(
        "重建会覆盖所选主题、所选周的未发布草稿。确认已保存需要保留的内容？",
      )
    )
      return;
  }
  act(async () => {
    const r = await api("/admin/runs/", {
      method: "POST",
      body: {
        kind,
        ...(topic ? { topic: topic.id } : {}),
        ...(kind === "generate" || forWeek
          ? {
              week_start: weekStart.value,
              allow_current_week: allowCurrentWeek.value,
            }
          : {}),
        ...(kind === "generate" ? { replace_draft: replaceDraft.value } : {}),
      },
    });
    notice.value = `任务 #${r.id} 已排队。后台工作进程启动后会自动处理。`;
    await refresh();
    tab.value = "runs";
  });
}
function toggleSource(s) {
  act(async () => {
    await api("/admin/sources/" + s.id + "/", {
      method: "PATCH",
      body: { enabled: !s.enabled },
    });
    sources.value = await allPages("/admin/sources/");
  });
}
function edit(i) {
  if (busy.value || !canLeave()) return;
  selected.value = i;
  editor.value = { title: i.title, body: i.body };
  confirmation.value = "";
  notice.value = "";
  removeId.value = null;
  itemEditor.value = null;
  preview.value = false;
}
function editItem(item) {
  if (busy.value) return;
  if (dirty.value) {
    error.value = "请先保存或取消当前修改，再编辑另一条内容。";
    return;
  }
  error.value = "";
  confirmation.value = "";
  removeId.value = null;
  preview.value = false;
  itemEditor.value = {
    item_id: item.id,
    title: item.snapshot.title,
    summary: item.snapshot.summary,
    quick_summary: item.snapshot.quick_summary || "",
    relevance: item.snapshot.relevance,
    content_labels:
      issueCards(selected.value, labelCatalog.value)
        .cards.find((card) => card.item.id === item.id)
        ?.contentLabels.map((label) => label.id) || [],
  };
  initialItemLabels.value = [...itemEditor.value.content_labels];
}
function labelDisabled(label) {
  const picked = itemEditor.value?.content_labels || [];
  if (picked.includes(label.id)) return false;
  return (
    picked.length >= 3 ||
    labelCatalog.value.filter(
      (entry) => entry.group === label.group && picked.includes(entry.id),
    ).length >= 2
  );
}
function cancelItemEdit() {
  if (!itemDirty.value || window.confirm("确定放弃这条内容的未保存修改吗？"))
    itemEditor.value = null;
}
function saveItem() {
  act(async () => {
    selected.value = await api(
      "/admin/issues/" + selected.value.id + "/edit-item/",
      { method: "POST", headers: draftHeaders(), body: itemEditor.value },
    );
    editor.value = { title: selected.value.title, body: selected.value.body };
    itemEditor.value = null;
    issues.value = await allPages("/admin/issues/");
    notice.value = "条目已保存，刊物正文已同步；原始材料和 AI 分析记录保留。";
  });
}
function removeItem() {
  if (dirty.value) { error.value = "请先保存当前修改。"; return; }
  act(async () => {
    selected.value = await api(
      "/admin/issues/" + selected.value.id + "/remove-item/",
      { method: "POST", headers: draftHeaders(), body: { item_id: removeId.value } },
    );
    editor.value = { title: selected.value.title, body: selected.value.body };
    removeId.value = null;
    issues.value = await allPages("/admin/issues/");
    notice.value = "已移除条目并重建草稿正文。";
  });
}
function save() {
  confirmation.value = "";
  act(async () => {
    selected.value = await api("/admin/issues/" + selected.value.id + "/", {
      method: "PATCH",
      headers: draftHeaders(),
      body: editor.value,
    });
    editor.value = { title: selected.value.title, body: selected.value.body };
    issues.value = await allPages("/admin/issues/");
    notice.value = "草稿已保存。";
  });
}
function reviewSingle() {
  if (dirty.value || itemEditor.value) return;
  confirmation.value = "";
  const draft = selected.value;
  act(async () => {
    const review = await previewPublication(api, [draft.id]);
    if (review.rows[0]?.draft_revision !== draft.revision || selected.value !== draft)
      throw new Error("稿件已变化。请重新打开本期，核对最新内容。");
    approval.value = review;
    preview.value = true;
    confirmation.value = "publish";
  });
}
function publish() {
  const review = approval.value;
  if (busy.value || dirty.value || !review || itemEditor.value ||
      review.rows[0]?.draft_revision !== selected.value.revision) return;
  confirmation.value = "";
  approval.value = null;
  return publishBatch({ids: [selected.value.id], revision: review.revision});
}
function deliver() {
  act(async () => {
    const r = await api("/admin/issues/" + selected.value.id + "/deliver/", {
      method: "POST",
    });
    confirmation.value = "";
    notice.value = `投递任务 #${r.id} 已排队；同一期不会自动重复发送。`;
    await refresh();
  });
}
async function poll() {
  try {
    if (
      !document.hidden &&
      runs.value.some((r) => ["queued", "running"].includes(r.status))
    ) {
      await refresh();
      issues.value = await allPages("/admin/issues/");
      deliveries.value = (await api("/admin/deliveries/")).results;
      analyses.value = (await api("/admin/analyses/")).results;
    }
  } catch (e) {
    error.value = e.message;
  } finally {
    if (!closed) timer = setTimeout(poll, 10000);
  }
}
onMounted(async () => {
  window.addEventListener("beforeunload", beforeUnload);
  await load();
  if (!closed) timer = setTimeout(poll, 10000);
});
onUnmounted(() => {
  window.removeEventListener("beforeunload", beforeUnload);
  closed = true;
  clearTimeout(timer);
});
</script>
<template>
  <section class="page-head manage-head">
    <div>
      <p class="eyebrow">内容管理</p>
      <h1>小鹊编辑台</h1>
      <p>从信息源，到一份可以放心交付的周刊。</p>
    </div>
    <div class="actions">
      <a href="/admin/" target="_blank" rel="noopener" class="text-link"
        >数据管理</a
      ><a href="/api/docs/" target="_blank" rel="noopener" class="text-link"
        >接口文档</a
      ><button class="small-button" :disabled="loading || busy" @click="load">
        刷新状态
      </button>
    </div>
  </section>
  <nav class="tabs" aria-label="管理功能">
    <button
      v-for="[key, label] in tabs"
      :key="key"
      :class="{ selected: tab === key }"
      @click="tab = key"
    >
      {{ label }}
    </button>
  </nav>
  <p v-if="error" class="alert" role="alert">{{ error }}</p>
  <p v-if="notice" class="notice" role="status">{{ notice }}</p>
  <p v-if="loading" class="empty">正在获取管理数据…</p>
  <template v-else>
    <section v-if="tab === 'overview' && metrics">
      <WeeklySend
        :issues="issues"
        :busy="busy"
        :dirty="dirty"
        @publish="publishBatch"
        @reload="load"
        @records="tab = 'deliveries'"
      />
      <div class="stats">
        <div>
          <small>已保存资讯</small><strong>{{ metrics.articles }}</strong>
        </div>
        <div>
          <small>已发布周刊</small><strong>{{ metrics.issues }}</strong>
        </div>
        <div>
          <small>实际模型请求</small><strong>{{ metrics.requests }}</strong>
        </div>
        <div>
          <small>用量待核实</small><strong>{{ metrics.usage_unknown }}</strong>
        </div>
      </div>
      <div class="panel">
        <h2>当前运行方式</h2>
        <div class="pills">
          <span class="pill"
            >AI：{{ metrics.ai_enabled ? "已开启" : "已关闭" }}</span
          ><span class="pill"
            >定时任务：{{
              metrics.scheduler_enabled ? "已开启" : "已关闭"
            }}</span
          ><span class="pill"
            >邮件：{{
              metrics.mail_mode === "smtp"
                ? "SMTP 实际发送"
                : "本地预览，不会发出"
            }}</span
          >
        </div>
        <p class="muted">
          任务最近活动：{{
            date(metrics.worker_last_heartbeat)
          }}。后台工作进程需要单独运行。
        </p>
        <div class="actions">
          <button class="button" :disabled="busy" @click="queue('collect')">
            采集最新信息</button
          ><button
            class="button secondary"
            :disabled="busy || !metrics.ai_enabled"
            @click="queue('analyze')"
          >
            分析新增候选
          </button>
        </div>
      </div>
      <div class="panel">
        <h2>用量与预算</h2>
        <p class="muted">
          统计范围仅为本项目；未知用量保留预留费用，不视为免费。
        </p>
        <p class="muted">{{ budgetText }}</p>
        <p v-if="!metrics.weekly_budgets?.length">暂无模型调用账目。</p>
        <div
          class="budget-row"
          v-for="b in metrics.weekly_budgets || []"
          :key="b.week_start"
        >
          <strong>{{ b.week_start }} 起的一期</strong>
          <span
            >已结算及预留 ¥{{ Number(b.spent).toFixed(4) }} / ¥{{
              Number(b.limit).toFixed(2)
            }}</span
          >
          <progress
            :value="Number(b.spent)"
            :max="Number(b.limit)"
            aria-label="本期共享预算使用"
          ></progress>
        </div>
      </div>
      <div class="panel">
        <h2>内容完整性</h2>
        <div class="pills">
          <span
            class="pill"
            v-for="s in metrics.content_states"
            :key="s.content_state"
            >{{ labels[s.content_state] || s.content_state }}：{{
              s.count
            }}</span
          >
        </div>
      </div>
    </section>
    <section v-if="tab === 'sources'" class="panel">
      <h2>信息来源</h2>
      <p class="muted">
        新来源请先在数据管理中配置，并验证可访问性后启用。状态反映最近一次采集。
      </p>
      <article v-for="s in sources" :key="s.id" class="subscription-row">
        <div>
          <h3>
            {{ s.name }}
            <span class="pill">{{ s.enabled ? "已启用" : "未启用" }}</span>
          </h3>
          <a :href="safeUrl(s.url)" target="_blank" rel="noopener noreferrer">{{
            s.url
          }}</a>
          <p>
            最近成功：{{ date(s.last_success_at) }} ·
            {{ s.last_error ? "异常：" + s.last_error : "暂无失败记录" }}
          </p>
        </div>
        <button class="small-button" :disabled="busy" @click="toggleSource(s)">
          {{ s.enabled ? "暂停" : "启用" }}
        </button>
      </article>
    </section>
    <section v-if="tab === 'articles'">
      <form class="filter-bar" @submit.prevent="act(() => loadArticles(true))">
        <label
          >标题搜索<input v-model="query" placeholder="搜索资讯标题" /></label
        ><label
          >内容状态<select v-model="state">
            <option value="">全部状态</option>
            <option
              v-for="s in ['full', 'summary', 'extract_failed', 'title_only']"
              :key="s"
              :value="s"
            >
              {{ labels[s] }}
            </option>
          </select></label
        ><button class="button" :disabled="busy">查询</button>
      </form>
      <div v-for="a in articles" :key="a.id" class="panel">
        <div class="pills">
          <span class="pill">{{ labels[a.content_state] }}</span
          ><span class="muted"
            >{{ date(a.effective_at) }} ·
            {{
              a.time_basis === "published" ? "源发布时间" : "以采集时间代替"
            }}</span
          >
        </div>
        <h3>
          <a :href="safeUrl(a.url)" target="_blank" rel="noopener noreferrer">{{
            a.title
          }}</a>
        </h3>
        <p v-if="a.publication_status === 'preprint'" class="muted">
          arXiv 预印本；不代表已经同行评审。
        </p>
        <details>
          <summary>查看已保存的正文 / 摘要</summary>
          <p class="plain-text">
            {{ a.content || "只有标题，不能进入自动解读。" }}
          </p>
        </details>
      </div>
      <p v-if="!articles.length" class="empty">没有符合条件的资讯。</p>
      <button
        v-if="articleNext"
        class="button secondary"
        :disabled="busy"
        @click="
          act(async () => {
            articlePage++;
            await loadArticles(false);
          })
        "
      >
        加载更多资讯
      </button>
    </section>
    <section v-if="tab === 'analyses'">
      <p class="muted">
        最近 20 次主题分析。评分和解读由 AI
        生成，发布前仍需核对原文；历史结果保留，不代表都将入选周刊。
      </p>
      <article v-for="a in analyses" :key="a.id" class="panel">
        <div class="pills">
          <span class="pill">{{ a.topic_name }}</span
          ><span class="pill">{{ labels[a.status] || a.status }}</span
          ><span v-if="a.score !== null" class="pill"
            >评分 {{ a.score }} / 10</span
          >
        </div>
        <h3>{{ a.article_title }}</h3>
        <p>{{ a.summary }}</p>
        <details>
          <summary>查看判断理由</summary>
          <p>{{ a.reason }}</p>
          <p class="muted">{{ a.model }} · {{ date(a.created_at) }}</p>
        </details>
        <details v-if="a.evidence">
          <summary>核对当次 AI 使用的材料</summary>
          <p class="muted">
            {{ labels[a.evidence.state] || "完整性未记录" }}
            ·
            {{
              a.evidence.truncated === true
                ? "已截断"
                : a.evidence.truncated === false
                  ? "未截断"
                  : "历史记录未注明是否截断"
            }}
          </p>
          <ul v-if="a.evidence.warnings.length" class="notice">
            <li v-for="warning in a.evidence.warnings" :key="warning">
              {{ warning }}
            </li>
          </ul>
          <h4>{{ a.evidence.title || "未保存输入标题" }}</h4>
          <p class="plain-text">
            {{ a.evidence.content || "未保存输入正文。" }}
          </p>
        </details>
        <a
          :href="safeUrl(a.article_url)"
          target="_blank"
          rel="noopener noreferrer"
          class="text-link"
          >核对原文</a
        >
      </article>
      <p v-if="!analyses.length" class="empty">尚未完成 AI 分析。</p>
    </section>
    <section v-if="tab === 'issues'">
      <div class="panel">
        <h2>按周生成草稿</h2>
        <p class="muted">
          默认选择上周。补刊时请选择对应周的星期一。每个栏目每期最多选 5 条。
        </p>
        <div class="filter-bar">
          <label
            >开始日期（北京时间，星期一）<input
              type="date"
              v-model="weekStart"
              :max="allowCurrentWeek ? currentWeek() : lastCompletedWeek()"
          /></label>
          <button
            class="small-button"
            :disabled="busy"
            @click="weekStart = lastCompletedWeek()"
          >
            选择上一周
          </button>
        </div>
        <label class="check-row"
          ><input
            type="checkbox"
            v-model="allowCurrentWeek"
            :disabled="busy"
          />允许本周截稿（以任务入队时间为准）</label
        >
        <label class="check-row"
          ><input
            type="checkbox"
            v-model="replaceDraft"
            :disabled="busy"
          />重新生成已有草稿（会覆盖已保存的编辑内容）</label
        >
        <p class="muted">
          先分析所选周，任务完成后再按栏目生成草稿。已有草稿默认保留，已发布的周刊无法重建。
        </p>
        <p class="muted">
          {{ budgetText }} 相同内容在栏目和分析配置不变时复用已有结果。
        </p>
        <p v-if="metrics && !metrics.ai_enabled" class="muted">
          AI 分析已关闭。请先启用模型，再分析新内容或对多条候选资讯去重。
        </p>
        <button
          class="button secondary"
          :disabled="busy || !metrics?.ai_enabled || !topics.length"
          @click="queue('analyze', null, true)"
        >
          {{ analysisLabel(topics.length) }}
        </button>
        <div class="actions">
          <button
            v-for="t in topics"
            :key="t.id"
            class="small-button"
            :disabled="busy"
            @click="queue('generate', t)"
          >
            生成「{{ t.name }}」
          </button>
        </div>
      </div>
      <div class="editor-grid">
        <div>
          <button
            v-for="i in issues"
            :key="i.id"
            class="issue-picker"
            :class="{ selected: selected?.id === i.id }"
            @click="edit(i)"
          >
            <span class="pill">{{ labels[i.status] }}</span
            ><strong>{{ i.title }}</strong
            ><small>{{ i.items.length }} 条内容</small>
          </button>
          <p v-if="!issues.length" class="empty">完成分析后生成第一份草稿。</p>
        </div>
        <div v-if="selected" class="panel editor">
          <p class="eyebrow">
            {{ labels[selected.status] }} / #{{ selected.id }}
          </p>
          <nav class="tabs" aria-label="草稿查看方式">
            <button :class="{ selected: !preview }" @click="preview = false">
              编辑正文
            </button>
            <button
              :class="{ selected: preview }"
              :disabled="!!itemEditor"
              @click="preview = true"
            >
              阅读预览
            </button>
          </nav>
          <p v-if="dirty" class="muted" role="status">
            {{
              itemEditor
                ? "单条内容尚未保存，保存后可预览。"
                : "有未保存的修改；预览展示当前编辑正文。"
            }}
          </p>
          <IssueContent
            v-if="preview"
            :issue="previewIssue"
            :preview="selected.status !== 'published'"
            read-only
          />
          <div v-show="!preview">
            <label
              >刊物标题<input
                v-model="editor.title"
                maxlength="200"
                :readonly="
                  selected.status !== 'draft' || !!itemEditor
                " /></label
            ><label
              >刊物正文<textarea
                v-model="editor.body"
                rows="18"
                :readonly="selected.status !== 'draft' || !!itemEditor"
              ></textarea>
            </label>
          </div>
          <p class="muted">{{ selected.coverage.note }}</p>
          <details>
            <summary>核对与编辑条目（{{ selected.items.length }} 条）</summary>
            <article
              v-for="i in selected.items"
              :key="i.id"
              class="source-item"
            >
              <h3>{{ i.snapshot.title }}</h3>
              <p>{{ i.snapshot.summary }}</p>
              <p>关注点：{{ i.snapshot.relevance }}</p>
              <p class="muted">
                {{ labels[i.snapshot.content_state] }} ·
                {{
                  i.snapshot.publication_status === "preprint"
                    ? "预印本"
                    : "发表状态以原文为准"
                }}
              </p>
              <a
                :href="safeUrl(i.snapshot.url)"
                target="_blank"
                rel="noopener noreferrer"
                >查阅原文</a
              ><button
                v-if="selected.status === 'draft'"
                class="small-button"
                :disabled="busy"
                @click="editItem(i)"
              >
                编辑此条</button
              ><button
                v-if="selected.status === 'draft'"
                class="small-button"
                :disabled="busy || !!itemEditor"
                @click="removeId = i.id"
              >
                移除此条
              </button>
            </article>
          </details>
          <form v-if="itemEditor" class="panel" @submit.prevent="saveItem">
            <h3>编辑单条内容</h3>
            <p class="muted">
              仅替换当前条目。其他条目、导语和截稿说明保持不变。
              请先修改条目，再调整整期正文。
            </p>
            <label
              >条目标题<input
                v-model="itemEditor.title"
                maxlength="1000"
                required
            /></label>
            <label
              >一句话速读（最多 50 字）<textarea
                v-model="itemEditor.quick_summary"
                maxlength="50"
                rows="2"
                placeholder="用一句话说清谁做了什么，保留必要的研究限定。"
              ></textarea>
              <small class="muted"
                >{{ Array.from(itemEditor.quick_summary || "").length }}/50 ·
                留空时仅展示正文摘录</small
              >
            </label>
            <label
              >AI 解读（最多 150 字）<textarea
                v-model="itemEditor.summary"
                maxlength="150"
                rows="5"
                placeholder="补充方法、关键结果、适用条件或局限，不重复速览原句。"
                required
              ></textarea>
              <small class="muted"
                >{{ Array.from(itemEditor.summary || "").length }}/150 ·
                补充细节，不复述速览</small
              >
            </label>
            <fieldset class="classification-picker">
              <legend>内容分类（最多 3 个）</legend>
              <p class="muted">
                按文章内容选领域与重点，可留空；每个维度最多 2
                个。新增领域不等于已开通对应订阅。
              </p>
              <div
                v-for="group in [
                  { id: 'field', name: '涉及领域' },
                  { id: 'focus', name: '内容重点' },
                ]"
                :key="group.id"
              >
                <p class="classification-group">{{ group.name }}</p>
                <div class="classification-options">
                  <label
                    v-for="label in labelCatalog.filter(
                      (entry) => entry.group === group.id,
                    )"
                    :key="label.id"
                    class="classification-option"
                  >
                    <input
                      v-model="itemEditor.content_labels"
                      type="checkbox"
                      :value="label.id"
                      :disabled="labelDisabled(label)"
                    />{{ label.label }}
                  </label>
                </div>
              </div>
            </fieldset>
            <label
              >选入理由（供编辑参考）<textarea
                v-model="itemEditor.relevance"
                maxlength="2000"
                rows="3"
                required
              ></textarea>
              <small class="muted"
                >新稿不将此项拼入 AI 解读，重要条件请写入上方解读。</small
              >
            </label>
            <div class="actions">
              <button class="button" :disabled="busy">
                保存条目并同步正文
              </button>
              <button
                type="button"
                class="link-button"
                :disabled="busy"
                @click="cancelItemEdit"
              >
                取消编辑
              </button>
            </div>
          </form>
          <div v-if="removeId" class="alert">
            <p>
              移除后将重排剩余条目。移除最后一条将清空草稿。
            </p>
            <div class="actions">
              <button class="small-button" :disabled="busy" @click="removeItem">
                确认移除并重建</button
              ><button
                class="link-button"
                :disabled="busy"
                @click="removeId = null"
              >
                取消
              </button>
            </div>
          </div>
          <div v-if="selected.status === 'draft'" class="actions">
            <button
              class="button secondary"
              :disabled="busy || !!itemEditor"
              @click="save"
            >
              保存草稿</button
            ><button
              class="button"
              :disabled="busy || !!itemEditor || dirty"
              @click="reviewSingle"
            >
              预览发布范围
            </button>
          </div>
          <div v-if="selected.status === 'published'" class="actions">
            <RouterLink class="text-link" :to="'/read?issue=' + selected.id"
              >查看公开页面</RouterLink
            ><button
              class="button"
              :disabled="busy"
              @click="confirmation = 'deliver'"
            >
              继续处理待投递邮件
            </button>
          </div>
          <div v-if="confirmation && (confirmation !== 'publish' || (!dirty && !itemEditor && approval))" class="notice">
            <p>
              {{
                confirmation === "publish"
                  ? "核对稿件及投递范围：" + describeDelivery(approval) + "。确认后正文锁定。"
                  : "只处理发布时已生成的待投递记录，不向后来订阅的用户补发。"
              }}
              {{ mailNotice }}
            </p>
            <div class="actions">
              <button
                class="button"
                :disabled="busy"
                @click="confirmation === 'publish' ? publish() : deliver()"
              >
                {{
                  busy
                    ? "处理中…"
                    : "确认" + (confirmation === "publish" ? "发布" : "分发")
                }}</button
              ><button
                class="link-button"
                :disabled="busy"
                @click="confirmation = ''"
              >
                取消
              </button>
            </div>
          </div>
        </div>
        <div v-else class="empty bordered">
          选择左侧一期周刊，检查内容并编辑。
        </div>
      </div>
    </section>
    <section v-if="tab === 'runs'">
      <p class="muted">
        显示最近 20 项；存在排队或运行任务时每 10
        秒更新。任务失败可手动重跑，记录会保留。
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>编号 / 类型</th>
              <th>状态</th>
              <th>创建日期</th>
              <th>结果 / 错误</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in runs" :key="r.id">
              <td>#{{ r.id }} · {{ labels[r.kind] }}</td>
              <td>
                <span class="pill">{{ labels[r.status] || r.status }}</span>
              </td>
              <td>{{ date(r.created_at) }}</td>
              <td>
                <details>
                  <summary>{{ r.error || "查看任务结果" }}</summary>
                  <pre>{{ JSON.stringify(r.report, null, 2) }}</pre>
                </details>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!runs.length" class="empty">还没有任务记录。</p>
    </section>
    <section v-if="tab === 'deliveries'">
      <p class="muted">
        显示最近 20 项。服务器接收不代表用户已阅读；“待核查”不会自动重发。
      </p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>周刊 / 用户编号</th>
              <th>状态</th>
              <th>发送尝试</th>
              <th>时间 / 备注</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in deliveries" :key="d.id">
              <td>#{{ d.issue }} / #{{ d.user }}</td>
              <td>{{ labels[d.status] || d.status }}</td>
              <td>{{ d.attempts }}</td>
              <td>{{ date(d.sent_at) }} {{ d.error }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!deliveries.length" class="empty">还没有投递记录。</p>
    </section>
  </template>
</template>
