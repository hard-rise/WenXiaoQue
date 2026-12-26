<script setup>
import TopicMascot from "../components/TopicMascot.vue";
import { onMounted, ref } from "vue";
import { allPages, api, session, safeUrl } from "../api";
const topics = ref([]),
  subs = ref([]),
  error = ref(""),
  busy = ref(false),
  loading = ref(true);
async function load() {
  try {
    [topics.value, subs.value] = await Promise.all([
      allPages("/topics/"),
      allPages("/me/subscriptions/"),
    ]);
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
const subscription = (t) =>
  subs.value.find((s) => s.topic === t.id && s.active);
async function action(fn) {
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function toggle(t) {
  action(async () => {
    const s = subscription(t);
    if (s) await api("/me/subscriptions/" + s.id + "/", { method: "DELETE" });
    else
      await api("/me/subscriptions/", {
        method: "POST",
        body: { topic: t.id, active: true },
      });
    subs.value = await allPages("/me/subscriptions/");
  });
}
function toggleMail() {
  action(async () => {
    session.user = await api("/auth/me/", {
      method: "PATCH",
      body: { mail_enabled: !session.user.mail_enabled },
    });
  });
}
onMounted(load);
</script>
<template>
  <div class="profile-page">
    <section class="page-head">
      <p class="eyebrow">你的阅读账户</p>
      <h1>我的订阅</h1>
      <p>五个栏目都能免费订阅邮件。想翻阅往期，请查看<RouterLink to="/me/membership">阅读会员</RouterLink>。</p>
      <p class="account-email">{{ session.user?.email }}</p>
    </section>
    <p v-if="error" class="alert" role="alert">{{ error }}</p>
    <p v-if="loading" class="empty" role="status">正在加载你的订阅…</p>
    <template v-else>
      <section class="panel subscription-panel">
        <div class="section-head">
          <div>
            <h2>关注的主题</h2>

          </div>
        </div>
        <div class="subscription-row" v-for="t in topics" :key="t.id">
          <div>
            <h3 class="topic-with-mascot">
              <TopicMascot :topic="t.slug" :size="52" />{{ t.name }}
            </h3>
            <p>{{ t.description }}</p>
            <span v-if="subscription(t)" class="subscription-status"
              >已订阅</span
            >
          </div>
          <button
            :class="['button', subscription(t) ? 'secondary' : '']"
            :disabled="busy"
            :aria-pressed="!!subscription(t)"
            :aria-label="(subscription(t) ? '取消订阅' : '订阅') + t.name"
            @click="toggle(t)"
          >
            {{ subscription(t) ? "取消订阅" : "订阅主题" }}
          </button>
        </div>
        <p class="muted subscription-explainer">
          从下一期开始收取周刊，可随时退订。
        </p>
        <div class="mail-settings">
          <div>
            <h3>邮件通知</h3>
            <p>新一期周刊发布后，发送到你的邮箱。</p>
          </div>
          <button
            class="mail-switch"
            role="switch"
            :aria-checked="!!session.user?.mail_enabled"
            aria-label="接收周刊邮件"
            :disabled="busy"
            @click="toggleMail"
          >
            <span
              class="switch-track"
              :class="{ on: session.user?.mail_enabled }"
              aria-hidden="true"
              ><span></span
            ></span>
            {{ session.user?.mail_enabled ? "已开启" : "已关闭" }}
          </button>
        </div>
        <p v-if="!session.user?.mail_enabled" class="muted mail-note">
          已暂停邮件发送。订阅仍会保留，你可以继续在线阅读。
        </p>
      </section>
    </template>
  </div>
</template>
