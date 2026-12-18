<script setup lang="ts">
import DatePicker from "primevue/datepicker";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useSession } from "@/core/auth/session";
import { formatDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type ClassOption,
  type MisconductCase,
  type MisconductOverview,
  decideCase,
  getCase,
  getClassStudents,
  getMisconduct,
  getReportClasses,
  investigateCase,
  markSanctionApplied, raiseSanctionAmendment,
  reportCase,
} from "./api";

/**
 * Academic misconduct (educore.academics.integrity): suspected cheating or plagiarism in an assessment, reported by
 * the lecturer, an invigilator, the Examinations Officer or the faculty, decided by the holder of the "Academic
 * misconduct" approval (the Dean by default), with an academic sanction the Examinations Officer applies to results.
 */
type Tab = "decide" | "apply" | "all";
const route = useRoute();
const toast = useToast();
const session = useSession();
const data = ref<MisconductOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("all");
const isStudent = computed(() => session.hasRole("Student") && !session.hasRole("University Staff"));

async function load() {
  try {
    data.value = await getMisconduct(tab.value);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(async () => {
  const wanted = route.query.tab;
  if (wanted === "decide" || wanted === "apply") tab.value = wanted;
  await load();
  if (tab.value === "all" && data.value?.to_decide) {
    tab.value = "decide";
  }
  if (typeof route.query.case === "string") await show(route.query.case);
});
watch(tab, load);

const tabs = computed(() => {
  const d = data.value;
  if (!d) return [];
  const out: { value: Tab; label: string; count?: number }[] = [];
  if (d.to_decide || tab.value === "decide") out.push({ value: "decide", label: "To decide", count: d.to_decide || undefined });
  if (d.is_exams_officer) out.push({ value: "apply", label: "To apply to results", count: d.to_apply || undefined });
  out.push({ value: "all", label: isStudent.value ? "Your cases" : "All cases" });
  return out;
});

function failed(e: unknown) {
  toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
}
function stage(c: MisconductCase) {
  if (c.status === "Decided") return c.applied_on ? `${c.sanction}, applied` : c.sanction ?? "Decided";
  if (c.status === "Dismissed") return "Not responsible";
  return c.status;
}

// --- one case ----------------------------------------------------------------------------------------------------
const current = ref<MisconductCase | null>(null);
const action = ref<"investigate" | "decide" | "apply" | null>(null);
const note = ref("");
const response = ref("");
const finding = ref<"Responsible" | "Not responsible" | null>(null);
const sanction = ref<string | null>(null);
async function show(name: string) {
  try {
    current.value = await getCase(name);
    action.value = null;
  } catch (e) {
    failed(e);
  }
}
function begin(what: "investigate" | "decide" | "apply") {
  note.value = "";
  response.value = current.value?.student_response ?? "";
  finding.value = null;
  sanction.value = null;
  action.value = what;
}
const actReady = computed(() => {
  if (action.value === "investigate") return !!(note.value.trim() || response.value.trim());
  if (action.value === "decide") return !!finding.value && !!note.value.trim() && (finding.value === "Not responsible" || !!sanction.value);
  if (action.value === "apply") return !!note.value.trim();
  return false;
});
async function raiseAmendment() {
  const c = current.value;
  if (!c) return;
  busy.value = true;
  try {
    current.value = await raiseSanctionAmendment(c.name);
    toast.add({ severity: "success", summary: "Result amendment raised for the examination board", life: 3000 });
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
async function act() {
  const c = current.value;
  if (!c || !action.value || !actReady.value) return;
  busy.value = true;
  try {
    if (action.value === "investigate") current.value = await investigateCase(c.name, note.value, response.value);
    else if (action.value === "decide") current.value = await decideCase(c.name, finding.value as string, finding.value === "Responsible" ? sanction.value : null, note.value);
    else current.value = await markSanctionApplied(c.name, note.value);
    toast.add({ severity: "success", summary: action.value === "decide" ? "Decision recorded" : action.value === "apply" ? "Recorded as applied" : "Investigation updated", life: 3000 });
    action.value = null;
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}

// --- reporting a case ----------------------------------------------------------------------------------------------
const reporting = ref(false);
const classes = ref<ClassOption[]>([]);
const students = ref<{ name: string; student_name: string }[]>([]);
const form = ref({ student_group: null as string | null, student: null as string | null, assessment: "", kind: null as string | null, description: "", date: new Date() as Date | null });
async function startReport() {
  try {
    classes.value = await getReportClasses();
  } catch (e) {
    return failed(e);
  }
  form.value = { student_group: null, student: null, assessment: "", kind: null, description: "", date: new Date() };
  reporting.value = true;
}
watch(
  () => form.value.student_group,
  async (group) => {
    form.value.student = null;
    students.value = group ? await getClassStudents(group).catch(() => []) : [];
  },
);
const classOptions = computed(() => classes.value.map((c) => ({ value: c.name, label: `${c.name}, ${c.course_name}` })));
const reportReady = computed(() => {
  const f = form.value;
  return !!(f.student_group && f.student && f.assessment.trim() && f.kind && f.description.trim() && f.date);
});
async function sendReport() {
  const f = form.value;
  if (!reportReady.value) return;
  busy.value = true;
  try {
    const made = await reportCase({
      student: f.student as string,
      student_group: f.student_group as string,
      assessment: f.assessment,
      kind: f.kind as string,
      description: f.description,
      incident_date: toIsoDate(f.date as Date),
    });
    reporting.value = false;
    toast.add({ severity: "success", summary: "Case reported", detail: "The faculty and the Examinations Officer are told.", life: 4000 });
    tab.value = "all";
    await load();
    current.value = made;
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Academic misconduct" subtitle="Suspected cheating or plagiarism in an assessment, decided by the faculty">
      <template v-if="!isStudent" #actions>
        <EcButton label="Report a case" size="sm" @click="startReport" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Cases" />
      <EcPanel :title="tabs.find((t) => t.value === tab)?.label ?? 'Cases'" flush>
        <p v-if="!data.cases.length" class="empty">No cases here.</p>
        <table v-else class="ec-table">
          <thead>
            <tr>
              <th v-if="!isStudent">Student</th>
              <th>Course and assessment</th>
              <th>Suspected of</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in data.cases" :key="c.name">
              <td v-if="!isStudent">{{ c.student_name }}<span class="sub">{{ c.student }}, {{ c.campus }}</span></td>
              <td>{{ c.course_name }}<span class="sub">{{ c.assessment }}, {{ formatDate(c.incident_date) }}</span></td>
              <td>{{ c.kind }}</td>
              <td>{{ stage(c) }}</td>
              <td class="act"><EcButton label="Open" size="sm" variant="ghost" @click="show(c.name)" /></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal
      :open="!!current"
      :title="current ? `${current.student_name}: ${current.course_name}` : ''"
      :description="current ? `${current.kind} in ${current.assessment}, ${formatDate(current.incident_date)}. ${stage(current)}.` : undefined"
      size="lg"
      @update:open="(v: boolean) => !v && (current = null)"
    >
      <div v-if="current" class="form">
        <dl class="facts">
          <dt>Reported by</dt>
          <dd>{{ current.reported_by }}<template v-if="current.reported_on">, {{ formatDate(current.reported_on) }}</template></dd>
          <dt>What happened</dt>
          <dd class="pre">{{ current.description }}</dd>
          <template v-if="current.investigation_note">
            <dt>Investigation</dt>
            <dd class="pre">{{ current.investigation_note }}</dd>
          </template>
          <template v-if="current.student_response">
            <dt>The student's response</dt>
            <dd class="pre">{{ current.student_response }}</dd>
          </template>
          <template v-if="current.finding">
            <dt>Decision</dt>
            <dd>
              {{ current.finding }}<template v-if="current.sanction">: {{ current.sanction }}</template>
              <span class="sub">{{ current.decided_by }}, {{ formatDate(current.decided_on ?? "") }}. {{ current.decision_note }}</span>
            </dd>
          </template>
          <template v-if="current.disciplinary_case">
            <dt>Disciplinary case</dt>
            <dd>{{ current.disciplinary_case }}</dd>
          </template>
          <template v-if="current.to_apply">
            <dt>Results</dt>
            <dd>{{ current.applied_on ? `Applied: ${current.applied_note}` : "Waiting for the Examinations Officer to apply it" }}</dd>
          </template>
        </dl>

        <template v-if="action === 'investigate'">
          <EcField label="What was found" for="amc-note">
            <Textarea id="amc-note" v-model="note" rows="3" auto-resize fluid />
          </EcField>
          <EcField label="The student's response" for="amc-resp" hint="What the student says, in their words">
            <Textarea id="amc-resp" v-model="response" rows="3" auto-resize fluid />
          </EcField>
        </template>
        <template v-else-if="action === 'decide'">
          <EcField label="Finding" for="amc-finding">
            <Select v-model="finding" input-id="amc-finding" :options="['Responsible', 'Not responsible']" fluid />
          </EcField>
          <EcField v-if="finding === 'Responsible'" label="Sanction" for="amc-sanction" hint="Referral opens a disciplinary case for Student Affairs">
            <Select v-model="sanction" input-id="amc-sanction" :options="data?.sanctions ?? []" fluid />
          </EcField>
          <EcField label="Reasons" for="amc-reasons" hint="The student and whoever reported it are told">
            <Textarea id="amc-reasons" v-model="note" rows="3" auto-resize fluid />
          </EcField>
        </template>
        <EcField v-else-if="action === 'apply'" label="How the results were changed" for="amc-applied" hint="For a published result, the result amendment that made the change">
          <InputText id="amc-applied" v-model="note" fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Close" variant="ghost" @click="current = null" />
        <template v-if="!action && current">
          <EcButton v-if="current.can_investigate" label="Record investigation" variant="secondary" @click="begin('investigate')" />
          <EcButton v-if="current.can_decide" label="Decide" @click="begin('decide')" />
          <EcButton v-if="current.can_amend" label="Raise result amendment" :loading="busy" @click="raiseAmendment" />
          <EcButton v-if="current.can_apply" label="Record as applied" @click="begin('apply')" />
        </template>
        <EcButton v-else-if="action" :label="action === 'decide' ? 'Record decision' : action === 'apply' ? 'Record as applied' : 'Save'" :loading="busy" :disabled="!actReady" @click="act" />
      </template>
    </EcModal>

    <EcModal :open="reporting" title="Report academic misconduct" description="The faculty decides it. The student is told a case is open and may respond." size="md" @update:open="(v: boolean) => (reporting = v)">
      <div class="form">
        <Message v-if="!classes.length" severity="warn" :closable="false">You have no classes you can report misconduct in.</Message>
        <EcField label="Class" for="amc-class">
          <Select v-model="form.student_group" input-id="amc-class" :options="classOptions" option-label="label" option-value="value" filter fluid />
        </EcField>
        <EcField label="Student" for="amc-student">
          <Select v-model="form.student" input-id="amc-student" :options="students" option-label="student_name" option-value="name" filter :disabled="!form.student_group" fluid />
        </EcField>
        <EcField label="Assessment" for="amc-assess" hint="For example Assignment 2, or Examination">
          <InputText id="amc-assess" v-model="form.assessment" fluid />
        </EcField>
        <EcField label="Suspected of" for="amc-kind">
          <Select v-model="form.kind" input-id="amc-kind" :options="data?.kinds ?? []" fluid />
        </EcField>
        <EcField label="Happened on" for="amc-date">
          <DatePicker v-model="form.date" input-id="amc-date" :max-date="new Date()" date-format="d M yy" fluid />
        </EcField>
        <EcField label="What happened" for="amc-desc">
          <Textarea id="amc-desc" v-model="form.description" rows="3" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="reporting = false" />
        <EcButton label="Report" :loading="busy" :disabled="!reportReady" @click="sendReport" />
      </template>
    </EcModal>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
.empty {
  margin: 0;
  padding: 1rem;
  font-size: 0.875rem;
}
.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}
.act {
  text-align: right;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.facts {
  display: grid;
  grid-template-columns: 11rem 1fr;
  gap: 0.4rem 1rem;
  margin: 0;
  font-size: 0.875rem;
}
.facts dt {
  color: var(--ec-muted);
}
.facts dd {
  margin: 0;
}
.pre {
  white-space: pre-line;
}
</style>
