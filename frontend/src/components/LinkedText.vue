<script setup>
import { computed } from "vue";
import { linkifyText } from "../text-links";
const props = defineProps({ text: { type: String, default: "" } });
const parts = computed(() => linkifyText(props.text));
</script>
<template>
  <template v-for="(part, index) in parts" :key="index">
    <a
      v-if="part.href"
      :href="part.href"
      class="article-link"
      target="_blank"
      rel="noopener noreferrer"
      :title="part.text + '（在新标签页打开）'"
      >{{ part.text }}</a
    >
    <template v-else>{{ part.text }}</template>
  </template>
</template>
