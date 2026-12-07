<script setup lang="ts">
import { MonitorDown } from "@lucide/vue";
import { install, installable, standalone } from "./install";

/** "Install app" in the top bar, while the browser offers it and EduCore is not already open as an app */
const isApp = standalone();
</script>

<template>
  <button v-if="installable && !isApp" type="button" class="install" title="Install EduCore on this device" @click="install">
    <MonitorDown :size="18" aria-hidden="true" />
    <span class="label">Install app</span>
  </button>
</template>

<style scoped>
.install {
  display: inline-flex;
  gap: 0.4rem;
  align-items: center;
  height: 2.25rem;
  padding: 0 0.75rem;
  border: 1px solid var(--ec-second-line);
  border-radius: 999px;
  background: transparent;
  color: inherit;
  font-size: 0.8125rem;
  cursor: pointer;
}

.install:hover,
.install:focus-visible {
  background: rgb(255 255 255 / 0.1);
}

@media (max-width: 767px) {
  .label {
    display: none;
  }
}
</style>
