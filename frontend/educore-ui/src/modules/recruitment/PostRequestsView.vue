<script setup lang="ts">
import AutoComplete from "primevue/autocomplete";
import Checkbox from "primevue/checkbox";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type Applicant,
  type Draft,
  type Overview,
  type Panel,
  type PostRequest,
  approvePostRequest,
  declinePostRequest,
  getPanel,
  getPostRequests,
  linkVacancy,
  savePostRequest,
  scoreApplicant,
  searchStaff,
  sendPostRequest,
  setPanel,
  supportPostRequest,
  withdrawPostRequest,
} from "./api";

/**
 * Post requests (educore.staff.recruitment): a head of department asks for a new post from the department's
 * workload, the Dean of the faculty supports it and HR approves it, which opens a vacancy for HR to publish. The
 * panel the head names scores the applicants HR shortlists.
 */
type Tab = "mine" | "decide" | "approved" | "panel";
const route = useRoute();
const toast = useToast();
const data = ref<Overview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("mine");

async function load() {
  try {
    data.value = await getPostRequests();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
const tabs = computed(() => {
  const d = data.value;
  if (!d) return [];
  const out: { value: Tab; label: string }[] = [];
  if (d.can_request || d.mine.length) out.push({ value: "mine", label: "My requests" });
  if (d.decide.length) out.push({ value: "decide", label: `To decide (${d.decide.length})` });
  if (d.approved.length) out.push({ value: "approved", label: "Approved posts" });
  if (d.panels.length) out.push({ value: "panel", label: "My panels" });
  return out;
});
onMounted(async () => {
  await load();
  const asked = typeof route.query.tab === "string" ? (route.query.tab as Tab) : null;
  const ok = tabs.value.map((t) => t.value);
  tab.value = asked && ok.includes(asked) ? asked : (ok[0] ?? "mine");
});
const rows = computed<PostRequest[]>(() => {
  const d = data.value;
  if (!d) return [];
  return tab.value === "mine" ? d.mine : tab.value === "decide" ? d.decide : tab.value === "approved" ? d.approved : d.panels;
});

function failed(e: unknown) {
  toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
}
/** only links to the university's own files or to web pages: an applicant writes their CV link */
function safeUrl(url: string | null): string | null {
  if (!url) return null;
  return url.startsWith("/files/") || url.startsWith("/private/files/") || /^https?:\/\//i.test(url) ? url : null;
}
function hours(n: number) {
  return `${Math.round(n * 10) / 10} h`;
}

// --- requesting -------------------------------------------------------------------------------------------------
const editing = ref(false);
const editingName = ref<string | null>(null);
const blank = (): Draft => ({
  department: data.value?.options.departments[0]?.value ?? null,
  designation: null,
  posts: 1,
  employment_type: "Full-time",
  campus: null,
  justification: "",
  duties: "",
  panel: [],
});
const draft = ref<Draft>(blank());
const members = ref<{ user: string; full_name: string; chair: number }[]>([]);
function start(from?: PostRequest) {
  editingName.value = from?.name ?? null;
  draft.value = from
    ? {
        department: from.department,
        designation: from.designation,
        posts: from.posts,
        employment_type: from.employment_type,
        campus: from.campus,
        justification: from.justification ?? "",
        duties: from.duties ?? "",
        panel: [],
      }
    : blank();
  members.value = from ? from.panel.map((m) => ({ ...m })) : [];
  editing.value = true;
}
const gap = computed(() => data.value?.options.departments.find((d) => d.value === draft.value.department)?.shortfall ?? null);
const ready = computed(() => !!draft.value.department && !!draft.value.designation && draft.value.posts > 0 && !!draft.value.justification.trim());

// panel members, picked from staff accounts
const chosen = ref<{ user: string; full_name: string } | null>(null);
const suggestions = ref<{ user: string; full_name: string; label: string }[]>([]);
async function search(event: { query: string }) {
  try {
    suggestions.value = (await searchStaff(event.query)).map((s) => ({ ...s, label: `${s.full_name} (${s.user})` }));
  } catch (e) {
    failed(e);
  }
}
watch(chosen, (picked) => {
  if (picked && typeof picked === "object" && !members.value.some((m) => m.user === picked.user)) {
    members.value.push({ user: picked.user, full_name: picked.full_name, chair: members.value.length ? 0 : 1 });
  }
  if (picked && typeof picked === "object") chosen.value = null;
});
function setChair(user: string, on: boolean) {
  members.value.forEach((m) => (m.chair = on && m.user === user ? 1 : m.user === user ? 0 : on ? 0 : m.chair));
}
const panelOut = () => members.value.map((m) => ({ user: m.user, chair: m.chair }));

async function save(thenSend: boolean) {
  if (!ready.value) return;
  busy.value = true;
  try {
    const saved = await savePostRequest({ ...draft.value, panel: panelOut() }, editingName.value);
    editingName.value = saved.name;
    if (thenSend) {
      await sendPostRequest(saved.name);
      toast.add({ severity: "success", summary: "Sent to the Dean", life: 4000 });
      editing.value = false;
    } else {
      toast.add({ severity: "success", summary: "Draft saved", life: 3000 });
    }
    await load();
    tab.value = "mine";
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
async function withdraw(r: PostRequest) {
  try {
    await withdrawPostRequest(r.name);
    await load();
  } catch (e) {
    failed(e);
  }
}

// --- deciding ---------------------------------------------------------------------------------------------------
const deciding = ref<{ request: PostRequest; yes: boolean } | null>(null);
const note = ref("");
function decide(request: PostRequest, yes: boolean) {
  deciding.value = { request, yes };
  note.value = "";
}
async function confirmDecision() {
  const d = deciding.value;
  if (!d) return;
  busy.value = true;
  try {
    if (!d.yes) await declinePostRequest(d.request.name, note.value);
    else if (d.request.can_support) await supportPostRequest(d.request.name, note.value);
    else await approvePostRequest(d.request.name, note.value);
    toast.add({ severity: "success", summary: d.yes ? (d.request.can_support && d.request.hr_step ? "Sent to HR" : "Post approved") : "Request declined", life: 4000 });
    deciding.value = null;
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}

// --- keeping an approved post: its panel and vacancy -----------------------------------------------------------
const keeping = ref<PostRequest | null>(null);
const vacancy = ref("");
function keep(r: PostRequest) {
  keeping.value = r;
  members.value = r.panel.map((m) => ({ ...m }));
  vacancy.value = r.job_opening ?? "";
}
async function saveKeeping() {
  const r = keeping.value;
  if (!r) return;
  busy.value = true;
  try {
    await setPanel(r.name, panelOut());
    if (r.can_link_vacancy && vacancy.value.trim() && vacancy.value.trim() !== r.job_opening) await linkVacancy(r.name, vacancy.value.trim());
    keeping.value = null;
    toast.add({ severity: "success", summary: "Saved", life: 3000 });
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}

// --- the panel --------------------------------------------------------------------------------------------------
const panel = ref<Panel | null>(null);
const panelFor = ref<PostRequest | null>(null);
async function openPanel(r: PostRequest) {
  panelFor.value = r;
  try {
    panel.value = await getPanel(r.name);
  } catch (e) {
    failed(e);
    panelFor.value = null;
  }
}
const scoring = ref<Applicant | null>(null);
const marks = ref<Record<string, number | null>>({});
const recommendation = ref<string | null>(null);
const comment = ref("");
function score(a: Applicant) {
  scoring.value = a;
  marks.value = Object.fromEntries((panel.value?.criteria ?? []).map((c) => [c, a.mine?.scores[c] ?? null]));
  recommendation.value = a.mine?.recommendation ?? null;
  comment.value = a.mine?.comment ?? "";
}
const scoreReady = computed(() => !!recommendation.value && Object.values(marks.value).every((v) => v !== null && v !== undefined));
async function saveScore() {
  if (!scoring.value || !panelFor.value || !scoreReady.value) return;
  busy.value = true;
  try {
    panel.value = await scoreApplicant(panelFor.value.name, scoring.value.name, marks.value as Record<string, number>, recommendation.value as string, comment.value);
    scoring.value = null;
    toast.add({ severity: "success", summary: "Scores saved", life: 3000 });
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Position requests" subtitle="New posts from a department's workload, decided by the Dean and HR, and the panels that score shortlisted applicants">
      <template v-if="data?.can_request" #actions>
        <EcButton label="Request a post" size="sm" @click="start()" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Position requests" />
      <p v-if="!rows.length" class="empty">{{ tab === "mine" ? "You have not requested a post yet." : "No records at present." }}</p>

      <EcPanel
        v-for="r in rows"
        :key="r.name"
        :title="`${r.posts} × ${r.designation}, ${r.department_label}`"
        :note="`${r.status}${r.requested_on ? `, requested by ${r.requested_by_name} on ${formatDate(r.requested_on)}` : ''}`"
      >
        <dl class="facts">
          <div><dt>Employment</dt><dd>{{ r.employment_type }}{{ r.campus ? `, ${r.campus}` : "" }}</dd></div>
          <div v-if="r.requested_on">
            <dt>Workload ({{ r.semester }} {{ r.academic_year }})</dt>
            <dd>{{ hours(r.shortfall_hours) }} a week short: {{ hours(r.overload_hours) }} above the most of {{ r.max_hours }} h, {{ hours(r.unstaffed_hours) }} of classes with no lecturer</dd>
          </div>
          <div><dt>Why</dt><dd class="pre">{{ r.justification }}</dd></div>
          <div v-if="r.duties"><dt>Covers</dt><dd class="pre">{{ r.duties }}</dd></div>
          <div v-if="r.dean_on"><dt>Dean</dt><dd>Supported by {{ r.dean_by_name }} on {{ formatDate(r.dean_on) }}{{ r.dean_note ? `: ${r.dean_note}` : "" }}</dd></div>
          <div v-if="r.hr_on"><dt>HR</dt><dd>Approved by {{ r.hr_by_name }} on {{ formatDate(r.hr_on) }}{{ r.hr_note ? `: ${r.hr_note}` : "" }}</dd></div>
          <div v-if="r.status === 'Declined'"><dt>Declined</dt><dd>{{ r.declined_note }}</dd></div>
          <div v-if="r.job_opening"><dt>Vacancy</dt><dd>{{ r.job_opening }}</dd></div>
          <div v-if="r.panel.length"><dt>Panel</dt><dd>{{ r.panel.map((m) => (m.chair ? `${m.full_name} (chair)` : m.full_name)).join(", ") }}</dd></div>
        </dl>
        <div class="actions">
          <template v-if="r.can_edit">
            <EcButton label="Withdraw" size="sm" variant="quiet-danger" @click="withdraw(r)" />
            <EcButton label="Continue" size="sm" variant="ghost" @click="start(r)" />
          </template>
          <EcButton v-else-if="r.can_withdraw" label="Withdraw" size="sm" variant="quiet-danger" @click="withdraw(r)" />
          <template v-if="r.can_support || r.can_approve">
            <EcButton label="Decline" size="sm" variant="ghost" @click="decide(r, false)" />
            <EcButton :label="r.can_support ? (r.hr_step ? 'Support' : 'Approve') : 'Approve'" size="sm" @click="decide(r, true)" />
          </template>
          <EcButton v-if="r.can_manage" label="Panel and vacancy" size="sm" variant="ghost" @click="keep(r)" />
          <EcButton v-if="r.status === 'Approved' && (r.on_panel || r.can_manage || tab === 'approved')" label="Applicants" size="sm" variant="secondary" @click="openPanel(r)" />
        </div>
      </EcPanel>
    </template>

    <EcModal :open="editing" title="Request a post" description="The Dean of the faculty decides it first. The department's workload this semester goes with the request." size="lg" @update:open="(v: boolean) => (editing = v)">
      <div v-if="data" class="form">
        <div class="row">
          <EcField label="Department" for="pr-dept">
            <Select v-model="draft.department" input-id="pr-dept" :options="data.options.departments" option-label="label" option-value="value" fluid />
          </EcField>
          <EcField label="Post" for="pr-post">
            <Select v-model="draft.designation" input-id="pr-post" :options="data.options.designations" filter fluid />
          </EcField>
        </div>
        <p v-if="gap" class="say">
          {{ gap.semester }}: {{ hours(gap.shortfall_hours) }} a week short ({{ gap.lecturers_over }} of {{ gap.lecturers }} lecturers above the most, {{ gap.unstaffed_classes }} classes with no lecturer).
          <template v-if="gap.posts">That is about {{ gap.posts }} full {{ gap.posts === 1 ? "post" : "posts" }}.</template>
        </p>
        <div class="row">
          <EcField label="Number of posts" for="pr-n">
            <InputNumber v-model="draft.posts" input-id="pr-n" :min="1" :max="20" fluid />
          </EcField>
          <EcField label="Employment" for="pr-emp">
            <Select v-model="draft.employment_type" input-id="pr-emp" :options="data.options.employment" fluid />
          </EcField>
          <EcField label="Campus (optional)" for="pr-campus">
            <Select v-model="draft.campus" input-id="pr-campus" :options="data.options.campuses" show-clear fluid />
          </EcField>
        </div>
        <EcField label="Why the post is needed" for="pr-why">
          <Textarea id="pr-why" v-model="draft.justification" rows="4" auto-resize fluid />
        </EcField>
        <EcField label="Modules and duties it covers (optional)" for="pr-duties">
          <Textarea id="pr-duties" v-model="draft.duties" rows="3" auto-resize fluid />
        </EcField>
        <EcField label="Shortlisting panel" for="pr-panel" hint="Members of staff who score the shortlisted applicants">
          <AutoComplete v-model="chosen" input-id="pr-panel" :suggestions="suggestions" option-label="label" fluid @complete="search" />
        </EcField>
        <ul v-if="members.length" class="members">
          <li v-for="m in members" :key="m.user">
            <span>{{ m.full_name }}</span>
            <label><Checkbox :model-value="!!m.chair" binary @update:model-value="(v: boolean) => setChair(m.user, v)" /> Chair</label>
            <EcButton label="Remove" size="sm" variant="quiet-danger" @click="members = members.filter((x) => x.user !== m.user)" />
          </li>
        </ul>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="editing = false" />
        <EcButton label="Save draft" variant="secondary" :loading="busy" :disabled="!ready" @click="save(false)" />
        <EcButton label="Send to the Dean" :loading="busy" :disabled="!ready" @click="save(true)" />
      </template>
    </EcModal>

    <EcModal
      :open="!!deciding"
      :title="deciding ? `${deciding.yes ? (deciding.request.can_support && deciding.request.hr_step ? 'Support' : 'Approve') : 'Decline'}: ${deciding.request.designation}, ${deciding.request.department_label}` : ''"
      :description="deciding?.yes ? (deciding.request.can_support && deciding.request.hr_step ? 'It goes to HR to approve.' : 'The head and the panel are told.') : 'The head is told why.'"
      size="sm"
      @update:open="(v: boolean) => !v && (deciding = null)"
    >
      <EcField :label="deciding?.yes ? 'Note (optional)' : 'Why it is declined'" for="pr-note">
        <Textarea id="pr-note" v-model="note" rows="3" auto-resize fluid />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
        <EcButton :label="deciding?.yes ? 'Confirm' : 'Decline'" :variant="deciding?.yes ? 'primary' : 'danger'" :loading="busy" :disabled="!deciding?.yes && !note.trim()" @click="confirmDecision" />
      </template>
    </EcModal>

    <EcModal :open="!!keeping" :title="keeping ? `Panel and vacancy: ${keeping.designation}` : ''" description="New panel members are told. HR shortlists applicants on the vacancy as usual." size="md" @update:open="(v: boolean) => !v && (keeping = null)">
      <div class="form">
        <EcField label="Add a member" for="pk-panel">
          <AutoComplete v-model="chosen" input-id="pk-panel" :suggestions="suggestions" option-label="label" fluid @complete="search" />
        </EcField>
        <ul v-if="members.length" class="members">
          <li v-for="m in members" :key="m.user">
            <span>{{ m.full_name }}</span>
            <label><Checkbox :model-value="!!m.chair" binary @update:model-value="(v: boolean) => setChair(m.user, v)" /> Chair</label>
            <EcButton label="Remove" size="sm" variant="quiet-danger" @click="members = members.filter((x) => x.user !== m.user)" />
          </li>
        </ul>
        <EcField v-if="keeping?.can_link_vacancy" label="Vacancy (Job Opening)" for="pk-vac" hint="Where HR opened the vacancy itself">
          <InputText id="pk-vac" v-model="vacancy" fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="keeping = null" />
        <EcButton label="Save" :loading="busy" @click="saveKeeping" />
      </template>
    </EcModal>

    <EcModal :open="!!panelFor" :title="panel ? `Applicants: ${panel.designation}, ${panel.department}` : 'Applicants'" description="The applicants HR shortlisted on the vacancy." size="lg" @update:open="(v: boolean) => !v && ((panelFor = null), (panel = null))">
      <EcSkeleton v-if="!panel" shape="list" :rows="3" />
      <template v-else>
        <p v-if="!panel.applicants.length" class="empty">No applicants are shortlisted yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr>
              <th>Applicant</th>
              <th v-if="panel.on_panel">Your score</th>
              <th class="num">Average</th>
              <th class="num">Scored</th>
              <th class="num">Recommended</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in panel.applicants" :key="a.name">
              <td>
                {{ a.applicant_name }}
                <span class="sub">
                  <a v-if="safeUrl(a.resume_attachment) || safeUrl(a.resume_link)" :href="(safeUrl(a.resume_attachment) || safeUrl(a.resume_link)) as string" target="_blank" rel="noopener noreferrer">CV</a>
                  {{ a.email_id }}
                </span>
              </td>
              <td v-if="panel.on_panel">{{ a.mine ? `${a.mine.total} / ${a.mine.out_of}, ${a.mine.recommendation}` : "Not scored" }}</td>
              <td class="num">{{ a.average ?? "" }}</td>
              <td class="num">{{ a.scored }} / {{ panel.members.length }}</td>
              <td class="num">{{ a.average === null ? "" : a.recommended }}</td>
              <td class="act"><EcButton v-if="panel.on_panel" :label="a.mine ? 'Change' : 'Score'" size="sm" variant="ghost" @click="score(a)" /></td>
            </tr>
          </tbody>
        </table>
        <template v-for="a in panel.applicants" :key="`s-${a.name}`">
          <div v-if="a.scores.length" class="others">
            <h4>{{ a.applicant_name }}: other members</h4>
            <p v-for="s in a.scores" :key="s.panel_member" class="sub">{{ s.member }}: {{ s.total }} / {{ s.out_of }}, {{ s.recommendation }}{{ s.comment ? `. ${s.comment}` : "" }}</p>
          </div>
        </template>
      </template>
    </EcModal>

    <EcModal :open="!!scoring" :title="scoring ? `Score ${scoring.applicant_name}` : ''" :description="panel ? `Each out of ${panel.scale}.` : ''" size="md" @update:open="(v: boolean) => !v && (scoring = null)">
      <div v-if="panel" class="form">
        <div class="row">
          <EcField v-for="(c, i) in panel.criteria" :key="c" :label="c" :for="`sc-${i}`">
            <InputNumber v-model="marks[c]" :input-id="`sc-${i}`" :min="0" :max="panel.scale" fluid />
          </EcField>
        </div>
        <EcField label="Recommendation" for="sc-rec">
          <Select v-model="recommendation" input-id="sc-rec" :options="data?.options.recommendations ?? []" fluid />
        </EcField>
        <EcField label="Comment (optional)" for="sc-com">
          <Textarea id="sc-com" v-model="comment" rows="3" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="scoring = null" />
        <EcButton label="Save scores" :loading="busy" :disabled="!scoreReady" @click="saveScore" />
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
.sub a {
  margin-right: 0.5rem;
}
.say {
  margin: 0;
  font-size: 0.875rem;
  color: var(--ec-muted);
}
.facts {
  display: grid;
  gap: 0.4rem;
  margin: 0;
  font-size: 0.875rem;
}
.facts div {
  display: grid;
  grid-template-columns: 12rem 1fr;
  gap: 0.5rem;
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
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.4rem;
  margin-top: 0.75rem;
}
.act {
  text-align: right;
  white-space: nowrap;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 0.5rem;
}
.members {
  display: grid;
  gap: 0.4rem;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.875rem;
}
.members li {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}
.members li span {
  flex: 1;
}
.members label {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}
.others {
  margin-top: 0.75rem;
}
.others h4 {
  margin: 0 0 0.25rem;
  font-size: 0.875rem;
}
@media (max-width: 640px) {
  .facts div {
    grid-template-columns: 1fr;
  }
}
</style>
