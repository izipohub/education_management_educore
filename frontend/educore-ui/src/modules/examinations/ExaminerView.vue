<script setup lang="ts">
import Message from "primevue/message";
import { computed, onMounted, ref } from "vue";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type ExaminerClass, myExaminerClasses } from "./externalExaminers";

/** The external examiner's classes: the modules the Registrar appointed them to, each opening once moderated */
const rows = ref<ExaminerClass[]>([]);
const loading = ref(true);
const error = ref("");

onMounted(async () => {
  try {
    rows.value = (await myExaminerClasses()).rows;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
});

/** where the marks stand, in the examiner's terms */
const STAGE: Record<string, string> = { Moderated: "Moderated, before the board", Approved: "Approved by the board", Published: "Published" };
const waiting = computed(() => rows.value.filter((r) => r.to_review).length);
const row = (r: Record<string, unknown>) => r as unknown as ExaminerClass;
const columns: Column[] = [
  { key: "course", label: "Module" },
  { key: "campus", label: "Campus", wide: true },
  { key: "students", label: "Students", align: "right", wide: true },
  { key: "status", label: "Marks" },
  { key: "verdict", label: "Your review" },
];
</script>

<template>
  <section class="list-page">
    <PageHeader
      title="External moderation"
      :subtitle="waiting ? `${waiting} ${waiting === 1 ? 'module waits' : 'modules wait'} for your review before the examination board` : 'The modules you are appointed to examine'"
    />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <DataTable
      :columns="columns"
      :rows="rows as unknown as Record<string, unknown>[]"
      row-key="group"
      :to="(r) => (row(r).ready ? { name: 'examiner-sheet', params: { group: String(r.group) } } : null)"
      :loading="loading"
      noun="classes"
      empty-title="No modules yet"
      empty-hint="The Registrar appoints you to modules; they appear here."
    >
      <template #cell-course="{ row: r }">
        <span class="who">{{ row(r).code }}</span>
        <span class="sub">{{ row(r).course }} · {{ row(r).academic_year }}</span>
      </template>
      <template #cell-campus="{ row: r }">{{ row(r).campus?.replace(" Campus", "") }}</template>
      <template #cell-status="{ row: r }">
        <template v-if="row(r).ready">{{ STAGE[row(r).status] ?? row(r).status }}</template>
        <span v-else class="sub">Not moderated yet</span>
      </template>
      <template #cell-verdict="{ row: r }">
        <template v-if="row(r).verdict">{{ row(r).verdict }}</template>
        <strong v-else-if="row(r).to_review">To review</strong>
        <span v-else class="sub">—</span>
      </template>
    </DataTable>
  </section>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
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
