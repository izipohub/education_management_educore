<script setup lang="ts">
import { framework } from "@/core/format";
import { Search } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { committeeNames } from "@/modules/institution/committees";
import { type CurriculumSettings, type ProgrammeRow, getSettings, listProgrammes, saveSettings } from "./api";

/** The programmes whose curriculum this user may lay out; a row opens the programme's curriculum */
const rows = ref<ProgrammeRow[]>([]);
const loading = ref(true);
const error = ref("");
const search = ref("");

onMounted(async () => {
  try {
    [rows.value, rules.value] = await Promise.all([listProgrammes(), getSettings()]);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
});

// how a new version is approved, kept by the Registrar
const toast = useToast();
const rules = ref<CurriculumSettings | null>(null);
const editingRules = ref(false);
const savingRules = ref(false);
const form = ref({ needs_senate_approval: true, approving_body: "" });
const committees = ref<string[]>([]);
async function openRules() {
  if (!rules.value) return;
  if (!committees.value.length) committees.value = await committeeNames().catch(() => []);
  form.value = { needs_senate_approval: rules.value.needs_senate_approval, approving_body: rules.value.approving_body };
  editingRules.value = true;
}
async function storeRules() {
  savingRules.value = true;
  try {
    rules.value = await saveSettings(form.value);
    editingRules.value = false;
    toast.add({ severity: "success", summary: "Rules saved", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    savingRules.value = false;
  }
}

const shown = computed(() => {
  const q = search.value.trim().toLowerCase();
  const list = q ? rows.value.filter((r) => `${r.name} ${r.code} ${r.faculty}`.toLowerCase().includes(q)) : rows.value;
  return list as unknown as Record<string, unknown>[];
});
const row = (r: Record<string, unknown>) => r as unknown as ProgrammeRow;
const columns: Column[] = [
  { key: "name", label: "Programme" },
  { key: "faculty", label: "Faculty", wide: true },
  { key: "duration", label: "Years", align: "right", wide: true },
  { key: "courses", label: "Courses", align: "right" },
  { key: "credits", label: "Credits", align: "right", wide: true },
  { key: "version", label: "Version" },
];
</script>

<template>
  <section class="list-page">
    <PageHeader title="Curriculum" subtitle="Each programme's courses by year of study and semester, as the faculties set them">
      <template v-if="rules?.can_edit" #actions>
        <EcButton label="Rules" variant="secondary" @click="openRules" />
      </template>
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <DataTable
      :columns="columns"
      :rows="shown"
      row-key="name"
      :to="(r) => ({ name: 'curriculum-programme', params: { name: String(r.name) } })"
      :loading="loading"
      noun="programmes"
      empty-title="No programmes"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Programme, code or faculty" aria-label="Search programmes" fluid size="small" />
        </IconField>
      </template>
      <template #cell-name="{ row: r }">
        <span class="who">{{ row(r).name }}</span>
        <span class="sub">{{ [row(r).code, row(r).qualification, row(r).nqf_level ? `${framework()} ${row(r).nqf_level}` : ""].filter(Boolean).join(" · ") }}</span>
      </template>
      <template #cell-version="{ row: r }">
        <span class="version">
          {{ row(r).version ? `Version ${row(r).version}` : "None" }}
          <StatusTag v-if="row(r).draft_status" kind="curriculum" :value="row(r).draft_status" />
        </span>
      </template>
      <template #cell-duration="{ row: r }">{{ row(r).duration ?? "" }}</template>
      <template #cell-courses="{ row: r }">
        {{ row(r).courses }}
        <span v-if="(row(r).duration ?? 0) > row(r).years_laid_out" class="sub">{{ row(r).years_laid_out }} of {{ row(r).duration }} years</span>
      </template>
    </DataTable>
  </section>

  <EcModal :open="editingRules" title="Curriculum rules" @update:open="(v: boolean) => (editingRules = v)">
    <div class="check">
      <Checkbox v-model="form.needs_senate_approval" binary input-id="rule-senate" />
      <label for="rule-senate">A new version needs the approving body's resolution</label>
    </div>
    <p class="ec-muted hint">The Dean recommends it; it takes effect once the Registrar records the resolution. Otherwise the Dean's approval is final.</p>
    <EcField label="Approving body" for="rule-body">
      <Select v-model="form.approving_body" input-id="rule-body" :options="committees" filter placeholder="Choose the committee" empty-message="The Registrar adds committees under Committees" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingRules = false" />
      <EcButton label="Save" variant="primary" :disabled="!form.approving_body" :loading="savingRules" @click="storeRules" />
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

.version {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  white-space: nowrap;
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
