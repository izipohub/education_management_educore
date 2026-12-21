<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { formatDate, formatMoney, moneySymbol } from "@/core/format";
import { type Appointment, type AppointmentsPage, appointExaminer, endAppointment, listAppointments } from "./externalExaminers";

/**
 * The Registrar appoints external examiners to modules for a year. An examiner signs in to their own portal and
 * reviews the module's moderated marks before the examination board; they see student numbers, not names.
 */
const toast = useToast();
const page = ref<AppointmentsPage | null>(null);
const year = ref<string | undefined>();
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    page.value = await listAppointments(year.value);
    year.value = page.value.academic_year ?? undefined;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(load);
watch(year, (y, before) => {
  if (before !== undefined && y !== page.value?.academic_year) void load();
});

// appointing
const appointing = ref(false);
const form = ref({ email: "", full_name: "", institution: "", course: null as string | null, campus: null as string | null, fee: null as number | null });
const saving = ref(false);
function start() {
  form.value = { email: "", full_name: "", institution: "", course: null, campus: null, fee: null };
  appointing.value = true;
}
const courseOptions = computed(() => (page.value?.courses ?? []).map((c) => ({ value: c.name, label: c.code ? `${c.code} ${c.name}` : c.name })));
const ready = computed(() => form.value.email.trim() && form.value.course && year.value);
async function appoint() {
  if (!ready.value || !year.value || !form.value.course) return;
  saving.value = true;
  try {
    const row = await appointExaminer({
      email: form.value.email,
      full_name: form.value.full_name,
      institution: form.value.institution,
      course: form.value.course,
      academic_year: year.value,
      campus: form.value.campus,
      fee: form.value.fee,
    });
    appointing.value = false;
    toast.add({ severity: "success", summary: "Examiner appointed", detail: `${row.examiner_name || row.examiner}: ${row.code ?? row.course}`, life: 3000 });
    await load();
  } catch (e) {
    toast.add({ severity: "error", summary: "Not appointed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

// ending
const ending = ref<Appointment | null>(null);
async function end() {
  if (!ending.value) return;
  saving.value = true;
  try {
    await endAppointment(ending.value.name);
    ending.value = null;
    await load();
  } catch (e) {
    toast.add({ severity: "error", summary: "Not ended", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

const row = (r: Record<string, unknown>) => r as unknown as Appointment;
const columns: Column[] = [
  { key: "examiner_name", label: "Examiner" },
  { key: "course", label: "Module" },
  { key: "campus", label: "Campus", wide: true },
  { key: "status", label: "Status" },
  { key: "actions", label: "", align: "right" },
];
</script>

<template>
  <section class="list-page">
    <PageHeader title="External examiners" subtitle="Appointed to a module for a year, they review its moderated marks before the examination board">
      <template #actions>
        <Select v-model="year" :options="page?.academic_years ?? []" placeholder="Year" aria-label="Academic year" size="small" class="year" />
        <EcButton label="Appoint an examiner" size="sm" @click="start" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <DataTable :columns="columns" :rows="(page?.rows ?? []) as unknown as Record<string, unknown>[]" row-key="name" :loading="loading" noun="appointments" empty-title="No external examiners appointed for this year">
      <template #cell-examiner_name="{ row: r }">
        <span class="who">{{ row(r).examiner_name || row(r).examiner }}</span>
        <span class="sub">{{ [row(r).institution, row(r).examiner].filter(Boolean).join(" · ") }}</span>
      </template>
      <template #cell-course="{ row: r }">
        <span class="who">{{ row(r).code }}</span>
        <span class="sub">{{ row(r).course }}</span>
      </template>
      <template #cell-campus="{ row: r }">{{ row(r).campus?.replace(" Campus", "") || "Every campus" }}</template>
      <template #cell-status="{ row: r }">
        {{ row(r).status }}
        <span v-if="row(r).appointed_on" class="sub">since {{ formatDate(row(r).appointed_on) }}</span>
        <span v-if="row(r).fee" class="sub">fee {{ formatMoney(row(r).fee) }}</span>
      </template>
      <template #cell-actions="{ row: r }">
        <EcButton v-if="row(r).status === 'Active'" label="End" variant="ghost" size="sm" @click="ending = row(r)" />
      </template>
    </DataTable>
  </section>

  <EcModal
    :open="appointing"
    title="Appoint an external examiner"
    :description="`For ${year ?? 'the year'}. A new examiner gets an email to set their password. Staff and students of the university cannot be appointed.`"
    @update:open="(v: boolean) => (appointing = v)"
  >
    <EcField label="Email" for="ex-email"><InputText id="ex-email" v-model="form.email" type="email" fluid /></EcField>
    <EcField label="Name" for="ex-name" hint="For a new examiner"><InputText id="ex-name" v-model="form.full_name" fluid /></EcField>
    <EcField label="Home institution" for="ex-inst"><InputText id="ex-inst" v-model="form.institution" fluid /></EcField>
    <EcField label="Module" for="ex-course">
      <Select v-model="form.course" input-id="ex-course" :options="courseOptions" option-label="label" option-value="value" filter fluid />
    </EcField>
    <EcField label="Campus" for="ex-campus" hint="Empty: the module on every campus">
      <Select v-model="form.campus" input-id="ex-campus" :options="page?.campuses ?? []" show-clear fluid />
    </EcField>
    <EcField label="Fee" for="ex-fee" hint="What the examiner claims for the year's examining; empty: no fee">
      <InputNumber v-model="form.fee" input-id="ex-fee" :min="0" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="appointing = false" />
      <EcButton label="Appoint" :loading="saving" :disabled="!ready" @click="appoint" />
    </template>
  </EcModal>
  <EcModal :open="ending !== null" title="End the appointment" :description="ending ? `${ending.examiner_name || ending.examiner} no longer sees ${ending.code ?? ending.course}'s marks.` : ''" @update:open="(v: boolean) => !v && (ending = null)">
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="ending = null" />
      <EcButton label="End appointment" :loading="saving" @click="end" />
    </template>
  </EcModal>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
}
.year {
  width: 7.5rem;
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
