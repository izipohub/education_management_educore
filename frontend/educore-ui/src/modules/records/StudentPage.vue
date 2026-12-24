<script setup lang="ts">
import { CURRICULUM_ROLES, type StudentVersion, getStudentVersion, moveStudent, semesterLabel } from "@/modules/curriculum/api";
import { ChevronDown, FileText, IdCard } from "@lucide/vue";
import Menu from "primevue/menu";
import type { MenuItem } from "primevue/menuitem";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { computed, ref, watch } from "vue";
import { useToast } from "primevue/usetoast";
import { useRoute, useRouter } from "vue-router";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import { useSession } from "@/core/auth/session";
import { CERTIFICATE_ROLES, academicRecordUrl, awardCertificateUrl, feeStatementUrl, printStudentCards, proofOfRegistrationUrl } from "@/core/documents";
import CameraCapture from "@/core/ui/CameraCapture.vue";
import { resumeStudies } from "./studiesRequests";
import { formatDate, formatMoney } from "@/core/format";
import EcPanel from "@/core/ui/EcPanel.vue";
import IssuedDocumentsPanel from "./IssuedDocumentsPanel.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import ReportMisconductModal from "./ReportMisconductModal.vue";
import CorrectParticularsModal from "./CorrectParticularsModal.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import RecognitionPanel from "@/modules/examinations/RecognitionPanel.vue";
import { type RecordHold, type RecordPart, type StudentRecord, correctionDocumentUrl, getStudent, inviteGuardian, resultLabel, liftRecordHold, placeRecordHold, replaceCard, setAccommodations, setStudentPhoto } from "./api";
import Checkbox from "primevue/checkbox";
import EcTabs from "@/core/ui/EcTabs.vue";
import StatTile from "@/core/ui/StatTile.vue";
import LifecyclePanel from "./LifecyclePanel.vue";

const session = useSession();

/** One student's record: each year's registration, fees, documents; who they are and who to reach beside it */
const props = defineProps<{ name: string }>();
const route = useRoute();
const router = useRouter();
const record = ref<StudentRecord | null>(null);
/** reporting the student's misconduct to Student Affairs */
const reporting = ref(false);
/** the Registry correcting the student's name, date of birth, gender or identity number */
const correcting = ref(false);
const error = ref("");

watch(
  () => props.name,
  async () => {
    record.value = null;
    error.value = "";
    try {
      record.value = await getStudent(props.name);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
    version.value = await getStudentVersion(props.name).catch(() => null);
  },
  { immediate: true },
);

// the curriculum version the student follows; the Registrar may move them to a newer one
const version = ref<StudentVersion | null>(null);
const moving = ref(false);
const moveTo = ref<string | null>(null);
const moveReason = ref("");
const savingMove = ref(false);
function startMove() {
  moveTo.value = version.value?.newer.at(-1)?.name ?? null;
  moveReason.value = "";
  moving.value = true;
}
async function move() {
  if (!moveTo.value || !moveReason.value.trim()) return;
  savingMove.value = true;
  try {
    version.value = await moveStudent(props.name, moveTo.value, moveReason.value);
    record.value = await getStudent(props.name);
    moving.value = false;
    toast.add({ severity: "success", summary: "Curriculum version changed", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not changed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    savingMove.value = false;
  }
}

// an interrupted student returning before the year they gave (the Registry)
const toast = useToast();

/** who invites a guardian to sign in (educore.academics.guardian_portal.INVITE_ROLES) */
const GUARDIAN_INVITE_ROLES = ["Registrar", "Registry Officer", "Student Affairs Officer"];
const inviting = ref<string | null>(null);
async function invite(guardian: string, name: string) {
  if (!record.value) return;
  inviting.value = guardian;
  try {
    await inviteGuardian(record.value.name, guardian);
    toast.add({ severity: "success", summary: `${name} is invited`, detail: "They get an email to set their password.", life: 5000 });
    record.value = await getStudent(record.value.name);
  } catch (e) {
    toast.add({ severity: "error", summary: "Not invited", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    inviting.value = null;
  }
}
const resuming = ref(false);
async function resume() {
  if (!record.value) return;
  resuming.value = true;
  try {
    await resumeStudies(record.value.name);
    record.value = await getStudent(props.name);
    toast.add({ severity: "success", summary: "Interruption lifted", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not changed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    resuming.value = false;
  }
}

// holds: the Registry and Student Affairs place and lift their own here; every office's show
const placing = ref(false);
const holdReason = ref("");
const lifting = ref<RecordHold | null>(null);
const liftNote = ref("");
const savingHold = ref(false);
async function saveHold(action: () => Promise<StudentRecord>, done: string) {
  savingHold.value = true;
  try {
    record.value = await action();
    placing.value = false;
    lifting.value = null;
    toast.add({ severity: "success", summary: done, life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not changed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    savingHold.value = false;
  }
}
const placeHold = () => holdReason.value.trim() && saveHold(() => placeRecordHold(props.name, holdReason.value), "Hold placed");
const liftHold = () => lifting.value && liftNote.value.trim() && saveHold(() => liftRecordHold(lifting.value!.name, liftNote.value), "Hold lifted");

// approved accommodations: Student Affairs records what lecturers and invigilators provide, never the diagnosis
const editingAccommodations = ref(false);
const accommodationsText = ref("");
const savingAccommodations = ref(false);
function editAccommodations() {
  accommodationsText.value = record.value?.particulars.educore_accommodations ?? "";
  editingAccommodations.value = true;
}
async function saveAccommodations() {
  if (!record.value) return;
  savingAccommodations.value = true;
  try {
    const saved = await setAccommodations(record.value.name, accommodationsText.value);
    record.value.particulars.educore_accommodations = saved.accommodations;
    editingAccommodations.value = false;
    toast.add({ severity: "success", summary: "Accommodations saved", detail: "Lecturers see them on their class lists", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    savingAccommodations.value = false;
  }
}

const back = computed(() => ({ to: { name: "students", query: route.query }, label: "Students" }));
const p = computed(() => record.value?.particulars ?? {});
/** the latest approved registration (a newer one may still await approval); else the latest */
const current = computed(() => record.value?.enrolments.find((e) => e.status === "Registered") ?? record.value?.enrolments[0] ?? null);
/** the latest year the student is registered for: what a proof of registration confirms */
const registered = computed(() => record.value?.enrolments.find((e) => e.status === "Registered") ?? null);
const subtitle = computed(() => {
  const r = record.value;
  const year = current.value?.year_of_study ? `Year ${current.value.year_of_study}` : null;
  return r ? [r.name, current.value?.program, year, r.campus].filter(Boolean).join(" · ") : "";
});
// what this person may see (the server sends nothing else); the categories follow from it
const sees = (part: RecordPart) => record.value?.sees.includes(part) ?? false;
type Tab = "summary" | "academic" | "financial" | "requests" | "personal";
const tab = ref<Tab>((route.query.tab as Tab) || "summary");
watch(tab, (t) => void router.replace({ query: { ...route.query, tab: t === "summary" ? undefined : t } }));
async function reload() {
  record.value = await getStudent(props.name).catch(() => record.value);
}
const tabs = computed(() =>
  [
    { label: "Summary", value: "summary" as Tab },
    { label: "Academic", value: "academic" as Tab },
    ...(sees("fees") ? [{ label: "Financial", value: "financial" as Tab }] : []),
    ...(sees("requests") || sees("discipline")
      ? [{ label: "Requests and cases", value: "requests" as Tab, count: (record.value?.requests?.length ?? 0) + (record.value?.cases?.length ?? 0) || undefined }]
      : []),
    { label: "Personal", value: "personal" as Tab },
  ],
);

const tiles = computed(() => {
  const s = record.value?.snapshot;
  if (!s || !record.value) return [];
  const out: { label: string; value: string | number; hint?: string }[] = [
    {
      label: "Year of study",
      value: s.year_of_study ? `Year ${s.year_of_study}${s.period.in_session ? ` · ${s.period.label}` : ""}` : "Not registered",
      hint: !s.registered
        ? "Not registered for the current year"
        : s.period.in_session
          ? `${s.period.academic_year}, semester ends ${formatDate(s.period.until ?? "")}`
          : s.period.next
            ? `Recess · ${s.period.next} begins ${formatDate(s.period.next_on ?? "")}`
            : `Registered for ${s.academic_year}`,
    },
    { label: "Academic standing", value: record.value.standing ?? "—" },
  ];
  if (s.credits_earned !== undefined)
    out.push({ label: "Credits earned", value: s.credits_earned, hint: s.credits_needed ? `of ${s.credits_needed} required` : undefined });
  if (s.results)
    out.push({
      label: s.results.academic_year ? `Results ${s.results.academic_year}` : "Results",
      value: s.results.courses ? `${s.results.passed} of ${s.results.courses}` : "—",
      hint: s.results.average !== null ? `courses passed, average ${s.results.average}%` : "No results published",
    });
  if (s.attendance)
    out.push({ label: "Attendance", value: s.attendance.average === null ? "Not recorded" : `${s.attendance.average}%`, hint: s.attendance.below ? `below the minimum in ${s.attendance.below}` : s.attendance.average === null ? undefined : "average across courses" });
  if (s.owing !== undefined) out.push({ label: "Balance due", value: s.owing ? formatMoney(s.owing) : "None", hint: s.owing ? "outstanding on invoices" : "account in order" });
  return out;
});

const resultYears = computed(() => {
  const years: { year: string; rows: NonNullable<StudentRecord["results"]>; note: string }[] = [];
  for (const r of record.value?.results ?? []) {
    let y = years.find((x) => x.year === r.academic_year);
    if (!y) years.push((y = { year: r.academic_year, rows: [], note: "" }));
    y.rows.push(r);
  }
  for (const y of years) {
    const passed = y.rows.filter((r) => r.result === "Pass");
    y.note = `${passed.reduce((n, r) => n + r.credits, 0)} of ${y.rows.reduce((n, r) => n + r.credits, 0)} credits obtained`;
  }
  return years;
});
const resultOf = (course: string, year: string) => {
  const r = record.value?.results?.find((x) => x.academic_year === year && (x.course === course));
  return r ? `${r.result}${r.final_mark !== null ? ` (${r.final_mark})` : ""}` : "Awaiting results";
};
/** a course is in session when the period's semester is its semester (or it runs all year) in that year */
const inSession = (semester: string) => {
  const p = record.value?.snapshot.period;
  return Boolean(p?.in_session && p.academic_year === current.value?.academic_year && (semester === p.label || semester === "Year"));
};
const snapshotProgramme = computed(() => record.value?.snapshot.program ?? null);
const initials = computed(() =>
  (record.value?.student_name ?? "")
    .split(" ")
    .filter(Boolean)
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase(),
);
const uploading = ref(false);
const camera = ref(false);
// student cards (the Registry): issue or reprint from the record, replace a lost or damaged one
const activeCard = computed(() => record.value?.cards?.find((c) => c.status === "Active") ?? null);
const replacing = ref(false);
const replaceReason = ref("");
const replaceLost = ref(true);
const savingCard = ref(false);
async function doReplace() {
  if (!record.value) return;
  savingCard.value = true;
  try {
    record.value = await replaceCard(record.value.name, replaceReason.value, replaceLost.value);
    replacing.value = false;
    toast.add({ severity: "success", summary: "Card replaced", detail: "Print the new card from this panel.", life: 3500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not replaced", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    savingCard.value = false;
  }
}
/** printing issues the card on the server; a card printed before is printed again only with a reason */
const printedBefore = computed(() => !!activeCard.value?.printed);
const reprinting = ref(false);
const reprintReason = ref("");
const printing = ref(false);
async function printCard(reason?: string) {
  if (!record.value) return;
  printing.value = true;
  try {
    await printStudentCards([record.value.name], reason);
    reprinting.value = false;
    record.value = await getStudent(record.value.name);
  } catch (e) {
    toast.add({ severity: "error", summary: "Not printed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    printing.value = false;
  }
}
function startPrint() {
  if (printedBefore.value) {
    reprintReason.value = "";
    reprinting.value = true;
  } else void printCard();
}
async function savePhoto(file: File) {
  if (!record.value) return;
  uploading.value = true;
  try {
    record.value = await setStudentPhoto(record.value.name, file);
    camera.value = false;
    toast.add({ severity: "success", summary: "Photograph updated", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Photograph not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    uploading.value = false;
  }
}
async function uploadPhoto(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (file) await savePhoto(file);
}

const identity = computed(() => p.value.educore_national_id || p.value.educore_passport_number);

// every document and action this person may take on the record, in two menus at the top (the panels keep their own)
const docsMenu = ref<InstanceType<typeof Menu> | null>(null);
const actionsMenu = ref<InstanceType<typeof Menu> | null>(null);
const open = (url: string) => () => void window.open(url, "_blank", "noopener");
const documents = computed<MenuItem[]>(() => {
  const r = record.value;
  if (!r) return [];
  return [
    ...(sees("results") ? [{ label: "Academic record", command: open(academicRecordUrl(r.name)) }] : []),
    ...(registered.value ? [{ label: `Proof of registration ${registered.value.academic_year}`, command: open(proofOfRegistrationUrl(registered.value.name)) }] : []),
    ...(sees("fees") ? [{ label: "Fee statement", command: open(feeStatementUrl(r.name)) }] : []),
    ...(r.completion && session.hasRole(...CERTIFICATE_ROLES) ? [{ label: "Award certificate", command: open(awardCertificateUrl(r.name)) }] : []),
  ];
});
const actions = computed<MenuItem[]>(() => {
  const r = record.value;
  if (!r) return [];
  const status: MenuItem[] = [
    ...(r.hold_office ? [{ label: "Place a hold", command: () => ((holdReason.value = ""), (placing.value = true)) }] : []),
    ...(r.studies.interrupted_until && session.holds("studies_request") ? [{ label: "Early return", command: () => void resume() }] : []),
    ...(version.value?.newer.length ? [{ label: "Change curriculum version", command: startMove }] : []),
    ...(r.corrections?.can_correct ? [{ label: "Correct particulars", command: () => (correcting.value = true) }] : []),
  ];
  const card: MenuItem[] = [
    ...(r.may_set_photo ? [{ label: r.photo ? "Retake photograph" : "Take photograph", command: () => (camera.value = true) }] : []),
    ...(r.cards && r.photo && r.enabled && registered.value ? [{ label: printedBefore.value ? "Print card again" : "Issue and print card", command: startPrint }] : []),
    ...(r.cards && activeCard.value ? [{ label: "Replace card", command: () => ((replaceReason.value = ""), (replaceLost.value = true), (replacing.value = true)) }] : []),
  ];
  const support: MenuItem[] = [
    ...(r.may_set_accommodations ? [{ label: "Approved accommodations", command: editAccommodations }] : []),
    { label: "Report misconduct", command: () => (reporting.value = true) },
  ];
  return [
    ...(status.length ? [{ label: "Status", items: status }] : []),
    ...(card.length ? [{ label: "Student card", items: card }] : []),
    { label: "Support and conduct", items: support },
  ];
});
</script>

<template>
  <RecordPage :back="back" :title="record?.student_name" :subtitle="subtitle" :error="error">
    <template #tags>
      <StatusTag v-if="record" kind="standing" :value="record.standing" />
      <StatusTag v-if="record?.completion" kind="completion" value="Completed" />
      <span v-if="record?.studies.interrupted_until" class="left">Interrupted</span>
      <span v-if="record && !record.enabled" class="left">Withdrawn</span>
      <span v-if="record?.holds.length" class="left">On hold</span>
    </template>

    <template v-if="record" #actions>
      <template v-if="documents.length">
        <EcButton :icon="FileText" aria-haspopup="true" aria-controls="student-documents" @click="docsMenu?.toggle($event)">
          Documents <ChevronDown :size="15" aria-hidden="true" />
        </EcButton>
        <Menu id="student-documents" ref="docsMenu" :model="documents" popup />
      </template>
      <EcButton variant="primary" aria-haspopup="true" aria-controls="student-actions" @click="actionsMenu?.toggle($event)">
        Actions <ChevronDown :size="15" aria-hidden="true" />
      </EcButton>
      <Menu id="student-actions" ref="actionsMenu" :model="actions" popup />
    </template>

    <template v-if="record">
      <LifecyclePanel v-if="record.lifecycle" :lifecycle="record.lifecycle" :alerts="record.alerts" />
      <div v-else-if="record.alerts.length" class="alerts" role="status">
        <strong>Action required</strong>
        <ul>
          <li v-for="a in record.alerts" :key="a">{{ a }}</li>
        </ul>
      </div>

      <div class="tiles">
        <StatTile v-for="t in tiles" :key="t.label" :label="t.label" :value="t.value" :hint="t.hint" tone="blue" />
      </div>

      <EcTabs v-model="tab" :tabs="tabs" label="Record categories" class="tabs" />

      <!-- Summary -->
      <template v-if="tab === 'summary'">
        <EcPanel v-if="current?.courses.length" :title="`Courses, ${current.academic_year}`" :note="`${current.credits} credits`" flush>
          <table class="ec-table">
            <thead>
              <tr><th>Period</th><th>Course</th><th class="num">Credits</th><th v-if="sees('results')">Result</th></tr>
            </thead>
            <tbody>
              <tr v-for="c in current.courses" :key="c.course">
                <td class="ec-nowrap ec-muted">{{ semesterLabel(c.semester) }}</td>
                <td>{{ c.course_name }} <span v-if="inSession(c.semester)" class="now">In session</span></td>
                <td class="num">{{ c.credits }}</td>
                <td v-if="sees('results')">{{ resultOf(c.course, current.academic_year) }}</td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
        <EcPanel title="Status changes" :flush="record.history.length > 0">
          <ol v-if="record.history.length" class="history">
            <li v-for="(h, n) in record.history" :key="n" :class="`h-${h.kind}`">
              <span class="when ec-nowrap">{{ formatDate(h.date) }}</span>
              <span>
                {{ h.event }}
                <span v-if="h.detail" class="ec-muted detail">{{ h.detail }}</span>
              </span>
            </li>
          </ol>
          <p v-else class="none ec-muted">No entries recorded</p>
        </EcPanel>
      </template>

      <!-- Academic -->
      <template v-if="tab === 'academic'">
        <EcPanel title="Registration history" flush>
          <table v-if="record.enrolments.length" class="ec-table">
            <thead>
              <tr><th>Academic year</th><th>Programme</th><th class="num">Year of study</th><th class="num">Credits</th><th>Status</th><th aria-hidden="true"></th></tr>
            </thead>
            <tbody>
              <tr v-for="e in record.enrolments" :key="e.name">
                <td>{{ e.academic_year }}</td>
                <td>
                  {{ e.program }}
                  <div class="ec-muted">{{ e.offering }}<template v-if="e.enrollment_date"> · from {{ formatDate(e.enrollment_date) }}</template></div>
                </td>
                <td class="num">{{ e.year_of_study || "" }}</td>
                <td class="num">{{ e.credits }}</td>
                <td>
                  <StatusTag v-if="e.status !== 'Registered'" kind="registration" :value="e.status" />
                  <span v-else>Registered</span>
                </td>
                <td class="num">
                  <a v-if="e.status === 'Registered'" :href="proofOfRegistrationUrl(e.name)" target="_blank" rel="noopener" class="link">PDF</a>
                </td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">Not yet registered</p>
        </EcPanel>

        <template v-if="sees('results')">
          <EcPanel v-for="y in resultYears" :key="y.year" :title="y.year ? `Academic results, ${y.year}` : 'Recognised modules'" :note="y.note" flush>
            <table class="ec-table">
              <thead>
                <tr><th>Code</th><th>Course</th><th class="num">Credits</th><th class="num">Final mark</th><th>Grade</th><th>Result</th></tr>
              </thead>
              <tbody>
                <tr v-for="r in y.rows" :key="r.course">
                  <td class="ec-nowrap ec-muted">{{ r.code }}</td>
                  <td>{{ r.course }}</td>
                  <td class="num">{{ r.credits }}</td>
                  <td class="num">{{ r.final_mark ?? "—" }}</td>
                  <td>{{ r.grade ?? "" }}</td>
                  <td :class="{ fail: r.result !== 'Pass' }">{{ resultLabel(r) }}</td>
                </tr>
              </tbody>
            </table>
          </EcPanel>
          <EcPanel v-if="!resultYears.length" title="Academic results"><p class="none ec-muted">No results published</p></EcPanel>
        </template>
        <RecognitionPanel :student="record.name" @changed="reload" />

        <EcPanel v-if="sees('attendance')" title="Class attendance" :note="record.attendance?.[0]?.academic_year" flush>
          <table v-if="record.attendance?.length" class="ec-table">
            <thead>
              <tr><th>Course</th><th class="num">Present</th><th class="num">Absent</th><th class="num">Excused</th><th class="num">Rate</th></tr>
            </thead>
            <tbody>
              <tr v-for="a in record.attendance" :key="a.group">
                <td>{{ a.course }} <span v-if="a.code" class="ec-muted">{{ a.code }}</span></td>
                <td class="num">{{ a.present }}</td>
                <td class="num">{{ a.absent }}</td>
                <td class="num">{{ a.excused }}</td>
                <td class="num" :class="{ fail: a.below }">{{ a.rate === null ? "—" : `${a.rate}%` }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No attendance recorded</p>
        </EcPanel>

        <EcPanel v-if="version" title="Curriculum version">
          <dl class="ec-facts stacked">
            <div>
              <dt>Version</dt>
              <dd>
                <RouterLink v-if="session.hasRole(...CURRICULUM_ROLES)" class="link" :to="{ name: 'curriculum-programme', params: { name: version.programme }, query: { version: version.version } }">{{ version.label }}</RouterLink>
                <template v-else>{{ version.label }}</template>
              </dd>
            </div>
            <div v-if="version.intake"><dt>Intake</dt><dd>{{ version.intake }}</dd></div>
            <div v-if="version.moved"><dt>Transferred by the Registrar</dt><dd>{{ version.moved.reason }} · {{ formatDate(version.moved.on) }}</dd></div>
          </dl>
          <template v-if="version.newer.length" #footer>
            <EcButton label="Move to a newer version" variant="ghost" size="sm" @click="startMove" />
          </template>
        </EcPanel>

        <EcPanel v-if="record.studies.left_on" :title="record.studies.interrupted_until ? 'Interruption of studies' : 'Termination of studies'">
          <p class="none">
            Last day of attendance {{ formatDate(record.studies.left_on) }}<template v-if="record.studies.interrupted_until"> · re-registration due for {{ record.studies.interrupted_until }}</template><template v-if="record.studies.note"> · {{ record.studies.note }}</template>
          </p>
          <template v-if="record.studies.interrupted_until && session.holds('studies_request')" #footer>
            <EcButton label="Early return" size="sm" :loading="resuming" @click="resume" />
          </template>
        </EcPanel>

        <EcPanel v-if="record.completion" title="Programme completion">
          <p class="none">{{ record.completion.programme }}, {{ formatDate(record.completion.on) }}<template v-if="record.completion.reference"> · {{ record.completion.reference }}</template></p>
          <p v-if="record.completion.summary" class="none">{{ record.completion.summary }}</p>
        </EcPanel>

        <EcPanel v-if="record.standing_note" title="Academic standing">
          <p class="none">{{ record.standing_note }}</p>
        </EcPanel>

        <IssuedDocumentsPanel v-if="sees('results')" :student="record.name" />
      </template>

      <!-- Financial -->
      <template v-if="tab === 'financial'">
        <EcPanel title="Student account" :note="record.owing ? `Balance due ${formatMoney(record.owing)}` : 'No balance due'" flush>
          <table v-if="record.invoices.length" class="ec-table">
            <thead>
              <tr><th>Invoice</th><th>Date</th><th class="num">Amount</th><th class="num">Outstanding</th><th>Status</th></tr>
            </thead>
            <tbody>
              <tr v-for="i in record.invoices" :key="i.name">
                <td>{{ i.name }}</td>
                <td class="ec-nowrap">{{ formatDate(i.posting_date) }}</td>
                <td class="num ec-nowrap">{{ formatMoney(i.grand_total) }}</td>
                <td class="num ec-nowrap">{{ formatMoney(i.outstanding_amount) }}</td>
                <td>{{ i.status }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No invoices issued</p>
        </EcPanel>
        <EcPanel title="Sponsorship and fee payer">
          <dl v-if="record.sponsors.length" class="ec-facts stacked">
            <div v-for="s in record.sponsors" :key="`${s.sponsor_name}-${s.academic_year}`">
              <dt>{{ s.academic_year }}</dt>
              <dd>{{ s.sponsor_name }} · {{ s.cover }}<template v-if="s.amount"> · {{ formatMoney(s.amount) }}</template><template v-if="s.sponsor_reference"> · {{ s.sponsor_reference }}</template></dd>
            </div>
          </dl>
          <p v-else class="none">{{ p.educore_fee_payer ? (p.educore_fee_payer_name || p.educore_fee_payer) : "Not recorded" }}</p>
        </EcPanel>
      </template>

      <!-- Requests and cases -->
      <template v-if="tab === 'requests'">
        <EcPanel v-if="sees('requests')" title="Requests" flush>
          <table v-if="record.requests?.length" class="ec-table">
            <thead>
              <tr><th>Type</th><th>Reference</th><th>Subject</th><th>Date</th><th>Status</th></tr>
            </thead>
            <tbody>
              <tr v-for="q in record.requests" :key="q.name">
                <td>{{ q.kind }}</td>
                <td class="ec-nowrap">
                  <RouterLink v-if="q.route" class="link" :to="{ name: q.route, params: { name: q.name } }">{{ q.name }}</RouterLink>
                  <template v-else>{{ q.name }}</template>
                </td>
                <td>{{ q.what }}</td>
                <td class="ec-nowrap">{{ formatDate(q.on) }}</td>
                <td>{{ q.status }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No requests submitted</p>
        </EcPanel>
        <EcPanel v-if="sees('discipline')" title="Disciplinary cases" flush>
          <table v-if="record.cases?.length" class="ec-table">
            <thead>
              <tr><th>Reference</th><th>Reported</th><th>Charge</th><th>Status</th></tr>
            </thead>
            <tbody>
              <tr v-for="c in record.cases" :key="c.name">
                <td class="ec-nowrap"><RouterLink class="link" :to="{ name: 'disciplinary-case', params: { name: c.name } }">{{ c.name }}</RouterLink></td>
                <td class="ec-nowrap">{{ formatDate(c.reported_on) }}</td>
                <td>{{ c.charge || "Under investigation" }}<span v-if="c.level" class="ec-muted"> · {{ c.level }}</span></td>
                <td>{{ c.status }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No disciplinary cases</p>
        </EcPanel>
      </template>

      <!-- Personal -->
      <template v-if="tab === 'personal'">
        <EcPanel title="Biographical details">
          <dl class="ec-facts">
            <div><dt>Full name</dt><dd>{{ [p.educore_title, record.student_name].filter(Boolean).join(" ") }}</dd></div>
            <div v-if="sees('particulars')"><dt>{{ p.educore_national_id ? "National ID number" : "Passport number" }}</dt><dd>{{ identity || "Not recorded" }}</dd></div>
            <div v-if="record.personal.date_of_birth"><dt>Date of birth</dt><dd>{{ formatDate(record.personal.date_of_birth) }}</dd></div>
            <div v-if="record.personal.gender"><dt>Gender</dt><dd>{{ record.personal.gender }}</dd></div>
            <div v-if="record.personal.nationality"><dt>Nationality</dt><dd>{{ record.personal.nationality }}</dd></div>
            <div v-if="p.educore_home_language"><dt>Home language</dt><dd>{{ p.educore_home_language }}</dd></div>
            <div v-if="p.educore_region_of_origin || p.educore_home_town"><dt>Place of origin</dt><dd>{{ [p.educore_home_town, p.educore_region_of_origin].filter(Boolean).join(", ") }}</dd></div>
            <div v-if="record.joining_date"><dt>Date of first registration</dt><dd>{{ formatDate(record.joining_date) }}</dd></div>
            <div v-if="record.application && sees('particulars')"><dt>Application reference</dt><dd>{{ record.application }}</dd></div>
          </dl>
          <template v-if="record.corrections?.can_correct" #footer>
            <EcButton label="Correct particulars" variant="ghost" size="sm" @click="correcting = true" />
          </template>
        </EcPanel>
        <EcPanel v-if="record.corrections?.history.length" title="Corrections of particulars" flush>
          <table class="ec-table">
            <thead><tr><th>When</th><th>What changed</th><th>Reason</th><th></th></tr></thead>
            <tbody>
              <tr v-for="c in record.corrections.history" :key="c.name">
                <td class="ec-nowrap">{{ formatDate(c.corrected_on.slice(0, 10)) }}<span class="sub-line ec-muted">{{ c.corrected_by_name }}</span></td>
                <td>
                  <div v-for="ch in c.changes" :key="ch.label">{{ ch.label }}: {{ ch.before || "blank" }} → {{ ch.after || "blank" }}</div>
                  <span v-if="c.reissue" class="sub-line reissue">To reissue: {{ c.reissue.split("\n").join("; ") }}</span>
                </td>
                <td>{{ c.reason }}</td>
                <td><a v-if="c.has_document" :href="correctionDocumentUrl(c.name)" target="_blank" rel="noopener">Document</a></td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
        <EcPanel title="Contact details">
          <dl class="ec-facts">
            <div><dt>Email</dt><dd>{{ record.personal.email || "Not recorded" }}</dd></div>
            <div><dt>Mobile</dt><dd>{{ record.personal.mobile || "Not recorded" }}</dd></div>
            <div v-if="p.educore_alternative_phone"><dt>Alternative number</dt><dd>{{ p.educore_alternative_phone }}</dd></div>
            <div v-if="record.personal.address || record.personal.city"><dt>Residential address</dt><dd>{{ [record.personal.address, record.personal.city].filter(Boolean).join(", ") }}</dd></div>
            <div v-if="p.educore_postal_address"><dt>Postal address</dt><dd>{{ p.educore_postal_address }}</dd></div>
          </dl>
        </EcPanel>
        <EcPanel title="Next of kin">
          <dl v-if="record.guardians.length" class="ec-facts stacked">
            <div v-for="g in record.guardians" :key="g.name">
              <dt>{{ g.relation === "Others" ? "Next of kin" : g.relation }}</dt>
              <dd>
                {{ g.name }}<template v-if="g.phone"> · {{ g.phone }}</template><template v-if="g.email"> · {{ g.email }}</template>
                <span class="kin-access">{{ g.sees_records ? "Sees the student's results and fees" : "Next of kin only: the student has not shared their records" }}<template v-if="g.has_login"> · signs in to EduCore</template></span>
                <EcButton
                  v-if="g.sees_records && !g.has_login && g.email && session.hasRole(...GUARDIAN_INVITE_ROLES)"
                  variant="ghost"
                  size="sm"
                  :loading="inviting === g.guardian"
                  @click="invite(g.guardian, g.name)"
                  >Invite to sign in</EcButton
                >
              </dd>
            </div>
          </dl>
          <p v-else class="none ec-muted">Not recorded</p>
        </EcPanel>
        <EcPanel v-if="sees('support')" title="Special support requirements">
          <p class="none">{{ p.educore_disability ? (p.educore_support_needs || "Disability or impairment declared") : "None declared" }}</p>
        </EcPanel>
        <EcPanel
          v-if="record.may_set_accommodations || p.educore_accommodations !== undefined"
          title="Approved accommodations"
          note="Lecturers of the student's modules see this, not the support needs"
        >
          <p class="none">{{ p.educore_accommodations || "None approved" }}</p>
          <template v-if="record.may_set_accommodations" #footer>
            <EcButton :label="p.educore_accommodations ? 'Change accommodations' : 'Add accommodations'" variant="ghost" size="sm" @click="editAccommodations" />
          </template>
        </EcPanel>
        <EcPanel v-if="sees('documents')" title="Admission documents" flush>
          <table v-if="record.documents.length" class="ec-table">
            <tbody>
              <tr v-for="d in record.documents" :key="d.document_type">
                <td><a v-if="d.file_url" :href="d.file_url" target="_blank" rel="noopener">{{ d.document_type }}</a><template v-else>{{ d.document_type }}</template></td>
                <td class="num"><StatusTag kind="document" :value="d.status" /></td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No documents on file</p>
        </EcPanel>
      </template>
    </template>

    <template v-if="record" #aside>
      <EcPanel title="Student profile" class="profile">
        <div class="photo">
          <img v-if="record.photo" :src="record.photo" :alt="`Photograph of ${record.student_name}`" />
          <span v-else class="initials" aria-hidden="true">{{ initials }}</span>
        </div>
        <dl class="ec-facts stacked">
          <div><dt>Student number</dt><dd>{{ record.name }}</dd></div>
          <div v-if="snapshotProgramme"><dt>Programme</dt><dd>{{ snapshotProgramme }}</dd></div>
          <div v-if="record.campus"><dt>Campus</dt><dd>{{ record.campus }}</dd></div>
          <div v-if="record.personal.email"><dt>Email</dt><dd>{{ record.personal.email }}</dd></div>
          <div v-if="record.personal.mobile"><dt>Mobile</dt><dd>{{ record.personal.mobile }}</dd></div>
        </dl>
        <template v-if="record.may_set_photo" #footer>
          <div class="photo-actions">
            <EcButton :label="record.photo ? 'Retake photograph' : 'Take photograph'" size="sm" variant="ghost" @click="camera = true" />
            <label class="upload">
              <input type="file" accept="image/jpeg,image/png" class="sr-only" :disabled="uploading" @change="uploadPhoto" />
              {{ uploading ? "Uploading…" : "Upload file" }}
            </label>
          </div>
          <p v-if="!record.photo" class="ec-muted card-note">A photograph is required to print the student card.</p>
        </template>
      </EcPanel>

      <EcPanel v-if="record.cards" title="Student card" :flush="record.cards.length > 0">
        <table v-if="record.cards.length" class="ec-table">
          <tbody>
            <tr v-for="c in record.cards" :key="c.name">
              <td>
                {{ c.name }}
                <div class="ec-muted">{{ c.academic_year }} · issued {{ formatDate(c.issued_on) }}<template v-if="c.replacement_reason"> · {{ c.replacement_reason }}</template></div>
                <div v-for="(p, i) in c.prints.slice(1)" :key="i" class="ec-muted">Printed again {{ formatDate(p.printed_on) }} by {{ p.printed_by }}: {{ p.reason }}<template v-if="p.fee_invoice"> · fee invoiced</template></div>
              </td>
              <td class="num"><span :class="{ fail: c.status === 'Lost' }">{{ c.status }}</span></td>
            </tr>
          </tbody>
        </table>
        <p v-else class="none ec-muted">No card issued yet</p>
        <template v-if="record.photo && record.enabled && registered" #footer>
          <div class="photo-actions">
            <EcButton :label="printedBefore ? 'Print again' : 'Issue and print card'" :icon="IdCard" size="sm" variant="ghost" :loading="printing" @click="startPrint" />
            <EcButton v-if="activeCard" label="Replace card" size="sm" variant="ghost" @click="(replacing = true), (replaceReason = ''), (replaceLost = true)" />
          </div>
        </template>
      </EcPanel>

      <EcPanel v-if="record.holds.length || record.hold_office" title="Holds" :flush="record.holds.length > 0">
        <table v-if="record.holds.length" class="ec-table">
          <tbody>
            <tr v-for="h in record.holds" :key="h.name">
              <td>
                {{ h.reason }}
                <div class="ec-muted">{{ h.office }} · since {{ formatDate(h.placed_on) }}<template v-if="h.placed_by"> · {{ h.placed_by }}</template></div>
              </td>
              <td class="num">
                <EcButton v-if="h.office === record.hold_office" label="Lift" size="sm" variant="ghost" @click="(lifting = h), (liftNote = '')" />
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="none ec-muted">No active holds. A hold suspends registration, transcripts and graduation until it is lifted.</p>
        <template v-if="record.hold_office" #footer>
          <EcButton label="Place a hold" size="sm" variant="ghost" @click="(placing = true), (holdReason = '')" />
        </template>
      </EcPanel>
    </template>
  </RecordPage>
  <EcModal
    :open="placing"
    title="Place a hold"
    :description="`${record?.student_name ?? ''}: registration, transcripts and graduation wait until ${record?.hold_office === 'Registry' ? 'the Registry' : record?.hold_office} lifts it. The student is told.`"
    @update:open="(v: boolean) => (placing = v)"
  >
    <EcField label="Reason" for="hold-reason" hint="The student sees this">
      <Textarea id="hold-reason" v-model="holdReason" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="placing = false" />
      <EcButton label="Place the hold" :loading="savingHold" :disabled="!holdReason.trim()" @click="placeHold" />
    </template>
  </EcModal>
  <EcModal :open="lifting !== null" title="Lift the hold" :description="lifting?.reason" @update:open="(v: boolean) => !v && (lifting = null)">
    <EcField label="Why it is lifted" for="lift-note">
      <Textarea id="lift-note" v-model="liftNote" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="lifting = null" />
      <EcButton label="Lift the hold" :loading="savingHold" :disabled="!liftNote.trim()" @click="liftHold" />
    </template>
  </EcModal>
  <EcModal :open="moving" title="Move to a newer curriculum version" :description="version ? `Now on ${version.label}` : ''" @update:open="(v: boolean) => (moving = v)">
    <EcField label="Version" for="move-to">
      <Select v-model="moveTo" input-id="move-to" :options="version?.newer ?? []" option-label="label" option-value="name" fluid />
    </EcField>
    <EcField label="Reason" for="move-reason">
      <Textarea id="move-reason" v-model="moveReason" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="moving = false" />
      <EcButton label="Move" variant="primary" :disabled="!moveTo || !moveReason.trim()" :loading="savingMove" @click="move" />
    </template>
  </EcModal>
  <EcModal :open="reprinting" title="Print the card again" :description="`${activeCard?.name ?? ''} has been printed before. The same card is printed again; a reprint past the free ones is invoiced the replacement fee.`" @update:open="(v: boolean) => (reprinting = v)">
    <EcField label="Why print it again" for="reprint-reason">
      <Textarea id="reprint-reason" v-model="reprintReason" rows="2" auto-resize fluid placeholder="Printer jam, faded print" />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="reprinting = false" />
      <EcButton label="Print again" :loading="printing" :disabled="!reprintReason.trim()" @click="printCard(reprintReason.trim())" />
    </template>
  </EcModal>
  <EcModal :open="replacing" title="Replace the student card" :description="`${activeCard?.name ?? ''} is cancelled; the replacement fee, if any, is invoiced to the student's account.`" @update:open="(v: boolean) => (replacing = v)">
    <EcField label="Reason" for="replace-reason">
      <Textarea id="replace-reason" v-model="replaceReason" rows="2" auto-resize fluid />
    </EcField>
    <label class="check"><Checkbox v-model="replaceLost" binary input-id="replace-lost" /> <span>The card was lost (otherwise damaged)</span></label>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="replacing = false" />
      <EcButton label="Replace card" :loading="savingCard" :disabled="!replaceReason.trim()" @click="doReplace" />
    </template>
  </EcModal>
  <EcModal
    :open="editingAccommodations"
    title="Approved accommodations"
    description="What lecturers and invigilators provide, such as 25% extra time in examinations or a reader. Leave out the diagnosis: lecturers see this text."
    @update:open="(v: boolean) => (editingAccommodations = v)"
  >
    <EcField label="Accommodations" for="accommodations" hint="Empty removes them">
      <Textarea id="accommodations" v-model="accommodationsText" rows="3" maxlength="500" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingAccommodations = false" />
      <EcButton label="Save" :loading="savingAccommodations" @click="saveAccommodations" />
    </template>
  </EcModal>
  <CameraCapture v-model:open="camera" :saving="uploading" title="Student photograph" @capture="savePhoto" />
  <CorrectParticularsModal v-if="record?.corrections" v-model:open="correcting" :student="record.name" :corrections="record.corrections" @corrected="(r) => (record = r)" />
    <ReportMisconductModal v-if="record" v-model:open="reporting" :students="[{ student: record.name, student_name: record.student_name }]" />
</template>

<style scoped>
.kin-access {
  display: block;
  margin-top: 0.15rem;
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.alerts {
  padding: 0.85rem 1rem;
  border: 1px solid color-mix(in srgb, var(--ec-warn) 35%, var(--ec-border));
  border-left: 3px solid var(--ec-warn);
  border-radius: var(--ec-radius-sm);
  background: color-mix(in srgb, var(--ec-warn) 7%, var(--ec-surface));
  font-size: 0.875rem;
}
.alerts ul {
  margin: 0.35rem 0 0;
  padding-left: 1.1rem;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
  gap: 0.75rem;
}
.tabs {
  margin-top: 0.25rem;
}
.fail {
  color: var(--ec-danger);
  font-weight: 600;
}
.photo {
  display: grid;
  place-items: center;
  margin-bottom: 1rem;
}
.photo img,
.photo .initials {
  width: 7.5rem;
  height: 9rem;
  border-radius: var(--ec-radius-sm);
  border: 1px solid var(--ec-border);
  object-fit: cover;
}
.photo .initials {
  display: grid;
  place-items: center;
  background: color-mix(in srgb, var(--ec-accent) 10%, var(--ec-surface));
  color: var(--ec-accent);
  font-size: 2rem;
  font-weight: 700;
}
.photo-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}
.check {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  margin-top: 0.75rem;
  font-size: 0.875rem;
}
.card-note {
  margin: 0.5rem 0 0;
  font-size: 0.75rem;
}
.now {
  margin-left: 0.35rem;
  padding: 0.05rem 0.45rem;
  border-radius: 999px;
  background: color-mix(in srgb, var(--ec-accent) 12%, transparent);
  color: var(--ec-accent);
  font-size: 0.6875rem;
  font-weight: 600;
}
.upload {
  color: var(--ec-accent);
  font-size: 0.8125rem;
  font-weight: 600;
  cursor: pointer;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
}
.none {
  margin: 0;
}

.left {
  color: var(--ec-muted);
  font-size: 0.8125rem;
}


.link {
  color: var(--ec-accent);
  font-weight: 600;
  text-decoration: none;
}

.history {
  margin: 0;
  padding: 0;
  list-style: none;
}

.history li {
  display: grid;
  grid-template-columns: 6.5rem 1fr;
  gap: 0.75rem;
  padding: 0.6rem 1rem;
  border-top: 1px solid var(--ec-border);
  font-size: 0.875rem;
}

.history li:first-child {
  border-top: 0;
}

.history .when {
  color: var(--ec-muted);
}

.history .detail {
  display: block;
  font-size: 0.8rem;
}

.h-hold,
.h-end {
  font-weight: 500;
}
.sub-line {
  display: block;
  font-size: 0.75rem;
}
.reissue {
  color: var(--ec-warn);
}
</style>
