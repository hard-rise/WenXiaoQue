<script setup>
import MagpieIcon from "./MagpieIcon.vue";
defineProps({
  views: { type: Number, default: 0 },
  favorites: { type: Number, default: 0 },
});
const number = (value) =>
  Math.max(0, Number(value) || 0).toLocaleString("zh-CN");
</script>
<template>
  <span class="engagement-stats" aria-label="本站阅读与收藏">
    <span
      class="engagement-stat"
      title="有效浏览累计：阅读卡片可见并停留2秒，同一浏览器或账号每天最多计一次；不含管理预览。"
    >
      <MagpieIcon kind="view" /><span
        ><b>{{ number(views) }}</b> 次浏览</span
      >
    </span>
    <span
      class="engagement-stat"
      title="本站实际收藏人数，每个账号每条最多一次。"
    >
      <MagpieIcon kind="favorite" /><span
        ><b>{{ number(favorites) }}</b> 人收藏</span
      >
    </span>
  </span>
</template>
