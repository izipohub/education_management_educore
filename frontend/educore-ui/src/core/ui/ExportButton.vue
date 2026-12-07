<script setup lang="ts">
import { FileSpreadsheet } from "@lucide/vue";
import { useToast } from "primevue/usetoast";
import { onBeforeUnmount, onMounted, ref } from "vue";
import { collectTables, downloadXlsx } from "@/core/export/tables";

/**
 * "Export to Excel" for the page it heads: shown only while the page has a table, it downloads every table on
 * it as it is shown (filtered, in scope), a sheet each.
 */
const props = defineProps<{ title: string }>();
const toast = useToast();
const anchor = ref<HTMLElement | null>(null);
const has = ref(false);
const busy = ref(false);
let observer: MutationObserver | null = null;
let pending = 0;

const root = () => (anchor.value?.closest("main") as HTMLElement | null) ?? document.body;
function check() {
  has.value = Boolean(root().querySelector("table"));
}
onMounted(() => {
  check();
  observer = new MutationObserver(() => {
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(check);
  });
  observer.observe(root(), { childList: true, subtree: true });
});
onBeforeUnmount(() => {
  observer?.disconnect();
  cancelAnimationFrame(pending);
});

async function run() {
  const sheets = collectTables(root(), props.title);
  if (!sheets.length) return;
  busy.value = true;
  try {
    await downloadXlsx(props.title, sheets);
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <span ref="anchor" class="export">
    <button v-if="has" type="button" class="export-button" :disabled="busy" title="Export to Excel" @click="run">
      <FileSpreadsheet :size="16" aria-hidden="true" />
      <span>{{ busy ? "Exporting…" : "Export to Excel" }}</span>
    </button>
  </span>
</template>

<style scoped>
.export {
  display: contents;
}

.export-button {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 2.25rem;
  padding: 0 0.75rem;
  border: 1px solid var(--ec-border);
  border-radius: 8px;
  background: var(--ec-surface);
  color: var(--ec-text);
  font: inherit;
  font-size: 0.875rem;
  cursor: pointer;
}

.export-button:hover:not(:disabled) {
  border-color: var(--ec-text-muted, var(--ec-muted));
}

.export-button:disabled {
  opacity: 0.6;
  cursor: progress;
}
</style>
