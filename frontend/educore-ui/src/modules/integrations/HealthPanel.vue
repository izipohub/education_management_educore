<script setup lang="ts">
import Message from "primevue/message";
import { onMounted, ref } from "vue";
import { get } from "@/core/api/client";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";

/** How EduCore is running (educore.access.health): each check ok, warn or fail, with what to do when it is not ok */
interface Check {
  key: string;
  label: string;
  status: "ok" | "warn" | "fail";
  value: string;
  advice: string | null;
}
interface Report {
  status: "ok" | "warn" | "fail";
  checks: Check[];
  versions: Record<string, string>;
  checked_on: string;
}
const data = ref<Report | null>(null);
const error = ref("");
const busy = ref(false);
const WORDS = { ok: "All well", warn: "Needs a look", fail: "Needs attention now" };

async function load() {
  busy.value = true;
  error.value = "";
  try {
    data.value = await get<Report>("educore.api.v1.health.report");
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}
onMounted(load);
</script>

<template>
  <EcPanel title="System health" :note="data ? WORDS[data.status] : ''">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!data" shape="lines" :rows="5" label="Checking" />
    <template v-else>
      <ul class="checks">
        <li v-for="c in data.checks" :key="c.key" :class="c.status">
          <span class="dot" aria-hidden="true" />
          <span class="label">{{ c.label }}</span>
          <span class="value">{{ c.value }}</span>
          <span v-if="c.advice" class="advice">{{ c.advice }}</span>
        </li>
      </ul>
      <p class="ec-muted versions">{{ Object.entries(data.versions).map(([app, v]) => `${app} ${v}`).join(" · ") }}</p>
    </template>
    <template #footer>
      <EcButton label="Check again" variant="ghost" :loading="busy" @click="load" />
    </template>
  </EcPanel>
</template>

<style scoped>
.checks {
  display: grid;
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
.checks li {
  display: grid;
  grid-template-columns: 0.75rem 10rem 1fr;
  gap: 0.25rem 0.6rem;
  align-items: baseline;
  font-size: 0.875rem;
}
.dot {
  width: 0.55rem;
  height: 0.55rem;
  border-radius: 999px;
  background: var(--ec-success);
}
.warn .dot {
  background: var(--ec-warn);
}
.fail .dot {
  background: var(--ec-danger);
}
.label {
  font-weight: 600;
}
.advice {
  grid-column: 3;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}
.versions {
  margin: 0.75rem 0 0;
  font-size: 0.75rem;
}
@media (max-width: 640px) {
  .checks li {
    grid-template-columns: 0.75rem 1fr;
  }
  .value,
  .advice {
    grid-column: 2;
  }
}
</style>
