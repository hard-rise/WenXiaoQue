<script setup>
defineProps({ kind: { type: String, default: "view" } });
</script>
<template>
  <svg
    class="magpie-icon"
    viewBox="0 0 32 32"
    fill="none"
    aria-hidden="true"
    focusable="false"
  >
    <path
      d="M5 22c-1-3-1-6 0-9C7 7 13 5 18 8c3 2 4 5 4 8l4 3-5 1c-3 5-10 7-16 2Z"
      fill="#252522"
    />
    <path d="M8 18c2 2 6 2 9-1 1 5-4 8-9 5Z" fill="#fff" />
    <circle cx="17" cy="12.5" r="2.8" fill="#fff" />
    <circle cx="17.5" cy="12.5" r="1.35" fill="#252522" />
    <template v-if="kind === 'view'">
      <path
        d="m24 6 2-2m0 7h3M19 4V2"
        stroke="#b74734"
        stroke-width="2"
        stroke-linecap="round"
      />
      <path d="m5 22-3 4 6-2" fill="#252522" />
    </template>
    <template v-else>
      <path d="M23 17h7v13l-3.5-2.7L23 30Z" fill="#b74734" />
      <path
        d="M25 20h3"
        stroke="#fff"
        stroke-width="1.5"
        stroke-linecap="round"
      />
    </template>
  </svg>
</template>
