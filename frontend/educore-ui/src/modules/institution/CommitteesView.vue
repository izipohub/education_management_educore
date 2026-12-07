<script setup lang="ts">
import { Search } from "@lucide/vue";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { formatDate } from "@/core/format";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type CommitteeRow, listCommittees, listFaculties, saveCommittee } from "./committees";

/** The university's committees with their chair, secretary and next meeting; a row opens the committee. The
 * Registrar's office adds committees; a committee's secretary records its meetings and resolutions. */
const toast = useToast();
const router = useRouter();
const rows = ref<CommitteeRow[]>([]);
const canEdit = ref(false);
const mine = ref<string[]>([]);
const loading = ref(true);
const error = ref("");
const search = ref("");
type Tab = "active" | "mine" | "all";
const tab = ref<Tab>("active");

onMounted(async () => {
  try {
    const data = await listCommittees();
    rows.value = data.rows;
    canEdit.value = data.can_edit;
    mine.value = data.secretary_of;
    if (mine.value.length && !canEdit.value) tab.value = "mine";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
});

const matching = computed(() => {
  const q = search.value.trim().toLowerCase();
  return rows.value.filter((r) => !q || `${r.name} ${r.kind} ${r.faculty ?? ""} ${r.chair ?? ""}`.toLowerCase().includes(q));
});
const tabs = computed(() => [
  { label: "Active", value: "active" as Tab, count: matching.value.filter((r) => r.active).length },
  ...(mine.value.length ? [{ label: "Secretary of", value: "mine" as Tab, count: matching.value.filter((r) => mine.value.includes(r.name)).length }] : []),
  { label: "All", value: "all" as Tab, count: matching.value.length },
]);
const shown = computed(
  () =>
    (tab.value === "active" ? matching.value.filter((r) => r.active) : tab.value === "mine" ? matching.value.filter((r) => mine.value.includes(r.name)) : matching.value) as unknown as Record<
      string,
      unknown
    >[],
);
const row = (r: Record<string, unknown>) => r as unknown as CommitteeRow;
/** "Council, Council": the kind is left out where the name says it */
const sameAsName = (r: CommitteeRow) => r.name.toLowerCase().includes(r.kind.toLowerCase());
const columns: Column[] = [
  { key: "name", label: "Committee" },
  { key: "chair", label: "Chair", wide: true },
  { key: "secretary", label: "Secretary", wide: true },
  { key: "members", label: "Members", align: "right", wide: true },
  { key: "next_meeting", label: "Next meeting" },
];

// a new committee
const adding = ref(false);
const saving = ref(false);
const KINDS = ["Council", "Senate", "Senate committee", "Faculty board", "Examination board", "Disciplinary", "Appeals", "Management", "Other"];
const form = ref({ name: "", kind: "Senate committee", faculty: null as string | null });
const faculties = ref<{ value: string; label: string }[]>([]);
async function startAdd() {
  form.value = { name: "", kind: "Senate committee", faculty: null };
  adding.value = true;
  if (!faculties.value.length) faculties.value = await listFaculties().catch(() => []);
}
async function store() {
  saving.value = true;
  try {
    const c = await saveCommittee(null, { committee_name: form.value.name, kind: form.value.kind, faculty: form.value.faculty, active: true, terms_of_reference: "", members: [] });
    adding.value = false;
    toast.add({ severity: "success", summary: "Committee added", life: 2500 });
    await router.push({ name: "committee", params: { name: c.name } });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section class="list-page">
    <PageHeader title="Committees" subtitle="Council, Senate and the university's committees: members, meetings and resolutions">
      <EcTabs v-model="tab" :tabs="tabs" label="Committees" class="tabs" />
      <template v-if="canEdit" #actions>
        <EcButton label="Add a committee" variant="primary" @click="startAdd" />
      </template>
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <DataTable
      :columns="columns"
      :rows="shown"
      row-key="name"
      :to="(r) => ({ name: 'committee', params: { name: String(r.name) } })"
      :loading="loading"
      noun="committees"
      empty-title="No committees"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Committee, kind or chair" aria-label="Search committees" fluid size="small" />
        </IconField>
      </template>
      <template #cell-name="{ row: r }">
        <span class="who">{{ row(r).name }}</span>
        <span class="sub">{{ [sameAsName(row(r)) ? "" : row(r).kind, row(r).faculty, row(r).active ? "" : "No longer meets"].filter(Boolean).join(" · ") }}</span>
      </template>
      <template #cell-chair="{ row: r }">{{ row(r).chair ?? "" }}</template>
      <template #cell-secretary="{ row: r }">{{ row(r).secretary ?? "" }}</template>
      <template #cell-next_meeting="{ row: r }">{{ formatDate(row(r).next_meeting) }}</template>
    </DataTable>
  </section>

  <EcModal :open="adding" title="Add a committee" description="Its members, meetings and resolutions are kept on its page." @update:open="(v: boolean) => (adding = v)">
    <EcField label="Name" for="c-name">
      <InputText id="c-name" v-model="form.name" placeholder="e.g. Senate Research Committee" fluid />
    </EcField>
    <div class="pair">
      <EcField label="Kind" for="c-kind">
        <Select v-model="form.kind" input-id="c-kind" :options="KINDS" fluid />
      </EcField>
      <EcField label="Faculty (a faculty's own)" for="c-faculty">
        <Select v-model="form.faculty" input-id="c-faculty" :options="faculties" option-label="label" option-value="value" placeholder="University-wide" show-clear fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="adding = false" />
      <EcButton label="Add" variant="primary" :disabled="!form.name.trim()" :loading="saving" @click="store" />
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

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}
</style>
