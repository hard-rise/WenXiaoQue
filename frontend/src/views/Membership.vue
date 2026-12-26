<script setup>
import { ref, computed, onMounted } from "vue";
import { api, allPages, session } from "../api";
import "./membership.css";
const info = ref(null),
  topics = ref([]),
  busy = ref(false),
  error = ref(""),
  plan = ref("all"),
  topic = ref(null);
const locked = computed(
  () => info.value?.is_member || info.value?.status === "pending",
);
const label = computed(() =>
  plan.value === "single"
    ? topics.value.find((t) => t.id === topic.value)?.name || "单栏"
    : "全栏",
);
async function refresh(apply = false) {
  if (busy.value) return;
  const user = session.user;
  busy.value = true;
  error.value = "";
  try {
    const body =
      plan.value === "single"
        ? { plan: "single", topic: topic.value }
        : { plan: "all" };
    if (!apply) topics.value = await allPages("/topics/");
    if (user !== session.user) return;
    const result = await api(
      "/me/membership/",
      apply ? { method: "POST", body } : {},
    );
    if (user !== session.user) return;
    info.value = result;
    if (locked.value) {
      topic.value =
        result.status === "pending"
          ? result.pending_topic
          : result.member_topic_id;
      plan.value = topic.value ? "single" : "all";
    }
    const { is_member, member_until, member_plan, member_topic_id } = result;
    Object.assign(user, {
      is_member,
      member_until,
      member_plan,
      member_topic_id,
    });
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(() => refresh());
</script>
<template>
  <section class="member-page">
    <small>闻小鹊　 /　 阅读会员</small>
    <h1>{{ info?.is_member ? label + "会员" : "想翻哪一栏的旧报？" }}</h1>
    <p>
      五个栏目当期免费读，邮件也可自由订阅。开通会员后，可以翻阅所选栏目的全部往期、收藏新闻、查看每周新闻榜。
    </p>
    <p role="alert" v-if="error">{{ error }}</p>
    <template v-if="info">
      <fieldset class="tier-options" v-if="!locked" :disabled="busy">
        <legend>选择月会员</legend>
        <label
          ><input type="radio" v-model="plan" value="single" /> 单栏会员
          <strong>4.9 元 / 月</strong></label
        >
        <label v-if="plan === 'single'"
          >选择一个栏目
          <select v-model="topic">
            <option disabled :value="null">请选择</option>
            <option v-for="t in topics" :key="t.id" :value="t.id">
              {{ t.name }}
            </option>
          </select></label
        >
        <label
          ><input type="radio" v-model="plan" value="all" /> 全栏会员
          <strong>9.9 元 / 月</strong></label
        >
      </fieldset>
      <div class="member-line" v-else>
        <h2>{{ label }} · {{ plan === "single" ? "单栏" : "全部栏目" }}</h2>
        <strong>{{ plan === "single" ? "4.9" : "9.9" }} 元 / 月</strong>
      </div>
      <p v-if="info.member_until">
        {{ info.is_member ? "有效至" : "上次到期" }}　{{
          new Date(info.member_until).toLocaleString("zh-CN", {
            timeZone: "Asia/Shanghai",
          })
        }}（北京时间）
      </p>
      <p v-if="info.status === 'pending'" role="status">
        申请已提交，等待管理员确认。
      </p>
      <p v-else-if="info.status === 'rejected'">上次申请未通过，可重新申请。</p>
      <div class="member-actions" v-if="info.is_member">
        <RouterLink to="/me/favorites">我的收藏</RouterLink
        ><RouterLink to="/archive">往期周刊</RouterLink
        ><RouterLink to="/ranking">每周新闻榜</RouterLink>
      </div>
      <p class="muted">
        管理员确认后开通一个月。续期沿用原方案，到期后可换栏目或档位。申请不扣款。
      </p>
      <button
        class="button"
        v-if="info.status !== 'pending'"
        :disabled="busy || (plan === 'single' && !topic)"
        @click="refresh(true)"
      >
        {{ info.is_member ? "申请续期一个月" : "申请开通一个月" }}
      </button>
    </template>
    <button class="button secondary" :disabled="busy" @click="refresh()">
      {{ busy ? "处理中…" : "刷新状态" }}
    </button>
  </section>
</template>
