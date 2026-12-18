<script setup lang="ts">
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import { type HistoryResult, importHistory, parseHistory } from "./recognition";

/**
 * Results from before the university used EduCore, pasted from a spreadsheet (a heading row, then one result a row)
 * and loaded with the reference of the records they come from. They load all together or not at all: any row that
 * cannot be loaded is listed with why, and nothing is loaded until every row is right.
 */
const toast = useToast();
const text = ref("");
const reference = ref("");
const busy = ref(false);
const outcome = ref<HistoryResult | null>(null);
const parsed = computed(() => parseHistory(text.value));
const ready = computed(() => parsed.value.rows.length > 0 && !parsed.value.missing.length && Boolean(reference.value.trim()));

async function load() {
  busy.value = true;
  outcome.value = null;
  try {
    outcome.value = await importHistory(parsed.value.rows, reference.value.trim());
    if (outcome.value.loaded) {
      toast.add({ severity: "success", summary: `${outcome.value.loaded} results loaded for ${outcome.value.students} students`, life: 4000 });
      text.value = "";
    }
  } catch (e) {
    toast.add({ severity: "error", summary: "Not loaded", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel title="Earlier results" note="Results from before EduCore, which count as the university's own">
    <div class="form">
      <EcField
        label="Results"
        for="hist-rows"
        hint="Paste from a spreadsheet with a heading row: student, course, academic_year, then final_mark, grade or result. The grade and result are worked out from the mark when left out"
      >
        <Textarea id="hist-rows" v-model="text" rows="6" auto-resize fluid class="mono" />
      </EcField>
      <EcField label="Records they come from" for="hist-ref" hint="E.g. Old student system export, 05-01-2027">
        <InputText id="hist-ref" v-model="reference" fluid />
      </EcField>
      <Message v-if="parsed.missing.length" severity="warn" :closable="false">The heading row needs: {{ parsed.missing.join(", ") }}</Message>
      <Message v-if="outcome && outcome.problems.length" severity="error" :closable="false">
        Nothing loaded. Fix these rows and paste again:
        <ul class="problems">
          <li v-for="p in outcome.problems.slice(0, 50)" :key="p.row">Row {{ p.row }}<template v-if="p.student"> ({{ p.student }}, {{ p.course }})</template>: {{ p.problem }}</li>
        </ul>
        <span v-if="outcome.problems.length > 50">and {{ outcome.problems.length - 50 }} more</span>
      </Message>
      <div class="actions">
        <span class="ec-muted">{{ parsed.rows.length ? `${parsed.rows.length} rows` : "" }}</span>
        <EcButton label="Load" variant="primary" :loading="busy" :disabled="!ready" @click="load" />
      </div>
    </div>
  </EcPanel>
</template>

<style scoped>
.form {
  display: grid;
  gap: 0.85rem;
}

.mono :deep(textarea),
.mono {
  font-family: ui-monospace, monospace;
  font-size: 0.8rem;
}

.problems {
  margin: 0.4rem 0;
  padding-left: 1.1rem;
}

.actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.75rem;
}
</style>
