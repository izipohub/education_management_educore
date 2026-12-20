<script setup lang="ts">
import { ArrowDown, ArrowUp, X } from "@lucide/vue";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type Column, type Preview, type Reports, downloadUrl, getPreview, getReports, move, resetLayout, saveLayout } from "./returns";

/**
 * Returns and claims for outside bodies: the sponsor claim with each student's progress (NSFAF, NTA, bursaries), the
 * NQA and NTA returns. The columns follow the layouts these bodies are known to use; the office changes them once
 * the body's current template is confirmed.
 */
const toast = useToast();
const data = ref<Reports | null>(null);
const error = ref("");
const reportKey = ref("");
const year = ref("");
const sponsor = ref("");
const preview = ref<Preview | null>(null);
const loading = ref(false);
const previewError = ref("");

onMounted(async () => {
  try {
    data.value = await getReports();
    reportKey.value = data.value.reports[0]?.key ?? "";
    year.value = data.value.current_year ?? data.value.academic_years[0] ?? "";
    sponsor.value = data.value.sponsors[0]?.name ?? "";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});
const report = computed(() => data.value?.reports.find((r) => r.key === reportKey.value) ?? null);
const needsSponsor = computed(() => Boolean(report.value?.params.includes("sponsor")));
const ready = computed(() => Boolean(report.value && year.value && (!needsSponsor.value || sponsor.value)));

async function load() {
  preview.value = null;
  previewError.value = "";
  if (!ready.value || !report.value) return;
  loading.value = true;
  try {
    preview.value = await getPreview(report.value.key, year.value, needsSponsor.value ? sponsor.value : undefined);
  } catch (e) {
    previewError.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
watch([reportKey, year, sponsor], load);
const url = (format: "xlsx" | "csv") => (report.value ? downloadUrl(report.value.key, year.value, needsSponsor.value ? sponsor.value : undefined, format) : "#");

// the columns: which, in what order, under what heading
const editing = ref(false);
const draft = ref<Column[]>([]);
const adding = ref("");
const unused = computed(() => (report.value?.fields ?? []).filter((f) => !draft.value.some((c) => c.field === f.field)));
const busy = ref(false);
function edit() {
  draft.value = (report.value?.columns ?? []).map((c) => ({ ...c }));
  adding.value = "";
  editing.value = true;
}
function add() {
  const f = unused.value.find((u) => u.field === adding.value);
  if (f) draft.value = [...draft.value, { ...f }];
  adding.value = "";
}
async function keep(work: () => Promise<{ columns: Column[] }>) {
  if (!report.value) return;
  busy.value = true;
  try {
    report.value.columns = (await work()).columns;
    editing.value = false;
    toast.add({ severity: "success", summary: "Columns saved", life: 2500 });
    await load();
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="returns">
    <PageHeader title="Statutory returns" subtitle="Claims and returns for sponsors, the NQA and the NTA, as Excel or CSV" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="5" label="Loading" /></div>
    <template v-else>
      <EcPanel title="Make a return">
        <div class="choose">
          <label>
            <span>Return</span>
            <Select v-model="reportKey" :options="data.reports" option-label="title" option-value="key" aria-label="Return" fluid />
          </label>
          <label>
            <span>Academic year</span>
            <Select v-model="year" :options="data.academic_years" aria-label="Academic year" fluid />
          </label>
          <label v-if="needsSponsor">
            <span>Sponsor</span>
            <Select v-model="sponsor" :options="data.sponsors" option-label="sponsor_name" option-value="name" aria-label="Sponsor" fluid />
          </label>
        </div>
        <p v-if="report" class="ec-muted about">{{ report.about }}.</p>
        <Message severity="info" :closable="false" class="unconfirmed">
          The columns follow what this body is known to ask for. Check them against its current template before you
          submit, and change them under Columns.
        </Message>
        <template #footer>
          <EcButton label="Columns" variant="ghost" :disabled="!report" @click="edit" />
          <a class="download" :class="{ off: !preview?.total }" :href="url('csv')" download>CSV</a>
          <a class="download primary" :class="{ off: !preview?.total }" :href="url('xlsx')" download>Download Excel</a>
        </template>
      </EcPanel>

      <EcPanel title="What the file holds" :note="preview ? `${preview.total} ${preview.total === 1 ? 'row' : 'rows'}${preview.total > 50 ? ', the first 50 shown' : ''}` : undefined">
        <Message v-if="previewError" severity="error" :closable="false">{{ previewError }}</Message>
        <EcSkeleton v-else-if="loading" shape="lines" :rows="4" label="Loading" />
        <p v-else-if="preview && !preview.total" class="ec-muted">Nothing for this year{{ needsSponsor ? " and sponsor" : "" }}.</p>
        <div v-else-if="preview" class="scroll" data-no-export>
          <table class="ec-table">
            <thead>
              <tr><th v-for="c in preview.columns" :key="c.field" scope="col">{{ c.heading }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in preview.rows" :key="i"><td v-for="(v, j) in r" :key="j" class="ec-nowrap">{{ v ?? "" }}</td></tr>
            </tbody>
          </table>
        </div>
      </EcPanel>
    </template>

    <EcModal :open="editing" :title="`Columns: ${report?.title ?? ''}`" description="In the file's order. Rename a heading to match the body's template." @update:open="(v: boolean) => (editing = v)">
      <ol class="columns">
        <li v-for="(c, i) in draft" :key="c.field">
          <InputText v-model="c.heading" :aria-label="`Heading for ${c.field}`" size="small" fluid />
          <button type="button" :aria-label="`Move ${c.heading} up`" :disabled="i === 0" @click="draft = move(draft, i, -1)"><ArrowUp :size="15" /></button>
          <button type="button" :aria-label="`Move ${c.heading} down`" :disabled="i === draft.length - 1" @click="draft = move(draft, i, 1)"><ArrowDown :size="15" /></button>
          <button type="button" :aria-label="`Remove ${c.heading}`" :disabled="draft.length === 1" @click="draft = draft.filter((_, k) => k !== i)"><X :size="15" /></button>
        </li>
      </ol>
      <div v-if="unused.length" class="add">
        <Select v-model="adding" :options="unused" option-label="heading" option-value="field" placeholder="Add a column" aria-label="Add a column" size="small" fluid />
        <EcButton label="Add" size="sm" variant="ghost" :disabled="!adding" @click="add" />
      </div>
      <template #footer>
        <EcButton label="EduCore's columns" variant="ghost" :disabled="busy" @click="keep(() => resetLayout(report!.key))" />
        <EcButton label="Save" variant="primary" :loading="busy" @click="keep(() => saveLayout(report!.key, draft))" />
      </template>
    </EcModal>
  </section>
</template>

<style scoped>
.returns {
  display: grid;
  gap: 1rem;
  max-width: 64rem;
}

.choose {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
  gap: 0.75rem;
}

.choose label {
  display: grid;
  gap: 0.25rem;
  font-size: 0.8125rem;
}

.about {
  margin: 0.75rem 0 0;
  font-size: 0.875rem;
}

.unconfirmed {
  margin-top: 0.75rem;
}

.download {
  padding: 0.45rem 0.9rem;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm, 0.5rem);
  color: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  text-decoration: none;
}

.download.primary {
  border-color: var(--ec-accent);
  background: var(--ec-accent);
  color: #fff;
}

.download.off {
  pointer-events: none;
  opacity: 0.5;
}

.scroll {
  overflow-x: auto;
}

.columns {
  display: grid;
  gap: 0.4rem;
  margin: 0 0 0.75rem;
  padding: 0;
  list-style: none;
}

.columns li {
  display: flex;
  gap: 0.3rem;
  align-items: center;
}

.columns button {
  flex: none;
  padding: 0.3rem;
  border: 0;
  background: none;
  color: var(--ec-muted);
  cursor: pointer;
}

.columns button:disabled {
  opacity: 0.35;
  cursor: default;
}

.add {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
</style>
