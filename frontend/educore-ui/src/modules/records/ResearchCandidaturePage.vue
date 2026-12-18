<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSegmented from "@/core/ui/EcSegmented.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type Candidature,
  type Ethics,
  type Examiner,
  type Outcome,
  type Rating,
  OUTCOMES,
  RATINGS,
  approveCorrections,
  approveProposal,
  appointExaminers,
  decideOutcome,
  getCandidature,
  giveNotice,
  lodgeFinalCopy,
  recordEthics,
  recordExaminerReport,
  reportProgress,
  researchLecturers,
  setSupervisors,
  setTitle,
  submitThesis,
  withdrawCandidature,
} from "./research";

/**
 * One research candidature: the proposal, ethics, supervisors and their progress reports, the notice and submission,
 * the examiners and their reports, the board's outcome, corrections and the final copy, with the next step for the
 * office, the board (the Registrar or the Dean) or a supervisor.
 */
const props = defineProps<{ name: string }>();
const route = useRoute();
const toast = useToast();
const c = ref<Candidature | null>(null);
const error = ref("");
const busy = ref(false);

watch(
  () => props.name,
  async () => {
    try {
      c.value = await getCandidature(props.name);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);
const subtitle = computed(() => (c.value ? [c.value.student, c.value.program, c.value.kind].filter(Boolean).join(" · ") : ""));
const keep = computed(() => Boolean(c.value?.can_keep));
const board = computed(() => Boolean(c.value?.can_decide));
const open = computed(() => Boolean(c.value && !["Completed", "Withdrawn", "Not passed"].includes(c.value.status)));
const allReported = computed(() => Boolean(c.value?.examiners.length && c.value.examiners.every((e) => e.recommendation)));
const mayAppoint = computed(
  () => board.value && c.value && (c.value.status === "Submitted" || (c.value.status === "In progress" && (!c.value.notice_days || Boolean(c.value.notice_on)))),
);

async function act(run: () => Promise<Candidature>, done: string) {
  busy.value = true;
  try {
    c.value = await run();
    toast.add({ severity: "success", summary: done, life: 2500 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}
const iso = (d: Date | null) => (d ? toIsoDate(d) : "");

// a step on a date (with the board's reference where it is the board's decision)
type Step = "proposal" | "notice" | "submit" | "corrections" | "final";
const STEPS: Record<Step, { title: string; description: string; dateLabel: string; reference?: string; button: string; done: string }> = {
  proposal: { title: "Approve the proposal", description: "The board's approval; the research is then in progress", dateLabel: "Approved on", reference: "Board minute or resolution", button: "Approve", done: "Proposal approved" },
  notice: { title: "Notice of intention to submit", description: "So the board can appoint the examiners", dateLabel: "Notice given on", button: "Record", done: "Notice recorded" },
  submit: { title: "Submit for examination", description: "The thesis handed in", dateLabel: "Submitted on", button: "Submit", done: "Submitted" },
  corrections: { title: "Approve the corrections", description: "The final copy is then due", dateLabel: "Approved on", button: "Approve", done: "Corrections approved" },
  final: { title: "Lodge the final copy", description: "With the library; the candidature is completed", dateLabel: "Lodged on", button: "Lodge", done: "Completed" },
};
const dated = reactive({ open: false, step: "proposal" as Step, on: new Date() as Date | null, reference: "" });
const step = computed(() => STEPS[dated.step]);
function openStep(s: Step) {
  Object.assign(dated, { open: true, step: s, on: new Date(), reference: "" });
}
const datedReady = computed(() => Boolean(dated.on && (!step.value.reference || dated.reference.trim())));
async function confirmStep() {
  const on = iso(dated.on);
  const run: Record<Step, () => Promise<Candidature>> = {
    proposal: () => approveProposal(props.name, on, dated.reference.trim()),
    notice: () => giveNotice(props.name, on),
    submit: () => submitThesis(props.name, on),
    corrections: () => approveCorrections(props.name, on),
    final: () => lodgeFinalCopy(props.name, on),
  };
  if (await act(run[dated.step], step.value.done)) dated.open = false;
}

// ethics
const ethics = reactive({ open: false, status: "Cleared" as Ethics, reference: "", on: new Date() as Date | null });
const ETHICS = [
  { value: "Cleared" as Ethics, label: "Cleared" },
  { value: "Pending" as Ethics, label: "Pending" },
  { value: "Not needed" as Ethics, label: "Not needed" },
];
const ethicsReady = computed(() => ethics.status !== "Cleared" || Boolean(ethics.reference.trim() && ethics.on));
async function confirmEthics() {
  const ok = await act(() => recordEthics(props.name, ethics.status, ethics.reference.trim(), ethics.status === "Cleared" ? iso(ethics.on) : null), "Ethics recorded");
  if (ok) ethics.open = false;
}

// progress (a supervisor or the office)
const progress = reactive({ open: false, end: new Date() as Date | null, rating: "Satisfactory" as Rating, note: "" });
async function confirmProgress() {
  const ok = await act(() => reportProgress(props.name, iso(progress.end), progress.rating, progress.note.trim()), "Report recorded");
  if (ok) progress.open = false;
}

// supervisors and title (the office)
const lecturers = ref<{ name: string; instructor_name: string }[]>([]);
const supervising = reactive({ open: false, main: null as string | null, co: [] as string[] });
async function openSupervisors() {
  if (!lecturers.value.length) lecturers.value = await researchLecturers().catch(() => []);
  const s = c.value?.supervisors ?? [];
  Object.assign(supervising, { open: true, main: s.find((x) => x.role === "Main supervisor")?.instructor ?? null, co: s.filter((x) => x.role === "Co-supervisor").map((x) => x.instructor) });
}
const coOptions = computed(() => lecturers.value.filter((l) => l.name !== supervising.main));
async function confirmSupervisors() {
  const rows = [
    { instructor: supervising.main!, role: "Main supervisor" as const },
    ...supervising.co.filter((n) => n !== supervising.main).map((n) => ({ instructor: n, role: "Co-supervisor" as const })),
  ];
  if (await act(() => setSupervisors(props.name, rows), "Supervisors changed")) supervising.open = false;
}
const titling = reactive({ open: false, title: "" });
async function confirmTitle() {
  if (await act(() => setTitle(props.name, titling.title.trim()), "Title changed")) titling.open = false;
}

// examiners (the board)
const appointing = reactive({ open: false, on: new Date() as Date | null, reference: "", examiners: [] as Examiner[] });
function openExaminers() {
  const existing = c.value?.examiners.map((e) => ({ examiner_name: e.examiner_name, institution: e.institution ?? "", external: e.external, email: e.email ?? "" })) ?? [];
  const needed = Math.max(c.value?.examiners_needed ?? 2, existing.length);
  while (existing.length < needed) existing.push({ examiner_name: "", institution: "", external: false, email: "" });
  Object.assign(appointing, { open: true, on: new Date(), reference: "", examiners: existing });
}
const named = computed(() => appointing.examiners.filter((e) => e.examiner_name.trim()));
const appointReady = computed(
  () =>
    Boolean(appointing.on && appointing.reference.trim()) &&
    named.value.length >= (c.value?.examiners_needed ?? 1) &&
    named.value.filter((e) => e.external).length >= (c.value?.external_examiners ?? 0),
);
async function confirmExaminers() {
  const ok = await act(() => appointExaminers(props.name, named.value, iso(appointing.on), appointing.reference.trim()), "Examiners appointed");
  if (ok) appointing.open = false;
}

// an examiner's report (the office)
const reporting = reactive({ open: false, row: "", who: "", recommendation: null as Outcome | null, on: new Date() as Date | null });
async function confirmReport() {
  const ok = await act(() => recordExaminerReport(props.name, reporting.row, reporting.recommendation!, iso(reporting.on)), "Report recorded");
  if (ok) reporting.open = false;
}

// the outcome (the board)
const deciding = reactive({ open: false, outcome: null as Outcome | null, on: new Date() as Date | null, reference: "" });
async function confirmOutcome() {
  const ok = await act(() => decideOutcome(props.name, deciding.outcome!, iso(deciding.on), deciding.reference.trim()), "Outcome recorded");
  if (ok) deciding.open = false;
}

// withdrawing (the office)
const withdrawing = reactive({ open: false, note: "" });
async function confirmWithdraw() {
  if (await act(() => withdrawCandidature(props.name, withdrawing.note.trim()), "Withdrawn")) withdrawing.open = false;
}
const ratingOptions = RATINGS.map((r) => ({ value: r, label: r }));
</script>

<template>
  <RecordPage :back="{ to: { name: 'research', query: route.query }, label: 'Postgraduate research' }" :title="c?.student_name" :subtitle="subtitle" :error="error">
    <template v-if="c" #tags>
      <StatusTag kind="research" :value="c.status" />
    </template>
    <template v-if="c" #actions>
      <EcButton v-if="c.can_report" label="Report progress" variant="ghost" :disabled="busy" @click="Object.assign(progress, { open: true, end: new Date(), rating: 'Satisfactory', note: '' })" />
      <EcButton v-if="board && c.status === 'Proposal'" label="Approve the proposal" variant="primary" :disabled="busy" @click="openStep('proposal')" />
      <template v-if="keep && c.status === 'In progress'">
        <EcButton v-if="c.notice_days && !c.notice_on" label="Notice to submit" :disabled="busy" @click="openStep('notice')" />
        <EcButton v-else label="Submit for examination" variant="primary" :disabled="busy" @click="openStep('submit')" />
      </template>
      <EcButton v-if="mayAppoint" :label="c.examiners.length ? 'Change the examiners' : 'Appoint examiners'" :disabled="busy" @click="openExaminers" />
      <EcButton v-if="board && c.status === 'Under examination' && allReported" label="Record the outcome" variant="primary" :disabled="busy" @click="Object.assign(deciding, { open: true, outcome: null, on: new Date(), reference: '' })" />
      <EcButton v-if="keep && c.status === 'Corrections'" label="Approve the corrections" variant="primary" :disabled="busy" @click="openStep('corrections')" />
      <EcButton v-if="keep && c.status === 'Final copy due'" label="Lodge the final copy" variant="primary" :disabled="busy" @click="openStep('final')" />
    </template>

    <template v-if="c">
      <EcPanel title="Research" :note="`Since ${formatDate(c.started_on)}`">
        <p class="text">{{ c.title }}</p>
        <EcButton v-if="keep && ['Proposal', 'In progress'].includes(c.status)" label="Change the title" variant="ghost" size="sm" @click="Object.assign(titling, { open: true, title: c.title })" />
        <dl class="ec-facts stacked">
          <div><dt>Proposal</dt><dd>{{ c.proposal_approved_on ? `Approved ${formatDate(c.proposal_approved_on)} · ${c.proposal_reference}` : "Not approved yet" }}</dd></div>
          <div>
            <dt>Ethics clearance</dt>
            <dd>
              {{ c.ethics_status === "Cleared" ? `Cleared ${formatDate(c.ethics_cleared_on)} · ${c.ethics_reference}` : c.ethics_status }}
              <EcButton v-if="keep && open && !['Corrections', 'Final copy due'].includes(c.status)" label="Record" variant="ghost" size="sm" @click="Object.assign(ethics, { open: true, status: 'Cleared', reference: c.ethics_reference ?? '', on: new Date() })" />
            </dd>
          </div>
        </dl>
      </EcPanel>

      <EcPanel title="Progress reports" :note="c.report_due ? `Next due ${formatDate(c.report_due)}` : undefined">
        <p v-if="c.report_overdue" class="late small">The report due {{ formatDate(c.report_due) }} is overdue.</p>
        <p v-if="c.at_risk" class="late small">At risk: the last reports were unsatisfactory.</p>
        <p v-if="!c.progress_reports.length" class="ec-muted small">No reports yet.</p>
        <ul class="reports">
          <li v-for="p in c.progress_reports" :key="p.period_end">
            <strong>{{ formatDate(p.period_end) }} · {{ p.rating }}</strong>
            <span class="ec-muted"> · {{ p.reported_by }}</span>
            <p class="text">{{ p.note }}</p>
          </li>
        </ul>
      </EcPanel>

      <EcPanel v-if="c.notice_on || c.submitted_on || c.examiners.length" title="Examination" :note="c.submitted_on ? `Submitted ${formatDate(c.submitted_on)}` : undefined">
        <dl class="ec-facts stacked">
          <div v-if="c.notice_on"><dt>Notice to submit</dt><dd>{{ formatDate(c.notice_on) }}<span v-if="c.earliest_submission && !c.submitted_on"> · may submit from {{ formatDate(c.earliest_submission) }}</span></dd></div>
          <div v-if="c.examiners_appointed_on"><dt>Examiners appointed</dt><dd>{{ formatDate(c.examiners_appointed_on) }} · {{ c.examiners_reference }}</dd></div>
        </dl>
        <ul v-if="c.examiners.length" class="examiners">
          <li v-for="e in c.examiners" :key="e.row">
            <span>
              <strong>{{ e.examiner_name }}</strong>
              <span class="ec-muted"> · {{ [e.institution, e.external ? "external" : "internal"].filter(Boolean).join(", ") }}</span>
            </span>
            <span v-if="e.recommendation">{{ e.recommendation }} · {{ formatDate(e.report_on) }}</span>
            <EcButton
              v-else-if="keep && c.status === 'Under examination'"
              label="Record the report"
              variant="ghost"
              size="sm"
              @click="Object.assign(reporting, { open: true, row: e.row ?? '', who: e.examiner_name, recommendation: null, on: new Date() })"
            />
            <span v-else class="ec-muted">Report not in</span>
          </li>
        </ul>
      </EcPanel>

      <EcPanel v-if="c.outcome || c.close_note" title="Outcome" :note="c.outcome_on ? formatDate(c.outcome_on) : formatDate(c.closed_on)">
        <p v-if="c.outcome" class="outcome">{{ c.outcome }} · {{ c.outcome_reference }}</p>
        <p v-if="c.corrections_due && c.status === 'Corrections'" :class="['small', { late: c.corrections_overdue }]">Corrections due {{ formatDate(c.corrections_due) }}</p>
        <p v-if="c.corrections_approved_on" class="small">Corrections approved {{ formatDate(c.corrections_approved_on) }}</p>
        <p v-if="c.final_copy_on" class="small">Final copy lodged {{ formatDate(c.final_copy_on) }}</p>
        <p v-if="c.close_note" class="text">{{ c.close_note }}</p>
      </EcPanel>
    </template>

    <template v-if="c" #aside>
      <EcPanel title="Supervisors">
        <dl class="ec-facts stacked">
          <div v-for="s in c.supervisors" :key="s.instructor"><dt>{{ s.role }}</dt><dd>{{ s.instructor_name ?? s.instructor }}</dd></div>
        </dl>
        <EcButton v-if="keep && open" label="Change" variant="ghost" size="sm" @click="openSupervisors" />
      </EcPanel>
      <EcPanel title="The candidate">
        <dl class="ec-facts stacked">
          <div><dt>Student number</dt><dd>{{ c.student }}</dd></div>
          <div><dt>Campus</dt><dd>{{ c.campus }}</dd></div>
          <div><dt>Examiners needed</dt><dd>{{ c.examiners_needed }}, {{ c.external_examiners }} from outside</dd></div>
        </dl>
        <EcButton v-if="keep && open" label="Withdraw" variant="ghost" size="sm" @click="Object.assign(withdrawing, { open: true, note: '' })" />
      </EcPanel>
    </template>
  </RecordPage>

  <EcModal v-model:open="dated.open" :title="step.title" :description="step.description">
    <div class="form">
      <EcField :label="step.dateLabel" for="rc-step-on">
        <DatePicker v-model="dated.on" input-id="rc-step-on" date-format="dd-mm-yy" :max-date="new Date()" fluid />
      </EcField>
      <EcField v-if="step.reference" :label="step.reference" for="rc-step-ref">
        <InputText id="rc-step-ref" v-model="dated.reference" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="dated.open = false" />
      <EcButton :label="step.button" variant="primary" :loading="busy" :disabled="!datedReady" @click="confirmStep" />
    </template>
  </EcModal>

  <EcModal v-model:open="ethics.open" title="Ethics clearance">
    <div class="form">
      <EcSegmented v-model="ethics.status" :options="ETHICS" label="Ethics clearance" />
      <div v-if="ethics.status === 'Cleared'" class="pair">
        <EcField label="Ethics committee reference" for="rc-eth-ref"><InputText id="rc-eth-ref" v-model="ethics.reference" fluid /></EcField>
        <EcField label="Cleared on" for="rc-eth-on"><DatePicker v-model="ethics.on" input-id="rc-eth-on" date-format="dd-mm-yy" :max-date="new Date()" fluid /></EcField>
      </div>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="ethics.open = false" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!ethicsReady" @click="confirmEthics" />
    </template>
  </EcModal>

  <EcModal v-model:open="progress.open" title="Progress report" description="For the period ending on the date below" size="md">
    <div class="form">
      <EcField label="Period ending" for="rc-p-end"><DatePicker v-model="progress.end" input-id="rc-p-end" date-format="dd-mm-yy" :max-date="new Date()" fluid /></EcField>
      <EcSegmented v-model="progress.rating" :options="ratingOptions" label="Progress" />
      <EcField label="Report" for="rc-p-note" hint="What was done, what is next, any concerns">
        <Textarea id="rc-p-note" v-model="progress.note" rows="4" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="progress.open = false" />
      <EcButton label="Record" variant="primary" :loading="busy" :disabled="!progress.end || !progress.note.trim()" @click="confirmProgress" />
    </template>
  </EcModal>

  <EcModal v-model:open="supervising.open" title="Supervisors" size="md">
    <div class="form">
      <EcField label="Main supervisor" for="rc-s-main">
        <Select v-model="supervising.main" input-id="rc-s-main" :options="lecturers" option-label="instructor_name" option-value="name" filter fluid />
      </EcField>
      <EcField label="Co-supervisors" for="rc-s-co">
        <div id="rc-s-co" class="co">
          <label v-for="l in coOptions" :key="l.name" class="co-option">
            <Checkbox v-model="supervising.co" :value="l.name" :input-id="`rc-s-${l.name}`" />
            <span>{{ l.instructor_name }}</span>
          </label>
        </div>
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="supervising.open = false" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!supervising.main" @click="confirmSupervisors" />
    </template>
  </EcModal>

  <EcModal v-model:open="titling.open" title="Working title">
    <EcField label="Title" for="rc-t"><Textarea id="rc-t" v-model="titling.title" rows="2" auto-resize fluid /></EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="titling.open = false" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!titling.title.trim()" @click="confirmTitle" />
    </template>
  </EcModal>

  <EcModal
    v-model:open="appointing.open"
    title="Appoint the examiners"
    :description="c ? `At least ${c.examiners_needed}, ${c.external_examiners} from outside the university, none of them a supervisor` : undefined"
    size="lg"
  >
    <div class="form">
      <div class="pair">
        <EcField label="Appointed on" for="rc-x-on"><DatePicker v-model="appointing.on" input-id="rc-x-on" date-format="dd-mm-yy" :max-date="new Date()" fluid /></EcField>
        <EcField label="Board minute or resolution" for="rc-x-ref"><InputText id="rc-x-ref" v-model="appointing.reference" fluid /></EcField>
      </div>
      <div v-for="(e, i) in appointing.examiners" :key="i" class="examiner-row">
        <InputText v-model="e.examiner_name" placeholder="Name" :aria-label="`Examiner ${i + 1}`" fluid />
        <InputText v-model="e.institution" placeholder="Institution" :aria-label="`Examiner ${i + 1} institution`" fluid />
        <label class="co-option"><Checkbox v-model="e.external" binary :input-id="`rc-x-ext-${i}`" /><span>From outside</span></label>
      </div>
      <EcButton label="Add an examiner" variant="ghost" size="sm" @click="appointing.examiners.push({ examiner_name: '', institution: '', external: false, email: '' })" />
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="appointing.open = false" />
      <EcButton label="Appoint" variant="primary" :loading="busy" :disabled="!appointReady" @click="confirmExaminers" />
    </template>
  </EcModal>

  <EcModal v-model:open="reporting.open" :title="`${reporting.who}'s report`">
    <div class="form">
      <EcField label="Recommendation" for="rc-r-rec"><Select v-model="reporting.recommendation" input-id="rc-r-rec" :options="OUTCOMES" placeholder="Choose" fluid /></EcField>
      <EcField label="Received on" for="rc-r-on"><DatePicker v-model="reporting.on" input-id="rc-r-on" date-format="dd-mm-yy" :max-date="new Date()" fluid /></EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="reporting.open = false" />
      <EcButton label="Record" variant="primary" :loading="busy" :disabled="!reporting.recommendation || !reporting.on" @click="confirmReport" />
    </template>
  </EcModal>

  <EcModal v-model:open="deciding.open" title="The board's outcome" description="With every examiner's report in">
    <div class="form">
      <EcField label="Outcome" for="rc-o"><Select v-model="deciding.outcome" input-id="rc-o" :options="OUTCOMES" placeholder="Choose" fluid /></EcField>
      <div class="pair">
        <EcField label="Decided on" for="rc-o-on"><DatePicker v-model="deciding.on" input-id="rc-o-on" date-format="dd-mm-yy" :max-date="new Date()" fluid /></EcField>
        <EcField label="Board minute or resolution" for="rc-o-ref"><InputText id="rc-o-ref" v-model="deciding.reference" fluid /></EcField>
      </div>
      <p v-if="deciding.outcome === 'Revise and resubmit'" class="ec-muted small">The candidature goes back to the research, to be submitted and examined again.</p>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding.open = false" />
      <EcButton label="Record" variant="primary" :loading="busy" :disabled="!deciding.outcome || !deciding.on || !deciding.reference.trim()" @click="confirmOutcome" />
    </template>
  </EcModal>

  <EcModal v-model:open="withdrawing.open" title="Withdraw the candidature">
    <EcField label="Why" for="rc-w"><Textarea id="rc-w" v-model="withdrawing.note" rows="3" auto-resize fluid /></EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="withdrawing.open = false" />
      <EcButton label="Withdraw" variant="danger" :loading="busy" :disabled="!withdrawing.note.trim()" @click="confirmWithdraw" />
    </template>
  </EcModal>
</template>

<style scoped>
.text {
  margin: 0;
  white-space: pre-line;
}

.small {
  margin: 0.5rem 0 0;
  font-size: 0.85rem;
}

.late {
  color: var(--ec-danger, #b42318);
}

.outcome {
  margin: 0 0 0.4rem;
  font-weight: 600;
}

.reports,
.examiners {
  display: grid;
  gap: 0.75rem;
  margin: 0.5rem 0 0;
  padding: 0;
  list-style: none;
}

.examiners li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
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

.examiner-row {
  display: grid;
  grid-template-columns: 1.2fr 1fr auto;
  align-items: center;
  gap: 0.5rem;
}

.co {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.35rem 0.75rem;
  max-height: 10rem;
  overflow: auto;
}

.co-option {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.9rem;
}
</style>
