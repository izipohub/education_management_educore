<script setup lang="ts">
import { Search } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { formatDate, framework } from "@/core/format";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { type AccreditationSettings, type AccreditationState, type ProgrammeRow, getSettings, listProgrammes, saveSettings } from "./api";

/** Every programme with its accreditation today; a row opens the programme. Quality Assurance keeps the rules. */
const toast = useToast();
const rows = ref<ProgrammeRow[]>([]);
const canEdit = ref(false);
const loading = ref(true);
const error = ref("");
const search = ref("");
type Tab = "all" | "attention";
const tab = ref<Tab>("attention");

onMounted(async () => {
  try {
    const data = await listProgrammes();
    rows.value = data.rows;
    canEdit.value = data.can_edit;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
});

const needsAttention = (r: ProgrammeRow) => r.state !== "In force";
const matching = computed(() => {
  const q = search.value.trim().toLowerCase();
  return rows.value.filter((r) => !q || `${r.name} ${r.code} ${r.faculty} ${r.bodies.join(" ")}`.toLowerCase().includes(q));
});
const tabs = computed(() => [
  { label: "Needs attention", value: "attention" as Tab, count: matching.value.filter(needsAttention).length },
  { label: "All", value: "all" as Tab, count: matching.value.length },
]);
const shown = computed(() => (tab.value === "attention" ? matching.value.filter(needsAttention) : matching.value) as unknown as Record<string, unknown>[]);
const row = (r: Record<string, unknown>) => r as unknown as ProgrammeRow;
const columns: Column[] = [
  { key: "name", label: "Programme" },
  { key: "faculty", label: "Faculty", wide: true },
  { key: "bodies", label: "Accredited by", wide: true },
  { key: "until", label: "Until" },
  { key: "state", label: "Status" },
];
const stateValue = (s: AccreditationState) => s;

// the university's rules, kept by Quality Assurance
const rules = ref<AccreditationSettings | null>(null);
const editingRules = ref(false);
const savingRules = ref(false);
async function openRules() {
  try {
    rules.value = await getSettings();
    editingRules.value = true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not loaded", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  }
}
async function storeRules() {
  if (!rules.value) return;
  savingRules.value = true;
  try {
    rules.value = await saveSettings(rules.value.intakes_need_accreditation, rules.value.notice_months);
    editingRules.value = false;
    toast.add({ severity: "success", summary: "Rules saved", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    savingRules.value = false;
  }
}
</script>

<template>
  <section class="list-page">
    <PageHeader title="Accreditation" :subtitle="`Each programme's accreditation, qualification and ${framework()} levels`">
      <EcTabs v-model="tab" :tabs="tabs" label="Programmes" class="tabs" />
      <template v-if="canEdit" #actions>
        <EcButton label="Rules" variant="secondary" @click="openRules" />
      </template>
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <DataTable
      :columns="columns"
      :rows="shown"
      row-key="name"
      :to="(r) => ({ name: 'accreditation-programme', params: { name: String(r.name) } })"
      :loading="loading"
      noun="programmes"
      :empty-title="tab === 'attention' ? 'Every programme is accredited' : 'No programmes'"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Programme, faculty or body" aria-label="Search programmes" fluid size="small" />
        </IconField>
      </template>
      <template #cell-name="{ row: r }">
        <span class="who">{{ row(r).name }}</span>
        <span class="sub">{{ [row(r).code, row(r).qualification, row(r).nqf_level ? `${framework()} ${row(r).nqf_level}` : ""].filter(Boolean).join(" · ") }}</span>
      </template>
      <template #cell-bodies="{ row: r }">{{ row(r).bodies.join(", ") }}</template>
      <template #cell-until="{ row: r }">{{ formatDate(row(r).until) }}</template>
      <template #cell-state="{ row: r }"><StatusTag kind="accreditation" :value="stateValue(row(r).state)" /></template>
    </DataTable>
  </section>

  <EcModal :open="editingRules" title="Accreditation rules" @update:open="(v: boolean) => (editingRules = v)">
    <template v-if="rules">
      <div class="check">
        <Checkbox v-model="rules.intakes_need_accreditation" binary input-id="rule-intakes" />
        <label for="rule-intakes">New intakes need the programme accredited</label>
      </div>
      <p class="ec-muted hint">Applications and offers stop while it is not; current students are not affected.</p>
      <EcField label="Months of notice before an accreditation ends" for="rule-notice">
        <InputNumber v-model="rules.notice_months" input-id="rule-notice" :min="0" :max="36" :use-grouping="false" fluid />
      </EcField>
    </template>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingRules = false" />
      <EcButton label="Save" variant="primary" :loading="savingRules" @click="storeRules" />
    </template>
  </EcModal>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
}

.search {
  flex: 1;
  max-width: 22rem;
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
  white-space: nowrap;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}

.hint {
  margin: 0.35rem 0 1rem 1.9rem;
  font-size: 0.8125rem;
}
</style>
