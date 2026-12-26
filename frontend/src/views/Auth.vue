<script setup>
import { computed, ref, watch, onBeforeUnmount } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, session } from "../api";
import { authRequest } from "../auth-flow";
const route = useRoute(),
  router = useRouter(),
  email = ref(""),
  password = ref(""),
  error = ref(""),
  notice = ref(""),
  busy = ref(false),
  done = ref(false);
const challenge = ref(null),
  answer = ref(""),
  captchaRequired = ref(false),
  resendMode = ref(false),
  cooldown = ref(0);
let countdown;
const captchaPurpose = computed(() =>
  resendMode.value
    ? "resend"
    : mode.value === "register"
      ? "register"
      : mode.value === "forgot-password"
        ? "password-reset"
        : "login",
);
const needsCaptcha = computed(
  () =>
    resendMode.value ||
    ["register", "forgot-password"].includes(mode.value) ||
    (mode.value === "login" && captchaRequired.value),
);
async function refreshCaptcha() {
  answer.value = "";
  try {
    challenge.value = await api(
      "/auth/captcha/?purpose=" + captchaPurpose.value,
    );
  } catch (e) {
    challenge.value = null;
    error.value = e.message;
    if (e.retryAfter) startCountdown(e.retryAfter);
  }
}
function startCountdown(seconds) {
  clearInterval(countdown);
  cooldown.value = seconds;
  countdown = setInterval(() => {
    if (cooldown.value > 0) cooldown.value--;
    else clearInterval(countdown);
  }, 1000);
}
async function prepareResend() {
  resendMode.value = true;
  error.value = "";
  notice.value = "请完成验证码后重新发送验证邮件。";
  await refreshCaptcha();
}
onBeforeUnmount(() => clearInterval(countdown));
const mode = computed(() => route.path.slice(1)),
  token = computed(
    () => new URLSearchParams(route.hash.slice(1)).get("token") || "",
  );
const title = computed(
  () =>
    ({
      login: "欢迎回来",
      register: "给好奇心，订一份周刊",
      "forgot-password": "找回你的账号",
      "verify-email": "确认你的邮箱",
      "reset-password": "设置新密码",
      unsubscribe: "确认退订",
    })[mode.value],
);
const needsEmail = computed(() =>
    ["login", "register", "forgot-password"].includes(mode.value),
  ),
  needsPassword = computed(
    () =>
      !resendMode.value &&
      ["login", "register", "reset-password"].includes(mode.value),
  );
watch(
  [mode, token],
  () => {
    clearInterval(countdown);
    cooldown.value = 0;
    error.value = "";
    notice.value = "";
    password.value = "";
    done.value = false;
    resendMode.value = false;
    captchaRequired.value = false;
    challenge.value = null;
    answer.value = "";
    if (needsCaptcha.value) refreshCaptcha();
  },
  { immediate: true },
);
async function submit(action = resendMode.value ? "resend" : mode.value) {
  if (busy.value || cooldown.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    if (
      ["verify-email", "reset-password", "unsubscribe"].includes(action) &&
      !token.value
    )
      throw new Error("链接缺少确认信息，请重新打开邮件中的完整链接。");
    const request = authRequest(action, {
      email: email.value,
      password: password.value,
      token: token.value,
    });
    if (needsCaptcha.value) {
      if (!challenge.value || !answer.value.trim())
        throw new Error("请填写图形验证码。");
      request.body.challenge_id = challenge.value.challenge_id;
      request.body.captcha_answer = answer.value.trim();
    }
    const result = await api(request.path, {
      method: "POST",
      body: request.body,
    });
    if (action === "login") {
      session.user = result;
      const next = route.query.next;
      await router.push(
        typeof next === "string" &&
          next.startsWith("/") &&
          !next.startsWith("//")
          ? next
          : "/me",
      );
    } else {
      notice.value =
        action === "verify-email"
          ? "邮箱验证成功。现在可以登录并选择订阅主题。"
          : result.detail;
      done.value = ["verify-email", "reset-password", "unsubscribe"].includes(
        action,
      );
      password.value = "";
      if (["register", "resend", "forgot-password"].includes(action))
        startCountdown(60);
    }
  } catch (e) {
    error.value = e.message;
    if (e.code === "captcha_required") captchaRequired.value = true;
    if (e.retryAfter) startCountdown(e.retryAfter);
  } finally {
    busy.value = false;
    if (needsCaptcha.value) refreshCaptcha();
  }
}
</script>
<template>
  <section class="auth-layout">
    <div class="auth-intro">
      <img
        src="/brand/wordmark.svg"
        width="240"
        alt="闻小鹊，一周 AI，准点报"
      />
      <p>选好关注的主题，<br />让值得读的消息，按期来到邮箱。</p>
    </div>
    <div class="auth-card">
      <p class="eyebrow">
        {{ mode === "verify-email" ? "邮箱验证" : "你的阅读账户" }}
      </p>
      <h1>{{ done && mode === "verify-email" ? "邮箱已确认" : title }}</h1>
      <p v-if="!done" class="muted">
        {{
          mode === "login"
            ? "使用已验证的邮箱登录。"
            : mode === "register"
              ? "注册后需验证邮箱；密码至少 10 位，避免常见或纯数字密码。"
              : mode === "unsubscribe"
                ? "确认后将停止该主题的周刊邮件，其他主题不受影响。"
                : mode === "verify-email"
                  ? "点击下方按钮，确认这是你的邮箱。验证后即可登录订阅。"
                  : mode === "reset-password"
                    ? "设置新的本站登录密码，至少 10 位。"
                    : "输入注册邮箱，我们会发送密码重置链接。"
        }}
      </p>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <form v-if="!done" @submit.prevent="submit()" :aria-busy="busy">
        <label v-if="needsEmail"
          >邮箱地址<input
            v-model.trim="email"
            type="email"
            required
            autocomplete="email"
            placeholder="you@example.com" /></label
        ><label v-if="needsPassword"
          >{{ mode === "reset-password" ? "新密码" : "密码"
          }}<input
            v-model="password"
            type="password"
            required
            :minlength="mode === 'login' ? 1 : 10"
            maxlength="128"
            :autocomplete="
              mode === 'login' ? 'current-password' : 'new-password'
            "
        /></label>
        <div v-if="needsCaptcha" class="captcha-field">
          <label
            >图形验证码<input
              v-model.trim="answer"
              autocomplete="off"
              maxlength="20"
              required
              placeholder="输入图中的5位字符"
          /></label>
          <div class="captcha-image-row">
            <img
              v-if="challenge"
              :src="challenge.image"
              alt="五位图形验证码，请输入图片中的字符"
              width="220"
              height="72"
            /><button
              type="button"
              class="link-button"
              :disabled="busy || cooldown > 0"
              @click="refreshCaptcha"
            >
              换一张
            </button>
          </div>
        </div>
        <p v-if="cooldown" class="muted" role="status">
          请在 {{ cooldown }} 秒后重试。
        </p>
        <button class="button full" :disabled="busy || cooldown > 0">
          {{
            busy
              ? "正在处理…"
              : resendMode
                ? "发送验证邮件"
                : mode === "login"
                  ? "登录"
                  : mode === "register"
                    ? "注册并验证邮箱"
                    : mode === "forgot-password"
                      ? "发送重置链接"
                      : mode === "unsubscribe"
                        ? "确认退订"
                        : mode === "verify-email"
                          ? "确认我的邮箱"
                          : "保存新密码"
          }}
        </button>
      </form>
      <RouterLink
        v-if="done && mode !== 'unsubscribe'"
        class="button full"
        to="/login"
        >前往登录</RouterLink
      >
      <RouterLink v-else-if="done" class="button full" to="/archive"
        >继续阅读周刊</RouterLink
      >
      <div class="auth-links">
        <RouterLink v-if="mode === 'login'" to="/register">创建账号</RouterLink
        ><RouterLink v-if="mode === 'login'" to="/forgot-password"
          >忘记密码</RouterLink
        ><RouterLink v-if="mode !== 'login' && !done" to="/login"
          >返回登录</RouterLink
        ><button
          v-if="mode === 'login' || mode === 'register'"
          class="link-button"
          :disabled="busy || !email || cooldown > 0"
          @click="prepareResend"
        >
          重发验证邮件
        </button>
      </div>
    </div>
  </section>
</template>
