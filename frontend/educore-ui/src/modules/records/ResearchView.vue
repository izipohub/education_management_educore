<script setup lang="ts">
import { Plus, Search } from "@lucide/vue";
import AutoComplete from "primevue/autocomplete";
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { formatDate, toIsoDate } from "@/core/format";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type CandidatureRow,
  type CandidatureStatus,
  type ResearchRules,
  findResearchStudents,
  listCandidatures,
  researchLecturers,
  saveResearchRules,
  startCandidature,
} from "./research";

/**
 * Postgraduate research candidatures of the campus (every campus for the Registrar; a lecturer's own candidates), by
 * where they stand, with the progress reports due. A row opens the candidature. The office starts one; the Registrar
 * sets the rules.
 */
type Tab = "research" | "examination" | "finishing" | "closed";
const TABS: Tab[] = ["research", "examination", "finishing", "closed"];
const GROUPS: Record<Tab, CandidatureStatus[]> = {
  research: ["Proposal", "In progress"],
  examination: ["Submitted", "Under examination"],
  finishing: ["Corrections", "Final copy due"],
  closed: ["Completed", "Withdrawn", "Not passed"],
};
const route = useRoute();
const router = useRouter();
const toast = useToast();
const tab = ref<Tab>(TABS.includes(route.query.tab as Tab) ? (route.query.tab as Tab) : "research");
const rows = ref<CandidatureRow[]>([]);
const rules = ref<ResearchRules | null>(null);
const canKeep = ref(false);
const canSetRules = ref(false);
const search = ref("");
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  try {
    const page = await listCandidatures();
    rows.value = page.rows;
    rules.value = page.rules;
    canKeep.value = page.can_keep;
    canSetRules.value = page.can_set_rules;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(load);
watch(tab, (t) => void router.replace({ query: t === "research" ? {} : { tab: t } }));

const matching = computed(() => {
  const q = search.value.trim().toLowerCase();
  return rows.value.filter((r) => !q || `${r.student_name} ${r.student} ${r.title} ${r.supervisor ?? ""}`.toLowerCase().includes(q));
});
const count = (t: Tab) => matching.value.filter((r) => GROUPS[t].includes(r.status)).length;
const tabs = computed(() => [
  { label: "Research", value: "research" as Tab, count: count("research") },
  { label: "Examination", value: "examination" as Tab, count: count("examination") },
  { label: "Corrections and final copy", value: "finishing" as Tab, count: count("finishing") },
  { label: "Closed", value: "closed" as Tab },
]);
const overdue = computed(() => rows.value.filter((r) => r.report_overdue).length);
const shown = computed(() => matching.value.filter((r) => GROUPS[tab.value].includes(r.status)) as unknown as Record<string, unknown>[]);
const row = (r: Record<string, unknown>) => r as unknown as CandidatureRow;
const columns = computed<Column[]>(() => [
  { key: "student_name", label: "Candidate" },
  { key: "title", label: "Research", wide: true },
  { key: "supervisor", label: "Main supervisor", wide: true },
  { key: "due", label: tab.value === "finishing" ? "Corrections due" : "Next report" },
  { key: "status", label: "Status" },
]);

// a new candidature (the office)
const starting = reactive({
  open: false,
  student: null as { name: string; student_name: string; program: string; label: string } | null,
  title: "",
  on: new Date() as Date | null,
  main: null as string | null,
  co: [] as string[],
});
const suggestions = ref<{ name: string; student_name: string; program: string; label: string }[]>([]);
const lecturers = ref<{ name: string; instructor_name: string }[]>([]);
async function searchStudents(event: { query: string }) {
  const found = await findResearchStudents(event.query).catch(() => []);
  suggestions.value = found.map((s) => ({ ...s, label: `${s.student_name} · ${s.name} · ${s.program}` }));
}
async function openStart() {
  Object.assign(starting, { open: true, student: null, title: "", on: new Date(), main: null, co: [] });
  if (!lecturers.value.length) lecturers.value = await researchLecturers().catch(() => []);
}
const coOptions = computed(() => lecturers.value.filter((l) => l.name !== starting.main));
const startReady = computed(() => Boolean(starting.student && typeof starting.student === "object" && starting.title.trim() && starting.main && starting.on));
const busy = ref(false);
async function confirmStart() {
  busy.value = true;
  try {
    const c = await startCandidature(
      starting.student!.name,
      starting.title.trim(),
      [{ instructor: starting.main!, role: "Main supervisor" }, ...starting.co.filter((n) => n !== starting.main).map((n) => ({ instructor: n, role: "Co-supervisor" as const }))],
      toIsoDate(starting.on!),
    );
    starting.open = false;
    await router.push({ name: "research-candidature", params: { name: c.name } });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not started", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}

// the rules (the Registrar)
const editing = ref(false);
const form = reactive<ResearchRules>({
  min_supervisors: 1,
  report_months: 6,
  unsatisfactory_limit: 2,
  ethics_before_submission: 1,
  notice_days: 60,
  examiners_masters: 2,
  examiners_doctoral: 3,
  external_examiners: 1,
  minor_corrections_days: 90,
  major_corrections_days: 180,
});
const ethicsFirst = computed({
  get: () => Boolean(form.ethics_before_submission),
  set: (v: boolean) => (form.ethics_before_submission = v ? 1 : 0),
});
function openRules() {
  if (rules.value) Object.assign(form, rules.value);
  editing.value = true;
}
async function saveRules() {
  try {
    rules.value = await saveResearchRules({ ...form });
    editing.value = false;
    toast.add({ severity: "success", summary: "Saved", life: 2000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  }
}
const NUMBERS: { key: keyof ResearchRules; label: string; hint?: string }[] = [
  { key: "min_supervisors", label: "Supervisors at least", hint: "One of them the main supervisor" },
  { key: "report_months", label: "Progress report every (months)", hint: "0: no regular reports" },
  { key: "unsatisfactory_limit", label: "Unsatisfactory reports before review", hint: "In a row; 0: never" },
  { key: "notice_days", label: "Notice before submitting (days)", hint: "0: no notice needed" },
  { key: "examiners_masters", label: "Examiners for a master's" },
  { key: "examiners_doctoral", label: "Examiners for a doctorate" },
  { key: "external_examiners", label: "From outside the university, at least" },
  { key: "minor_corrections_days", label: "Days for minor corrections" },
  { key: "major_corrections_days", label: "Days for major corrections" },
];
</script>

<template>
  <section class="list-page">
    <PageHeader title="Postgraduate research" subtitle="Candidatures from the proposal to the final copy">
      <EcTabs v-model="tab" :tabs="tabs" label="Candidatures" class="tabs" />
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <Message v-else-if="overdue" severity="warn" :closable="false">{{ overdue }} progress {{ overdue === 1 ? "report is" : "reports are" }} overdue.</Message>

    <DataTable
      :columns="columns"
      :rows="shown"
      row-key="name"
      :to="(r) => ({ name: 'research-candidature', params: { name: String(r.name) }, query: route.query })"
      :loading="loading"
      noun="candidatures"
      empty-title="No candidatures here"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Candidate, title or supervisor" aria-label="Search candidatures" fluid size="small" />
        </IconField>
        <span class="rule">
          <span v-if="rules" class="ec-muted">Reports every {{ rules.report_months }} months · {{ rules.notice_days }} days' notice</span>
          <EcButton v-if="canSetRules" label="Change" variant="ghost" size="sm" @click="openRules" />
          <EcButton v-if="canKeep" label="New candidature" :icon="Plus" size="sm" @click="openStart" />
        </span>
      </template>
      <template #cell-student_name="{ row: r }">
        <span class="who">{{ row(r).student_name }}</span>
        <span class="sub">{{ row(r).student }} · {{ row(r).program }}</span>
      </template>
      <template #cell-title="{ row: r }">
        <span class="who">{{ row(r).title }}</span>
        <span class="sub">{{ row(r).kind }} · since {{ formatDate(row(r).started_on) }}</span>
      </template>
      <template #cell-supervisor="{ row: r }">{{ row(r).supervisor ?? "" }}</template>
      <template #cell-due="{ row: r }">
        <template v-if="tab === 'finishing'">
          <span :class="{ late: row(r).corrections_overdue }">{{ formatDate(row(r).corrections_due) }}</span>
        </template>
        <template v-else>
          <span :class="{ late: row(r).report_overdue }">{{ formatDate(row(r).report_due) }}</span>
          <span v-if="row(r).report_overdue" class="sub late">Overdue</span>
        </template>
      </template>
      <template #cell-status="{ row: r }">
        <StatusTag kind="research" :value="row(r).status" />
        <span v-if="row(r).at_risk" class="sub late">At risk</span>
      </template>
    </DataTable>
  </section>

  <EcModal v-model:open="starting.open" title="New research candidature" description="At the proposal stage, with its supervisors" size="md">
    <div class="form">
      <EcField label="Candidate" for="rc-student" hint="A student on a programme with a research component">
        <AutoComplete v-model="starting.student" input-id="rc-student" :suggestions="suggestions" option-label="label" fluid @complete="searchStudents" />
      </EcField>
      <EcField label="Working title" for="rc-title">
        <Textarea id="rc-title" v-model="starting.title" rows="2" auto-resize fluid />
      </EcField>
      <div class="pair">
        <EcField label="Main supervisor" for="rc-main">
          <Select v-model="starting.main" input-id="rc-main" :options="lecturers" option-label="instructor_name" option-value="name" filter fluid />
        </EcField>
        <EcField label="Started on" for="rc-on">
          <DatePicker v-model="starting.on" input-id="rc-on" date-format="dd-mm-yy" :max-date="new Date()" fluid />
        </EcField>
      </div>
      <EcField label="Co-supervisors" for="co-list">
        <div id="co-list" class="co">
          <label v-for="l in coOptions" :key="l.name" class="co-option">
            <Checkbox v-model="starting.co" :value="l.name" :input-id="`co-${l.name}`" />
            <span>{{ l.instructor_name }}</span>
          </label>
        </div>
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="starting.open = false" />
      <EcButton label="Start" variant="primary" :loading="busy" :disabled="!startReady" @click="confirmStart" />
    </template>
  </EcModal>

  <EcModal v-model:open="editing" title="Research rules" description="How the university runs postgraduate research" size="md">
    <div class="rules">
      <EcField v-for="n in NUMBERS" :key="n.key" :label="n.label" :for="`rr-${n.key}`" :hint="n.hint">
        <InputNumber v-model="form[n.key]" :input-id="`rr-${n.key}`" :min="0" :max="999" show-buttons fluid />
      </EcField>
    </div>
    <label class="check">
      <Checkbox v-model="ethicsFirst" binary input-id="rr-ethics" />
      <span>Ethics clearance before a thesis is submitted</span>
    </label>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editing = false" />
      <EcButton label="Save" variant="primary" @click="saveRules" />
    </template>
  </EcModal>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
}

.tabs {
  flex: 1;
}

.search {
  flex: 1;
  max-width: 20rem;
}

.rule {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  margin-left: auto;
  font-size: 0.85rem;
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

.late {
  color: var(--ec-danger, #b42318);
}

.form {
  display: grid;
  gap: 0.75rem;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.rules {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.co {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.35rem 0.75rem;
  max-height: 10rem;
  overflow: auto;
}

.co-option,
.check {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.9rem;
}

.check {
  margin-top: 0.75rem;
}
</style>
