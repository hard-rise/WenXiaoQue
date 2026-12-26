<script setup>
import { useRoute, useRouter } from "vue-router";
import { api, session } from "./api";
import { computed, ref, watch, onMounted, onBeforeUnmount } from "vue";
const router = useRouter(),
  route = useRoute(),
  content = ref(null),
  error = ref("");
const isEditor = computed(
  () => route.meta.staff === true && session.user?.is_staff === true,
);
const weeklyMenu = ref(null);
const inWeeklyArea = computed(() =>
  ["/ranking", "/me/membership", "/archive", "/me/favorites", "/me/subscriptions"].includes(route.path),
);
watch(
  () => route.fullPath,
  () => {
    if (weeklyMenu.value) weeklyMenu.value.open = false;
  },
);
function closeMenu(event) {
  if (weeklyMenu.value && !weeklyMenu.value.contains(event.target))
    weeklyMenu.value.open = false;
}
onMounted(() => document.addEventListener("click", closeMenu));
onBeforeUnmount(() => document.removeEventListener("click", closeMenu));
watch(() => session.user?.member_until, (until, old, cleanup) => {
  if (!until || !session.user?.is_member) return;
  let timer;
  function check() {
    const left = Date.parse(until) - Date.now();
    if (left > 0) timer = setTimeout(check, Math.min(left, 86400000));
    else if (session.user) {
      session.user.is_member = false;
      if (route.meta.member) router.replace("/me/membership");
    }
  }
  check();
  cleanup(() => clearTimeout(timer));
}, { immediate: true });
async function logout() {
  try {
    await api("/auth/logout/", { method: "POST" });
    session.user = null;
    await router.push("/");
  } catch (e) {
    error.value = e.message;
  }
}
</script>
<template>
  <a class="skip-link" href="#content" @click.prevent="content?.focus()"
    >跳到正文</a
  >
  <header class="site-header" :class="{ 'admin-header': isEditor }">
    <div class="nav-wrap">
      <RouterLink to="/" class="brand" aria-label="闻小鹊首页"
        ><img src="/brand/magpie.svg" width="48" height="48" alt="" />
        <span class="brand-copy"
          ><strong>闻小鹊</strong
          ><small>{{
            isEditor ? "内容管理端" : "一周 AI，准点报"
          }}</small></span
        ></RouterLink
      >
      <nav v-if="isEditor" aria-label="管理导航">
        <RouterLink to="/">返回阅读网站</RouterLink>
        <RouterLink to="/manage">编辑台</RouterLink>
        <RouterLink to="/manage/memberships">会员审核</RouterLink>
        <RouterLink to="/manage/featured">精选审核</RouterLink>
        <button class="link-button muted" @click="logout">退出</button>
      </nav>
      <nav v-else aria-label="主导航">
        <RouterLink to="/" exact-active-class="active">首页</RouterLink>
        <RouterLink to="/read" active-class="active">读周刊</RouterLink>
        <details
          ref="weeklyMenu"
          class="weekly-menu"
          :class="{ 'weekly-menu-current': inWeeklyArea }"
          @keydown.esc="$event.currentTarget.open = false"
        >
          <summary>我的周刊 <span aria-hidden="true">⌄</span></summary>
          <div class="weekly-dropdown">
            <RouterLink to="/me/subscriptions">我的订阅</RouterLink>
            <RouterLink to="/me/membership">{{ session.user?.is_member ? '我的会员' : '开通会员' }}</RouterLink>
            <RouterLink to="/ranking">每周新闻榜</RouterLink>
            <RouterLink to="/me/favorites">我的收藏</RouterLink>
            <RouterLink to="/archive">周刊归档</RouterLink>
            <button v-if="session.user" class="mobile-logout link-button" @click="logout">退出登录</button>
          </div>
        </details>
        <RouterLink v-if="!session.user" class="nav-login" to="/login"
          >登录</RouterLink
        ><button v-if="session.user" class="link-button muted" @click="logout">
          退出
        </button>
        <RouterLink class="subscribe-nav" to="/me/subscriptions">订阅周刊</RouterLink>
      </nav>
    </div>
  </header>
  <p v-if="error" class="alert container" role="alert">{{ error }}</p>
  <main
    id="content"
    ref="content"
    tabindex="-1"
    class="container"
    :class="{ 'admin-content': isEditor }"
  >
    <RouterView :key="route.meta.staff ? 'admin' : [session.user?.id, session.user?.is_member, session.user?.member_topic_id].join('-')" />
  </main>
  <footer v-if="!isEditor" class="site-footer container">
    <div>
      <strong class="footer-brand">闻小鹊</strong>
      <p>一周 AI，准点报。</p>
    </div>
    <div class="footer-note">
      <RouterLink to="/archive">周刊归档</RouterLink>
      <small>开源致谢 · <a href="https://github.com/Thysrael/Horizon" target="_blank" rel="noopener">Horizon ↗</a></small>
    </div>
  </footer>
</template>
