<script setup lang="ts">
import { Search } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Textarea from "primevue/textarea";
import Message from "primevue/message";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSegmented from "@/core/ui/EcSegmented.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { downloadXlsx } from "@/core/export/tables";
import { formatDate } from "@/core/format";
import { type Column, type Plan, applyPlan, parsePasted, planImport, readSheet, templateRows } from "./marksImport";
import { type Entry, type Sheet, caOnly, closeCa, mySheet, saveMarks, saveSupplementary, submitMarks, submitSupplementary, workOut, workOutSitting } from "./api";

/**
 * A lecturer's marks for one class: continuous assessment and examination per student, the final mark, grade and
 * result worked out as they type (the university's rules). Saved as often as needed; submitted to the department
 * when complete, after which the department returns it if anything needs changing. A tab of the module's page:
 * for a class of any size, search and show only the students still without marks or not passing.
 */
const props = defineProps<{ group: string }>();
const toast = useToast();
const sheet = ref<Sheet | null>(null);
const rows = ref<Entry[]>([]);
const error = ref("");
const saving = ref(false);
const confirming = ref(false);

function take(s: Sheet) {
  sheet.value = s;
  rows.value = s.entries.map((e) => ({ ...e }));
}
watch(
  () => props.group,
  async () => {
    sheet.value = null;
    error.value = "";
    try {
      take(await mySheet(props.group));
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);

const editable = computed(() => sheet.value?.status === "Draft");
/** the CA is closed (and admission decided) before the examination; after that only the examination is entered */
const caClosed = computed(() => Boolean(sheet.value?.ca_closed));
const caEditable = computed(() => editable.value && !caClosed.value && !sheet.value?.ca_from_gradebook);
/** a module assessed by CA alone has no examination, no absence and no admission */
const noExam = computed(() => Boolean(sheet.value && caOnly(sheet.value.rules)));
/** the examination has come with the CA open: saving examination marks closes it first */
const examLocked = computed(() => Boolean(sheet.value?.exam_marks_wait));
/** when the CA closes by itself, before the examination on the timetable */
const caDeadline = computed(() => {
  const s = sheet.value;
  if (!s || caClosed.value || noExam.value || !s.exam_day || !s.ca_close_days) return "";
  const d = new Date(`${s.exam_day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - s.ca_close_days);
  return `The examination is on ${formatDate(s.exam_day)}. The CA closes by itself on ${formatDate(d.toISOString().slice(0, 10))} if every mark is in.`;
});
const none = { final_mark: null, grade: null, result: null };
const live = (e: Entry) => (sheet.value && !e.withdrawn ? workOut(e, sheet.value.rules) : none);
const input = (e: Entry) => ({ student: e.student, ca_mark: e.ca_mark, exam_mark: e.exam_mark, absent: e.absent });
const active = computed(() => rows.value.filter((e) => !e.withdrawn));
const left = computed(() => rows.value.length - active.value.length);
const changed = computed(() => JSON.stringify(active.value.map(input)) !== JSON.stringify((sheet.value?.entries ?? []).filter((e) => !e.withdrawn).map(input)));
const missing = computed(() => active.value.filter((e) => !live(e).result).length);
const search = ref("");
type Filter = "all" | "missing" | "failing";
const filter = ref<Filter>("all");
const failing = computed(() => active.value.filter((e) => live(e).result && live(e).result !== "Pass").length);
const filters = computed(() => [
  { value: "all" as Filter, label: `All ${active.value.length}` },
  { value: "missing" as Filter, label: `Without a result ${missing.value}` },
  { value: "failing" as Filter, label: `Not passing ${failing.value}` },
]);
const shown = computed(() => {
  const q = search.value.trim().toLowerCase();
  return rows.value.filter((e) => {
    if (q && !`${e.student_name} ${e.student}`.toLowerCase().includes(q)) return false;
    if (filter.value === "missing") return !e.withdrawn && !live(e).result;
    if (filter.value === "failing") return Boolean(live(e).result) && live(e).result !== "Pass";
    return true;
  });
});
const summary = computed(() => {
  const counts: Record<string, number> = {};
  for (const e of active.value) {
    const r = live(e).result;
    if (r) counts[r] = (counts[r] ?? 0) + 1;
  }
  return Object.entries(counts).map(([result, n]) => `${n} ${result.toLowerCase()}`).join(" · ");
});

async function save(quiet = false) {
  saving.value = true;
  try {
    take(await saveMarks(props.group, active.value.map(input)));
    if (!quiet) toast.add({ severity: "success", summary: "Marks saved", life: 2000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    saving.value = false;
  }
}
async function submit() {
  if (changed.value && !(await save(true))) return;
  saving.value = true;
  try {
    take(await submitMarks(props.group));
    confirming.value = false;
    toast.add({ severity: "success", summary: "Marks submitted to the department", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not submitted", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

// closing the CA: who may write the examination is decided now, and the CA marks are kept as they stand
const closing = ref(false);
const barred = computed(() => active.value.filter((e) => live(e).result === "Not admitted").length);
const caMissing = computed(() => (sheet.value && sheet.value.rules.ca_weight > 0 ? active.value.filter((e) => e.ca_mark === null || e.ca_mark === undefined).length : 0));
async function confirmClose() {
  if (changed.value && !(await save(true))) return;
  saving.value = true;
  try {
    take(await closeCa(props.group));
    closing.value = false;
    toast.add({ severity: "success", summary: "CA closed; students not admitted have been told", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not closed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

// the supplementary or special sitting, once the results are published: a student whose second examination is
// still to be written (a special that lands in the supplementary band goes on to a supplementary)
const suppRows = computed(() => rows.value.filter((e) => e.writes_supplementary));
const suppOpen = computed(() => sheet.value?.status === "Published" && sheet.value.supp_status === "Open" && suppRows.value.some((e) => e.sitting_open));
const openRows = computed(() => suppRows.value.filter((e) => e.sitting_open));
const suppChanged = computed(
  () => JSON.stringify(openRows.value.map((e) => e.supp_exam_mark)) !== JSON.stringify((sheet.value?.entries ?? []).filter((e) => e.sitting_open).map((e) => e.supp_exam_mark)),
);
const suppMissing = computed(() => openRows.value.filter((e) => e.supp_exam_mark === null || e.supp_exam_mark === undefined).length);
const writing = (e: Entry) => suppOpen.value && Boolean(e.sitting_open);
const liveSupp = (e: Entry) => (sheet.value ? workOutSitting(e, sheet.value.rules) : { final_mark: null, grade: null, result: null });
async function saveSupp(quiet = false) {
  saving.value = true;
  try {
    take(await saveSupplementary(props.group, openRows.value.map((e) => ({ student: e.student, supp_exam_mark: e.supp_exam_mark }))));
    if (!quiet) toast.add({ severity: "success", summary: "Supplementary marks saved", life: 2000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    saving.value = false;
  }
}
async function submitSupp() {
  if (suppChanged.value && !(await saveSupp(true))) return;
  saving.value = true;
  try {
    take(await submitSupplementary(props.group));
    toast.add({ severity: "success", summary: "Supplementary marks submitted", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not submitted", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

// marks from a spreadsheet: a template to fill in, then a file or pasted cells, matched by student number. The sheet
// is filled, not saved: the lecturer checks it and presses Save
const importing = ref(false);
const pasted = ref("");
const into = ref<Column>("exam");
const plan = ref<Plan | null>(null);
const reading = ref(false);
const intoOptions = computed(() => [
  ...(caEditable.value ? [{ value: "ca" as Column, label: "CA" }] : []),
  ...(!noExam.value ? [{ value: "exam" as Column, label: "Examination" }] : []),
]);
function openImport() {
  importing.value = true;
  pasted.value = "";
  plan.value = null;
  into.value = noExam.value ? "ca" : "exam";
}
const allowed = computed(() => ({ ca: caEditable.value, exam: editable.value && !noExam.value }));
function planFrom(rowsIn: string[][]) {
  plan.value = planImport(rowsIn, rows.value, allowed.value, into.value);
}
async function chooseFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  reading.value = true;
  try {
    planFrom(await readSheet(file));
  } catch (e) {
    toast.add({ severity: "error", summary: "Could not read the file", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    reading.value = false;
    (event.target as HTMLInputElement).value = "";
  }
}
function applyImport() {
  if (!plan.value) return;
  const n = applyPlan(rows.value, plan.value);
  importing.value = false;
  toast.add({ severity: "info", summary: `${n} ${n === 1 ? "student's marks" : "students' marks"} filled in`, detail: "Check them, then press Save", life: 5000 });
}
async function downloadTemplate() {
  if (!sheet.value) return;
  const t = templateRows(rows.value, !noExam.value);
  try {
    await downloadXlsx(`Marks ${props.group}`, [{ name: "Marks", ...t }]);
  } catch (e) {
    toast.add({ severity: "error", summary: "Not downloaded", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  }
}

const rulesNote = computed(() => {
  const r = sheet.value?.rules;
  if (!r) return "";
  const parts = [noExam.value ? "CA only, no examination" : r.ca_weight <= 0 ? "Examination only" : `CA ${r.ca_weight}%, examination ${100 - r.ca_weight}%`];
  if (!noExam.value && r.ca_weight > 0) parts.push(`admission CA ${r.exam_admission_ca}`);
  if (!noExam.value && r.exam_subminimum) parts.push(`examination sub-minimum ${r.exam_subminimum}`);
  parts.push(`pass ${r.pass_mark}`);
  if (r.own_scheme) parts.push("the module's own scheme");
  return parts.join(" · ");
});
</script>

<template>
  <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
  <template v-else-if="sheet">
    <Message v-if="sheet.return_note && editable" severity="warn" :closable="false">Returned by the department: {{ sheet.return_note }}</Message>
    <Message v-if="sheet.supp_return_note && suppOpen" severity="warn" :closable="false">Supplementary marks returned: {{ sheet.supp_return_note }}</Message>
    <Message v-if="examLocked && editable" severity="warn" :closable="false">The examination has been written with the CA still open. Saving examination marks closes the CA first, so every CA mark must be in. Students the CA does not admit get no examination mark.</Message>
    <Message v-else-if="caDeadline && editable" severity="info" :closable="false">{{ caDeadline }}</Message>
    <section class="ec-card tab">
      <div class="bar">
        <StatusTag kind="marks" :value="sheet.status" />
        <span class="ec-muted small">{{ rulesNote }}<template v-if="sheet.ca_from_gradebook"> · CA from the gradebook</template><template v-if="caClosed"> · CA closed</template><template v-if="left"> · {{ left }} left the class</template><template v-if="summary"> · {{ summary }}</template></span>
        <span class="spacer" />
        <template v-if="editable">
          <EcButton label="Download template" size="sm" variant="ghost" :disabled="saving" title="The class as an Excel sheet: fill in the marks and import it" @click="downloadTemplate" />
          <EcButton v-if="intoOptions.length" label="Import marks" size="sm" variant="ghost" :disabled="saving" title="From an Excel or CSV file, or cells pasted from a spreadsheet" @click="openImport" />
          <EcButton label="Save" size="sm" :loading="saving" :disabled="!changed" @click="save()" />
          <EcButton v-if="!caClosed && !noExam" label="Close CA" size="sm" :disabled="saving" title="Decide who may write the examination; the CA marks then stay as they are" @click="closing = true" />
          <EcButton label="Submit to the department" size="sm" variant="primary" :disabled="saving || missing > 0" :title="missing ? `${missing} students still without a result` : undefined" @click="confirming = true" />
        </template>
      </div>
      <div class="bar">
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Name or student number" aria-label="Search students" fluid size="small" />
        </IconField>
        <EcSegmented v-model="filter" :options="filters" label="Show" />
      </div>
      <div class="scroll">
      <table class="ec-table marks sticky">
        <colgroup>
          <col />
          <col class="c-mark" />
          <template v-if="!noExam"><col class="c-mark" /><col class="c-absent" /></template>
          <col class="c-final" />
          <col class="c-grade" />
          <col class="c-result" />
        </colgroup>
        <thead>
          <tr>
            <th>Student</th>
            <th class="num">CA</th>
            <template v-if="!noExam"><th class="num">Examination</th><th>Absent</th></template>
            <th class="num">Final</th>
            <th>Grade</th>
            <th>Result</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="e in shown" :key="e.student" :class="{ gone: e.withdrawn }">
            <td>
              {{ e.student_name }}
              <div class="ec-muted">{{ e.student }}</div>
              <div v-if="e.withdrawn" class="ec-muted">Left the class: kept with its marks until you submit, then removed</div>
              <div v-else-if="e.admission === 'Not admitted' && e.admission_reason" class="ec-muted">Not admitted: {{ e.admission_reason }}</div>
              <div v-if="e.moderation_note" class="ec-muted">Moderated: {{ e.moderation_note }}</div>
            </td>
            <td class="num">
              <InputNumber v-if="caEditable && !e.withdrawn" v-model="e.ca_mark" :min="0" :max="100" :max-fraction-digits="1" size="small" :aria-label="`CA, ${e.student_name}`" fluid />
              <template v-else>{{ e.ca_mark ?? "" }}</template>
            </td>
            <template v-if="!noExam">
              <td class="num">
                <InputNumber v-if="editable && !e.withdrawn && e.admission !== 'Not admitted'" v-model="e.exam_mark" :min="0" :max="100" :max-fraction-digits="1" size="small" :disabled="Boolean(e.absent)" :aria-label="`Examination, ${e.student_name}`" fluid />
                <template v-else>{{ e.exam_mark ?? "" }}</template>
              </td>
              <td>
                <Checkbox v-if="editable && !e.withdrawn && e.admission !== 'Not admitted'" v-model="e.absent" :true-value="1" :false-value="0" binary :aria-label="`Absent, ${e.student_name}`" />
                <template v-else>{{ e.absent ? "Absent" : "" }}</template>
              </td>
            </template>
            <td class="num final">{{ live(e).final_mark ?? "" }}</td>
            <td>{{ live(e).grade ?? "" }}</td>
            <td><StatusTag v-if="live(e).result" kind="result" :value="live(e).result" /></td>
          </tr>
        </tbody>
      </table>
      <p v-if="!shown.length" class="none ec-muted">No student here</p>
      </div>
    </section>

    <EcPanel v-if="suppRows.length && sheet.status === 'Published'" title="Supplementary and special examinations" :note="sheet.supp_status === 'Open' ? 'At the supplementary sitting' : sheet.supp_status === 'Submitted' ? (sheet.supp_moderation ? 'Submitted to the department' : 'Submitted to the examinations office') : sheet.supp_status === 'Moderated' ? 'Moderated, with the examination board' : 'Published'" flush>
      <table class="ec-table marks">
        <colgroup>
          <col />
          <col class="c-mark" />
          <col class="c-mark" />
          <col class="c-final" />
          <col class="c-grade" />
          <col class="c-result" />
        </colgroup>
        <thead>
          <tr><th>Student</th><th class="num">First attempt</th><th class="num">Examination</th><th class="num">Final</th><th>Grade</th><th>Result</th></tr>
        </thead>
        <tbody>
          <tr v-for="e in suppRows" :key="e.student">
            <td>
              {{ e.student_name }}
              <div class="ec-muted">{{ e.sitting }} · CA {{ e.ca_mark }}<template v-if="e.special_reason"> · {{ e.special_reason }}</template></div>
              <div v-if="e.sitting === 'Supplementary' && e.special_exam_mark != null" class="ec-muted">Special examination {{ e.special_exam_mark }}, in the supplementary band</div>
            </td>
            <td class="num">{{ e.sitting === "Special" ? "Absent" : (e.first_final_mark ?? e.final_mark) }}</td>
            <td class="num">
              <InputNumber v-if="writing(e)" v-model="e.supp_exam_mark" :min="0" :max="100" :max-fraction-digits="1" size="small" :aria-label="`${e.sitting}, ${e.student_name}`" fluid />
              <template v-else>{{ e.supp_exam_mark ?? "" }}</template>
            </td>
            <td class="num final">{{ writing(e) ? (liveSupp(e).final_mark ?? "") : (e.first_result ? e.final_mark : "") }}</td>
            <td>{{ writing(e) ? (liveSupp(e).grade ?? "") : (e.first_result ? e.grade : "") }}</td>
            <td>
              <StatusTag v-if="writing(e) && liveSupp(e).result" kind="result" :value="liveSupp(e).result" />
              <StatusTag v-else-if="!writing(e) && e.first_result" kind="result" :value="e.result" />
            </td>
          </tr>
        </tbody>
      </table>
      <template v-if="suppOpen" #footer>
        <EcButton label="Save" size="sm" :loading="saving" :disabled="!suppChanged" @click="saveSupp()" />
        <EcButton label="Submit these marks" size="sm" variant="primary" :disabled="saving || suppMissing > 0" @click="submitSupp" />
      </template>
    </EcPanel>
  </template>

  <EcModal :open="closing" title="Close the CA?" description="Students below the admission CA may not write the examination and are told so now. After this the CA marks stay as they are; the department can reopen them." @update:open="(v: boolean) => (closing = v)">
    <p class="ec-muted">{{ barred ? `${barred} ${barred === 1 ? "student is" : "students are"} not admitted on these marks.` : "Every student with a CA mark is admitted." }}</p>
    <p v-if="caMissing" class="ec-muted">{{ caMissing }} {{ caMissing === 1 ? "student still has" : "students still have" }} no CA mark; enter every CA mark first.</p>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="closing = false" />
      <EcButton label="Close CA" variant="primary" :loading="saving" :disabled="caMissing > 0" @click="confirmClose" />
    </template>
  </EcModal>

  <EcModal :open="importing" title="Import marks" description="Matched by student number. The marks are filled in, not saved: check them, then press Save." @update:open="(v: boolean) => (importing = v)">
    <p class="ec-muted small">An Excel (.xlsx) or CSV file with a Student number column and CA or Examination columns, like the template. ABS in the examination column marks a student absent; an empty cell changes nothing.</p>
    <input type="file" accept=".xlsx,.csv" aria-label="Spreadsheet file" :disabled="reading" @change="chooseFile" />
    <p class="ec-muted small">Or paste cells from a spreadsheet, a student number then a mark on each line, with or without the header row.</p>
    <Textarea v-model="pasted" rows="5" fluid aria-label="Pasted cells" placeholder="EDU-STU-2026-00001&#9;68" />
    <div class="bar inline">
      <span v-if="intoOptions.length > 1" class="ec-muted small">With no header row, marks go into</span>
      <EcSegmented v-if="intoOptions.length > 1" v-model="into" :options="intoOptions" label="Marks go into" />
      <span class="spacer" />
      <EcButton label="Check the pasted marks" size="sm" :disabled="!pasted.trim()" @click="planFrom(parsePasted(pasted))" />
    </div>
    <template v-if="plan">
      <Message :severity="plan.changes.length ? 'info' : 'warn'" :closable="false">
        {{ plan.changes.length ? `${plan.changes.length} ${plan.changes.length === 1 ? "student's marks change" : "students' marks change"}.` : "Nothing would change." }}
      </Message>
      <p v-if="plan.unmatched.length" class="ec-muted small">Not in this class: {{ plan.unmatched.slice(0, 10).join(", ") }}<template v-if="plan.unmatched.length > 10"> and {{ plan.unmatched.length - 10 }} more</template></p>
      <p v-if="plan.invalid.length" class="ec-muted small">Not a mark from 0 to 100: {{ plan.invalid.slice(0, 10).join("; ") }}<template v-if="plan.invalid.length > 10"> and {{ plan.invalid.length - 10 }} more</template></p>
      <p v-if="plan.locked.length" class="ec-muted small">Left as they are (closed, not admitted or left the class): {{ plan.locked.slice(0, 10).join("; ") }}<template v-if="plan.locked.length > 10"> and {{ plan.locked.length - 10 }} more</template></p>
      <p v-if="plan.repeated.length" class="ec-muted small">Listed twice, the last row counts: {{ plan.repeated.join(", ") }}</p>
    </template>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="importing = false" />
      <EcButton label="Fill in the marks" variant="primary" :disabled="!plan || !plan.changes.length" @click="applyImport" />
    </template>
  </EcModal>

  <EcModal :open="confirming" title="Submit the marks?" description="The department moderates them next; they are returned to you if anything needs changing." @update:open="(v: boolean) => (confirming = v)">
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="confirming = false" />
      <EcButton label="Submit" variant="primary" :loading="saving" @click="submit" />
    </template>
  </EcModal>
</template>

<style scoped>
.marks {
  table-layout: fixed;
}

.c-mark {
  width: 8rem;
}

.c-absent {
  width: 5.5rem;
}

.c-final {
  width: 5rem;
}

.c-grade {
  width: 4.5rem;
}

.c-result {
  width: 9.5rem;
}

.final {
  font-weight: 600;
}

.gone td {
  opacity: 0.6;
}

.tab {
  overflow: hidden;
}

.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  border-bottom: 1px solid var(--ec-border);
}

.small {
  font-size: 0.8125rem;
}

.spacer {
  flex: 1;
}

.inline {
  padding: 0.5rem 0 0;
  border-bottom: 0;
}

.search {
  flex: 1;
  max-width: 20rem;
}

.scroll {
  max-height: 70vh;
  overflow-y: auto;
}

.sticky thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--ec-surface, #fff);
}

.none {
  margin: 0;
  padding: 2rem 1rem;
  text-align: center;
}
</style>
