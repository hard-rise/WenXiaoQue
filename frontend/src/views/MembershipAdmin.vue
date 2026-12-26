<script setup>
import { ref, onMounted } from "vue";
import { api } from "../api";
import "./membership.css";
const rows = ref([]),
  busy = ref(false),
  message = ref("");
async function update(row, action) {
  if (busy.value) return;
  if (
    row &&
    !window.confirm(
      (action === "approve" ? "确认增加一个月会员资格？" : "确认驳回申请？") +
        " " +
        row.email +
        " · " +
        (row.topic || "全部栏目"),
    )
  )
    return;
  busy.value = true;
  message.value = "";
  try {
    if (row) {
      await api("/admin/memberships/" + row.id + "/", {
        method: "POST",
        body: { action },
      });
      message.value =
        action === "approve" ? "已增加一个月会员资格。" : "申请已驳回。";
    }
    rows.value = await api("/admin/memberships/");
  } catch (e) {
    message.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(() => update());
</script>
<template>
  <section class="member-page">
    <small>编辑台　 /　 月会员</small>
    <div class="member-line">
      <h1>会员审核</h1>
      <button class="button secondary" :disabled="busy" @click="update()">
        刷新
      </button>
    </div>
    <p>
      每次通过增加一个月。有效会员从原到期日顺延。每次显示最早的 100
      份待审申请。
    </p>
    <p role="status">{{ message }}</p>
    <p v-if="!busy && !rows.length && !message">暂无待审核申请</p>
    <article v-for="r in rows" :key="r.id">
      <h2>{{ r.email }}</h2>
      <strong>{{
        r.topic ? r.topic + " · 单栏 4.9 元/月" : "全栏 9.9 元/月"
      }}</strong>
      <p>
        申请时间　{{
          new Date(r.created_at).toLocaleString("zh-CN")
        }}　原到期时间　{{
          r.member_until
            ? new Date(r.member_until).toLocaleString("zh-CN")
            : "尚未开通"
        }}
      </p>
      <button
        class="button"
        :disabled="busy || r.self"
        @click="update(r, 'approve')"
      >
        {{ r.self ? "需其他管理员确认" : "通过申请" }}
      </button>
      <button
        class="button secondary"
        :disabled="busy"
        @click="update(r, 'reject')"
      >
        驳回
      </button>
    </article>
  </section>
</template>
