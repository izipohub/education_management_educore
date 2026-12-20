<script setup lang="ts">
import { Search } from "@lucide/vue";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { computed, onMounted, ref, watch } from "vue";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSegmented from "@/core/ui/EcSegmented.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { type Amendment, waitingAmendments } from "./amendments";
import { type Recognition, waitingRecognition } from "./recognition";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type SheetRow, type SheetsPage, listSheets } from "./api";

/**
 * The department's approvals in one queue: lecturers' assessment plans to approve and marks to moderate. A row opens
 * the module's mark sheet, where the plan is approved or returned and the marks moderated (Back returns here).
 * Changes to published results waiting for the department's recommendation or the board's approval come first, then
 * exemptions and credit transfers to approve (each opens the student's record, where it is decided).
 */
type Kind = "all" | "plans" | "marks";
const page = ref<SheetsPage | null>(null);
const year = ref<string | undefined>();
const kind = ref<Kind>("all");
const search = ref("");
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    page.value = await listSheets(year.value);
    year.value = page.value.academic_year ?? undefined;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
const amendments = ref<Amendment[]>([]);
const recognitions = ref<Recognition[]>([]);
onMounted(async () => {
  void load();
  waitingRecognition()
    .then((r) => (recognitions.value = r))
    .catch(() => (recognitions.value = []));
  try {
    amendments.value = await waitingAmendments();
  } catch {
    amendments.value = [];
  }
});
watch(year, (y, before) => {
  if (before !== undefined && y !== page.value?.academic_year) void load();
});

// a class the user teaches is left to another approver: nobody approves their own work
const isPlan = (r: SheetRow) => r.status === "Draft" && r.plan_status === "Proposed" && !r.teaching;
const isMarks = (r: SheetRow) => (r.status === "Submitted" || (r.supp_status === "Submitted" && Boolean(page.value?.supp_moderation))) && !r.teaching;
const isSupp = (r: SheetRow) => r.status !== "Submitted" && r.supp_status === "Submitted";
const waiting = computed(() => {
  const q = search.value.trim().toLowerCase();
  return (page.value?.rows ?? []).filter((r) => (isPlan(r) || isMarks(r)) && (!q || `${r.code} ${r.course} ${r.lecturers.join(" ")}`.toLowerCase().includes(q)));
});
const kinds = computed(() => [
  { value: "all" as Kind, label: `All ${waiting.value.length}` },
  { value: "plans" as Kind, label: `Assessment plans ${waiting.value.filter(isPlan).length}` },
  { value: "marks" as Kind, label: `Marks ${waiting.value.filter(isMarks).length}` },
]);
const rows = computed(
  () => waiting.value.filter((r) => kind.value === "all" || (kind.value === "plans" ? isPlan(r) : isMarks(r))) as unknown as Record<string, unknown>[],
);
const row = (r: Record<string, unknown>) => r as unknown as SheetRow;
const columns: Column[] = [
  { key: "course", label: "Module" },
  { key: "campus", label: "Campus", wide: true },
  { key: "lecturers", label: "Lecturers", wide: true },
  { key: "what", label: "To do" },
];
</script>

<template>
  <section class="list-page">
    <PageHeader title="Academic approvals" subtitle="Assessment plans to approve and marks to moderate, first and second sittings">
      <template #actions>
        <Select v-model="year" :options="page?.academic_years ?? []" placeholder="Year" aria-label="Academic year" size="small" class="year" />
      </template>
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <EcPanel v-if="amendments.length" title="Changes to published results" flush>
      <table class="ec-table">
        <tbody>
          <tr v-for="a in amendments" :key="a.name">
            <td>
              <RouterLink :to="{ name: 'mark-sheet', params: { group: String(a.group) }, query: { from: 'approvals' } }" class="link">{{ a.course }}</RouterLink>
              <div class="sub">{{ a.student_name }} · {{ a.kind }}</div>
            </td>
            <td>{{ a.old_final_mark ?? "" }} {{ a.old_result ?? "" }} to {{ a.new_final_mark ?? "" }} {{ a.new_result ?? "" }}</td>
            <td>{{ a.can_decide ? "Record the board's decision" : "Recommend or reject" }}</td>
            <td><StatusTag kind="amendment" :value="a.status" /></td>
          </tr>
        </tbody>
      </table>
    </EcPanel>

    <EcPanel v-if="recognitions.length" title="Exemptions and credit transfers" flush>
      <table class="ec-table">
        <tbody>
          <tr v-for="r in recognitions" :key="r.name">
            <td>
              <RouterLink :to="{ name: 'student-record', params: { name: r.student } }" class="link">{{ r.student_name }}</RouterLink>
              <div class="sub">{{ r.student }}</div>
            </td>
            <td>{{ r.code ? `${r.code} ` : "" }}{{ r.course }}<div class="sub">{{ r.kind }}<template v-if="r.from_institution">, {{ r.from_institution }}</template></div></td>
            <td>{{ r.can_decide ? "Approve or reject" : "Requested by you: someone else decides" }}</td>
            <td><StatusTag kind="recognition" :value="r.status" /></td>
          </tr>
        </tbody>
      </table>
    </EcPanel>

    <DataTable
      :columns="columns"
      :rows="rows"
      row-key="group"
      :to="(r) => ({ name: 'mark-sheet', params: { group: String(r.group) }, query: { from: 'approvals' } })"
      :loading="loading"
      noun="modules"
      empty-title="No items pending approval"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Module or lecturer" aria-label="Search" fluid size="small" />
        </IconField>
        <EcSegmented v-model="kind" :options="kinds" label="Show" />
      </template>
      <template #cell-course="{ row: r }">
        <span class="who">{{ row(r).code }}</span>
        <span class="sub">{{ row(r).course }}</span>
      </template>
      <template #cell-campus="{ row: r }">{{ row(r).campus?.replace(" Campus", "") }}</template>
      <template #cell-lecturers="{ row: r }">{{ row(r).lecturers.join(", ") }}</template>
      <template #cell-what="{ row: r }">{{ isPlan(row(r)) ? "Approve the assessment plan" : isSupp(row(r)) ? "Moderate the supplementary marks" : "Moderate the marks" }}</template>
    </DataTable>
  </section>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
}

.link {
  color: var(--ec-accent);
  text-decoration: none;
}

.year {
  width: 7.5rem;
}

.search {
  flex: 1;
  max-width: 20rem;
}

.who {
  display: block;
}

.sub {
  display: block;
  margin-top: 0.1rem;
  color: var(--ec-muted);
  font-size: 0.75rem;
}
</style>
