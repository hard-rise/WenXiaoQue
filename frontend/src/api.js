import { reactive } from "vue";

export const session = reactive({ user: null, ready: false });
let csrf = "";
const fieldNames = {
  email: "邮箱",
  password: "密码",
  token: "确认链接",
  non_field_errors: "",
  captcha_answer: "验证码",
  challenge_id: "验证码",
};
function messageOf(value) {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(messageOf).join("；");
  if (value && typeof value === "object")
    return Object.entries(value)
      .map(
        ([key, val]) =>
          `${(fieldNames[key] ?? key) ? (fieldNames[key] ?? key) + "：" : ""}${messageOf(val)}`,
      )
      .join("；");
  return "请求未完成，请稍后重试。";
}
export async function api(path, options = {}) {
  const method = options.method || "GET";
  if (method !== "GET" && !csrf) csrf = (await api("/auth/csrf/")).csrfToken;
  let response;
  try {
    response = await fetch("/api/v1" + path, {
      credentials: "same-origin",
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(method !== "GET" ? { "X-CSRFToken": csrf } : {}),
        ...options.headers,
      },
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("暂时无法连接服务，请确认后端已启动。");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const e = new Error(
      messageOf(data.error?.details || data.detail || "请求失败"),
    );
    e.status = response.status;
    e.code = data.error?.code;
    e.retryAfter = Number(
      data.error?.retry_after || response.headers.get("Retry-After") || 0,
    );
    throw e;
  }
  if (path === "/auth/login/" || path === "/auth/logout/") csrf = "";
  return data;
}
export async function loadSession() {
  try {
    session.user = await api("/auth/me/");
  } catch (e) {
    if (e.status !== 401 && e.status !== 403) throw e;
    session.user = null;
  } finally {
    session.ready = true;
  }
}
export async function allPages(path) {
  const rows = [];
  let page = 1;
  while (true) {
    const data = await api(
      path + (path.includes("?") ? "&" : "?") + "page=" + page++,
    );
    rows.push(...(data.results || data));
    if (!data.next) return rows;
  }
}
export const date = (value) =>
  value
    ? new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai",
        dateStyle: "medium",
      }).format(new Date(value))
    : "未记录";
export const safeUrl = (value) => {
  try {
    const u = new URL(value);
    return ["https:", "http:"].includes(u.protocol) ? u.href : "#";
  } catch {
    return "#";
  }
};
export const labels = {
  queued: "排队中",
  running: "处理中",
  succeeded: "已完成",
  partial: "部分完成",
  failed: "失败",
  interrupted: "已中断",
  budget_stopped: "额度停止",
  draft: "待审核",
  empty: "内容不足",
  published: "已发布",
  full: "已获取正文",
  summary: "源内摘要",
  extract_failed: "正文获取失败，保留摘要",
  title_only: "仅标题",
  sent: "邮件服务器已接收",
  simulated: "本地邮件预览",
  pending: "待投递",
  sending: "投递中",
  unknown: "待核查",
  skipped: "已跳过",
  collect: "采集",
  analyze: "AI 分析",
  generate: "生成草稿",
  deliver: "邮件分发",
};
