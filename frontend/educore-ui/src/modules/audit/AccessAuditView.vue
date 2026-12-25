<script setup lang="ts">
import { Search } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { computed, ref, watch } from "vue";
import { addDaysIso, formatDate, todayIso } from "@/core/format";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type AuditEvent, accessAuditCsvUrl, getAccessAudit } from "./api";

/** The access audit: roles and positions given and taken away, the approval matrix, ICT's View as sessions, and
 * marks changed after a lecturer submitted them. A change someone made to their own login comes first. Read only. */
type Tab = "own" | "Roles" | "Scope" | "Approvals" | "View as" | "Student records" | "Marks" | "all";
const tab = ref<Tab>("all");
const search = ref("");
const showSetup = ref(false);
const PERIODS = [
  { label: "Last 30 days", days: 30 },
  { label: "Last 90 days", days: 90 },
  { label: "Last 12 months", days: 365 },
];
const days = ref(90);
const rows = ref<AuditEvent[]>([]);
/** a source read to its limit: some changes are not shown */
const cut = ref(false);
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const since = addDaysIso(todayIso(), -days.value);
    const out = await getAccessAudit(since);
    rows.value = out.rows;
    cut.value = out.cut;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
watch(days, load, { immediate: true });

const matching = computed(() => {
  const q = search.value.trim().toLowerCase();
  return rows.value.filter(
    (r) => (showSetup.value || !r.setup) && (!q || `${r.by_name} ${r.whom_name ?? ""} ${r.what} ${r.detail ?? ""}`.toLowerCase().includes(q)),
  );
});
const inTab = (r: AuditEvent, t: Tab) => (t === "all" ? true : t === "own" ? r.own : r.kind === t);
const tabs = computed(() => [
  { label: "All", value: "all" as Tab, count: matching.value.length },
  { label: "Own login", value: "own" as Tab, count: matching.value.filter((r) => r.own).length },
  { label: "Roles", value: "Roles" as Tab, count: matching.value.filter((r) => inTab(r, "Roles")).length },
  { label: "Campus and faculty", value: "Scope" as Tab, count: matching.value.filter((r) => inTab(r, "Scope")).length },
  { label: "Approvals", value: "Approvals" as Tab, count: matching.value.filter((r) => inTab(r, "Approvals")).length },
  { label: "View as", value: "View as" as Tab, count: matching.value.filter((r) => inTab(r, "View as")).length },
  { label: "Student records", value: "Student records" as Tab, count: matching.value.filter((r) => inTab(r, "Student records")).length },
  { label: "Marks after submission", value: "Marks" as Tab, count: matching.value.filter((r) => inTab(r, "Marks")).length },
]);
const shown = computed(() => matching.value.filter((r) => inTab(r, tab.value)).map((r, i) => ({ ...r, key: `${r.at}-${i}` })) as unknown as Record<string, unknown>[]);
const row = (r: Record<string, unknown>) => r as unknown as AuditEvent;
const time = (at: string) => at.slice(11, 16);
const columns: Column[] = [
  { key: "at", label: "When" },
  { key: "by_name", label: "By" },
  { key: "what", label: "Change" },
  { key: "whom_name", label: "Whose login", wide: true },
];
</script>

<template>
  <section class="list-page">
    <PageHeader title="Access audit" subtitle="Who changed who may do what, ICT viewing as someone, who opened which student's record, and marks changed after submission">
      <EcTabs v-model="tab" :tabs="tabs" label="Changes" class="tabs" />
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <Message v-if="cut" severity="warn" :closable="false">Some changes in this period are not shown: choose a shorter period to see them all.</Message>
    <DataTable :columns="columns" :rows="shown" row-key="key" :loading="loading" noun="changes" :empty-title="tab === 'own' ? 'Nobody changed their own access' : 'No change in this period'">
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Person, student, module, role or approval" aria-label="Search changes" fluid size="small" />
        </IconField>
        <Select v-model="days" :options="PERIODS" option-label="label" option-value="days" size="small" aria-label="Period" class="filter" />
        <label class="setup"><Checkbox v-model="showSetup" binary input-id="show-setup" /> <span>System set-up</span></label>
        <a class="csv" :href="accessAuditCsvUrl(addDaysIso(todayIso(), -days))" title="The whole period as CSV, ending with a SHA-256 to check a copy against">Download CSV</a>
      </template>
      <template #cell-at="{ row: r }">
        <span class="ec-nowrap">{{ formatDate(row(r).at.slice(0, 10)) }}</span>
        <span class="sub">{{ time(row(r).at) }}</span>
      </template>
      <template #cell-what="{ row: r }">
        <span class="who">{{ row(r).what }} <span v-if="row(r).own" class="own">Own login</span></span>
        <span v-if="row(r).detail" class="sub">{{ row(r).detail }}</span>
      </template>
      <template #cell-whom_name="{ row: r }">{{ row(r).whom_name ?? "" }}</template>
    </DataTable>
  </section>
</template>

<style scoped>
.csv {
  font-size: 0.8125rem;
  color: var(--ec-accent);
  white-space: nowrap;
}

.list-page {
  display: grid;
  gap: 1rem;
}
.tabs {
  flex: 1;
}
.search {
  flex: 1;
  max-width: 22rem;
}
.setup {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.8125rem;
  color: var(--ec-muted);
}
.who {
  display: block;
}
.sub {
  display: block;
  margin-top: 0.1rem;
  color: var(--ec-muted);
  font-size: 0.75rem;
  font-weight: 400;
}
.own {
  margin-left: 0.35rem;
  padding: 0.05rem 0.4rem;
  border-radius: 999px;
  background: color-mix(in srgb, var(--ec-danger) 12%, var(--ec-surface));
  color: var(--ec-danger);
  font-size: 0.6875rem;
  font-weight: 600;
}
</style>
