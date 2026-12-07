<script setup lang="ts">
import { FileText, Search } from "@lucide/vue";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { formatDate } from "@/core/format";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { type PolicyRow, documentUrl, listPolicies, savePolicy, saveSettings } from "./policies";

/**
 * The policy register. Staff read every policy; students and applicants the ones marked for them. The Registrar's
 * office and Quality Assurance keep it: policies whose review is due or overdue have their own tab.
 */
const toast = useToast();
const route = useRoute();
const router = useRouter();
const rows = ref<PolicyRow[]>([]);
const categories = ref<string[]>([]);
const canEdit = ref(false);
const staff = ref(false);
const noticeMonths = ref(3);
const loading = ref(true);
const error = ref("");
const search = ref("");
type Tab = "active" | "review" | "withdrawn";
const tab = ref<Tab>(route.query.review ? "review" : "active");

async function load() {
  try {
    const data = await listPolicies();
    rows.value = data.rows;
    categories.value = data.categories;
    canEdit.value = data.can_edit;
    staff.value = data.staff;
    noticeMonths.value = data.notice_months;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(load);

const matching = computed(() => {
  const q = search.value.trim().toLowerCase();
  return rows.value.filter((r) => !q || `${r.title} ${r.code ?? ""} ${r.category} ${r.owner_office ?? ""}`.toLowerCase().includes(q));
});
const inForce = (r: PolicyRow) => r.status === "Active";
const tabs = computed(() => [
  { label: "In force", value: "active" as Tab, count: matching.value.filter(inForce).length },
  ...(canEdit.value ? [{ label: "Review due", value: "review" as Tab, count: matching.value.filter((r) => r.review).length }] : []),
  ...(staff.value ? [{ label: "Withdrawn", value: "withdrawn" as Tab, count: matching.value.filter((r) => !inForce(r)).length }] : []),
]);
const shown = computed(
  () =>
    (tab.value === "review" ? matching.value.filter((r) => r.review) : tab.value === "withdrawn" ? matching.value.filter((r) => !inForce(r)) : matching.value.filter(inForce)) as unknown as Record<
      string,
      unknown
    >[],
);
const row = (r: Record<string, unknown>) => r as unknown as PolicyRow;
const columns = computed<Column[]>(() => [
  { key: "title", label: "Policy" },
  ...(staff.value ? [{ key: "approving_committee", label: "Approved by", wide: true }] : []),
  { key: "version", label: "Version" },
  ...(staff.value ? [{ key: "next_review", label: "Next review" }] : []),
  { key: "document", label: "Document", align: "right" as const },
]);

// a new policy
const adding = ref(false);
const saving = ref(false);
const form = ref({ title: "", code: "", category: "Academic" });
async function store() {
  saving.value = true;
  try {
    const p = await savePolicy(null, {
      title: form.value.title,
      code: form.value.code || null,
      category: form.value.category,
      owner_office: null,
      approving_committee: null,
      for_students: false,
      next_review: null,
      summary: null,
    });
    adding.value = false;
    toast.add({ severity: "success", summary: "Policy added", detail: "Add its approved version with the document", life: 4000 });
    await router.push({ name: "policy", params: { name: p.name } });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

// the rules
const editingRules = ref(false);
const months = ref(3);
async function storeRules() {
  saving.value = true;
  try {
    noticeMonths.value = (await saveSettings(months.value)).notice_months;
    editingRules.value = false;
    toast.add({ severity: "success", summary: "Rules saved", life: 2500 });
    await load();
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section class="list-page">
    <PageHeader title="Policies" :subtitle="staff ? 'The university\'s approved policies, with the version in force' : 'The university\'s policies for students'">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Policies" class="tabs" />
      <template v-if="canEdit" #actions>
        <EcButton label="Rules" variant="secondary" @click="(months = noticeMonths), (editingRules = true)" />
        <EcButton label="Add a policy" variant="primary" @click="(form = { title: '', code: '', category: 'Academic' }), (adding = true)" />
      </template>
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <DataTable
      :columns="columns"
      :rows="shown"
      row-key="name"
      :to="(r) => ({ name: 'policy', params: { name: String(r.name) } })"
      :loading="loading"
      noun="policies"
      :empty-title="tab === 'review' ? 'No reviews due' : 'No policies'"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Policy, code or office" aria-label="Search policies" fluid size="small" />
        </IconField>
      </template>
      <template #cell-title="{ row: r }">
        <span class="who">{{ row(r).title }}</span>
        <span class="sub">{{ [row(r).code, row(r).category, staff && row(r).for_students ? "For students" : ""].filter(Boolean).join(" · ") }}</span>
      </template>
      <template #cell-approving_committee="{ row: r }">{{ row(r).approving_committee ?? "" }}</template>
      <template #cell-version="{ row: r }">
        <template v-if="row(r).version">
          {{ row(r).version }}
          <span v-if="row(r).effective_from" class="sub">from {{ formatDate(row(r).effective_from) }}</span>
        </template>
        <span v-else class="ec-muted">None yet</span>
      </template>
      <template #cell-next_review="{ row: r }">
        <span class="review">
          {{ formatDate(row(r).next_review) }}
          <StatusTag v-if="row(r).review" kind="policy" :value="row(r).review" />
        </span>
      </template>
      <template #cell-document="{ row: r }">
        <a v-if="row(r).has_document" class="doc" :href="documentUrl(row(r).name)" target="_blank" rel="noopener" :aria-label="`${row(r).title} document`" @click.stop>
          <FileText :size="15" aria-hidden="true" /> Open
        </a>
      </template>
    </DataTable>
  </section>

  <EcModal :open="adding" title="Add a policy" description="Then add the approved version with its document." @update:open="(v: boolean) => (adding = v)">
    <EcField label="Title" for="p-title">
      <InputText id="p-title" v-model="form.title" placeholder="e.g. Research Ethics Policy" fluid />
    </EcField>
    <div class="pair">
      <EcField label="Code (optional)" for="p-code">
        <InputText id="p-code" v-model="form.code" placeholder="e.g. ACA-007" fluid />
      </EcField>
      <EcField label="Category" for="p-category">
        <Select v-model="form.category" input-id="p-category" :options="categories" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="adding = false" />
      <EcButton label="Add" variant="primary" :disabled="!form.title.trim()" :loading="saving" @click="store" />
    </template>
  </EcModal>

  <EcModal :open="editingRules" title="Policy rules" @update:open="(v: boolean) => (editingRules = v)">
    <EcField label="Months before a review to show it as due" for="rule-notice">
      <InputNumber v-model="months" input-id="rule-notice" :min="0" :max="24" :use-grouping="false" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingRules = false" />
      <EcButton label="Save" variant="primary" :loading="saving" @click="storeRules" />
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

.review {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.5rem;
  white-space: nowrap;
}

.doc {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  color: var(--ec-accent);
  font-size: 0.8125rem;
  font-weight: 600;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}
</style>
