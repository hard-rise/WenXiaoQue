<script setup>
import { computed } from "vue";
import { mascotKey } from "../topic-mascots";

const props = defineProps({
  topic: [String, Object],
  size: { type: [Number, String], default: 32 },
  label: { type: String, default: "" },
});

const illustrated = new Set([
  "company",
  "math",
  "medicine",
  "computing",
  "education",
]);
const source = computed(() => {
  const key = mascotKey(props.topic);
  return illustrated.has(key)
    ? `/brand/mascots/expressions-20261127/${key}.png`
    : `/brand/mascots/${key}.svg?v=20261127-characters`;
});
</script>

<template>
  <img
    class="topic-mascot"
    :src="source"
    :width="size"
    :height="size"
    :alt="label"
    :aria-hidden="label ? undefined : true"
    decoding="async"
    draggable="false"
  />
</template>
