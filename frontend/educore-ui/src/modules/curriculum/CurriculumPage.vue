<script setup lang="ts">
import { X } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import MultiSelect from "primevue/multiselect";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { formatDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type Curriculum,
  type CurriculumCourse,
  SEMESTERS,
  type Semester,
  approveVersion,
  discardVersion,
  getCurriculum,
  newVersion,
  recordSenate,
  returnVersion,
  saveCurriculum,
  semesterLabel,
  submitVersion,
  versionLabel,
} from "./api";
import { useUnsavedGuard } from "@/core/guards/unsaved";

/**
 * A programme's curriculum, one panel per year of study, its courses grouped by when they run (Semester 1,
 * Semester 2, the full year) with the credits of each. The curriculum is kept in versions: students follow the version
 * of their intake; the faculty prepares the next version as a draft (a course moves between periods or years with
 * its selects; Save keeps the whole layout) and the Dean approves it.
 */
const props = defineProps<{ name: string; version?: string | null }>();
/** the faculty edits a draft; everyone else, and every other version, is read only */
const editable = computed(() => Boolean(data.value?.can_edit));
const toast = useToast();
const router = useRouter();
const data = ref<Curriculum | null>(null);
const rows = ref<CurriculumCourse[]>([]);
const error = ref("");
const saving = ref(false);

function take(c: Curriculum) {
  data.value = c;
  rows.value = c.courses.map((r) => ({ ...r }));
}
watch(
  () => [props.name, props.version],
  async () => {
    if (data.value && data.value.name === props.name && data.value.version?.name === props.version) return;
    data.value = null;
    error.value = "";
    try {
      take(await getCurriculum(props.name, props.version));
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);

/** after an action: the page shows the version it returned, and the address follows */
function show(c: Curriculum) {
  take(c);
  router.replace({ query: c.version ? { version: c.version.name } : {} });
}
const versionOptions = computed(() =>
  (data.value?.versions ?? []).map((v) => ({ value: v.name, label: `${versionLabel(v)}${v.status === "Approved" ? "" : ` (${v.status.toLowerCase()})`}` })),
);
const chooseVersion = (version: string) => router.replace({ query: { version } });
const followers = (n: number) => (n === 1 ? "1 student follows it" : `${n || "No"} students follow it`);

// the version's own actions: a new draft, submitting it, the Dean's decision
const acting = ref(false);
async function act(run: () => Promise<Curriculum>, done: string) {
  acting.value = true;
  try {
    show(await run());
    toast.add({ severity: "success", summary: done, life: 2500 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    acting.value = false;
  }
}
const rowsToSave = () =>
  rows.value.map(({ course, credits, nqf_level, year, semester, required, prerequisites }) => ({ course, credits, nqf_level, year, semester, required, prerequisites }));

const drafting = ref(false);
const draftIntake = ref<string | null>(null);
const draftChanges = ref("");
function startDraft() {
  draftIntake.value = data.value?.intakes.at(-1) ?? null;
  draftChanges.value = "";
  drafting.value = true;
}
async function createDraft() {
  if (!draftIntake.value) return;
  if (await act(() => newVersion(props.name, draftIntake.value as string, draftChanges.value), "Draft started")) drafting.value = false;
}

const submitting = ref(false);
const submitChanges = ref("");
function startSubmit() {
  submitChanges.value = data.value?.version?.changes ?? "";
  submitting.value = true;
}
async function submitDraft() {
  const version = data.value?.version?.name;
  if (!version) return;
  const ok = await act(async () => {
    await saveCurriculum(version, rowsToSave(), { changes: submitChanges.value });
    return submitVersion(version);
  }, "Submitted to the Dean");
  if (ok) submitting.value = false;
}
async function discard() {
  const version = data.value?.version?.name;
  if (version) await act(() => discardVersion(version), "Draft discarded");
}
async function approve() {
  const version = data.value?.version?.name;
  const body = data.value?.approving_body ?? "Senate";
  if (version) await act(() => approveVersion(version), data.value?.needs_senate ? `Recommended to the ${body}` : "Version approved");
}
// the approving body's resolution, recorded by the Registrar
const recording = ref(false);
const resolution = ref({ reference: "", on: null as Date | null });
function startRecord() {
  resolution.value = { reference: "", on: null };
  recording.value = true;
}
async function storeResolution() {
  const version = data.value?.version?.name;
  const { reference, on } = resolution.value;
  if (!version || !reference.trim() || !on) return;
  if (await act(() => recordSenate(version, reference.trim(), toIsoDate(on)), "Version approved")) recording.value = false;
}
const returning = ref(false);
const returnReason = ref("");
async function sendBack() {
  const version = data.value?.version?.name;
  if (!version || !returnReason.value.trim()) return;
  if (await act(() => returnVersion(version, returnReason.value), "Returned to the faculty")) {
    returning.value = false;
    returnReason.value = "";
  }
}

const key = (r: Pick<CurriculumCourse, "course" | "credits" | "nqf_level" | "year" | "semester" | "required" | "prerequisites">) =>
  `${r.course}|${r.credits}|${r.nqf_level}|${r.year}|${r.semester}|${r.required}|${[...r.prerequisites].sort().join("+")}`;
const changed = computed(() => {
  const saved = (data.value?.courses ?? []).map(key).sort().join(",");
  return saved !== rows.value.map(key).sort().join(",");
});
useUnsavedGuard(changed);

const years = computed(() => {
  const most = Math.max(data.value?.duration ?? 1, ...rows.value.map((r) => r.year));
  return Array.from({ length: most }, (_, i) => i + 1);
});
const inYear = (year: number) => rows.value.filter((r) => r.year === year);
const inPeriod = (year: number, semester: Semester) =>
  inYear(year)
    .filter((r) => r.semester === semester)
    .sort((a, b) => (a.code ?? a.course).localeCompare(b.code ?? b.course));
const credits = (list: CurriculumCourse[]) => list.reduce((sum, r) => sum + (r.credits ?? 0), 0);
const yearNote = (year: number) => {
  const parts = SEMESTERS.map((s) => [s, credits(inPeriod(year, s))] as const)
    .filter(([, c]) => c)
    .map(([s, c]) => `${semesterLabel(s)} ${c}`);
  return `${credits(inYear(year))} credits${parts.length ? ` · ${parts.join(" · ")}` : ""}`;
};

const periodOptions = SEMESTERS.map((s) => ({ value: s, label: semesterLabel(s) }));
const yearOptions = computed(() => years.value.map((y) => ({ value: y, label: `Year ${y}` })));

// adding a course from the catalogue to a year (Semester 1 to start with)
const adding = ref<Record<number, string | null>>({});
const available = computed(() => {
  const taken = new Set(rows.value.map((r) => r.course));
  return (data.value?.catalogue ?? [])
    .filter((c) => !taken.has(c.course))
    .map((c) => ({ value: c.course, label: [c.code, c.course].filter(Boolean).join(" · ") }));
});
function add(year: number) {
  const course = adding.value[year];
  const c = data.value?.catalogue.find((x) => x.course === course);
  if (!c) return;
  rows.value.push({ course: c.course, course_name: c.course, code: c.code, credits: c.credits ?? 0, nqf_level: c.nqf_level, year, semester: "Semester 1", required: true, prerequisites: [] });
  adding.value[year] = null;
}
const remove = (r: CurriculumCourse) => rows.value.splice(rows.value.indexOf(r), 1);

async function save() {
  saving.value = true;
  try {
    if (!data.value?.version) return;
    take(await saveCurriculum(data.value.version.name, rowsToSave()));
    toast.add({ severity: "success", summary: "Curriculum saved", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}
const undo = () => data.value && take(data.value);

// prerequisites: the courses to pass first, chosen in a small dialog
const editingNeeds = ref<CurriculumCourse | null>(null);
const needs = ref<string[]>([]);
const needOptions = computed(() =>
  (data.value?.catalogue ?? [])
    .filter((c) => c.course !== editingNeeds.value?.course)
    .map((c) => ({ value: c.course, label: [c.code, c.course].filter(Boolean).join(" · ") })),
);
function startNeeds(r: CurriculumCourse) {
  editingNeeds.value = r;
  needs.value = [...r.prerequisites];
}
function applyNeeds() {
  if (editingNeeds.value) editingNeeds.value.prerequisites = [...needs.value];
  editingNeeds.value = null;
}

const subtitle = computed(() => {
  const d = data.value;
  return d
    ? [d.code, d.qualification, d.nqf_level ? `NQF ${d.nqf_level}` : "", d.faculty, d.duration ? `${d.duration} years` : ""].filter(Boolean).join(" · ")
    : "";
});
</script>

<template>
  <RecordPage :back="{ to: { name: 'curriculum' }, label: 'Curriculum' }" :title="data?.name" :subtitle="subtitle" :error="error">
    <template v-if="data?.version" #tags><StatusTag kind="curriculum" :value="data.version.status" /></template>
    <template v-if="data">
      <EcPanel :title="data.version ? versionLabel(data.version) : 'No version yet'" flush>
        <template v-if="versionOptions.length > 1" #note>
          <Select
            :model-value="data.version?.name"
            :options="versionOptions"
            option-label="label"
            option-value="value"
            size="small"
            aria-label="Version"
            class="version-pick"
            @update:model-value="chooseVersion"
          />
        </template>
        <dl v-if="data.version" class="version">
          <div>
            <dt>Students</dt>
            <dd>{{ data.version.status === "Approved" || data.version.status === "Superseded" ? followers(data.version.students) : "None until approved" }}</dd>
          </div>
          <div v-if="data.version.changes">
            <dt>What changed</dt>
            <dd>{{ data.version.changes }}</dd>
          </div>
          <div v-if="data.version.prepared_by">
            <dt>Prepared by</dt>
            <dd>{{ data.version.prepared_by }}<template v-if="data.version.submitted_on"> · submitted {{ formatDate(data.version.submitted_on) }}</template></dd>
          </div>
          <div v-if="data.version.recommended_on">
            <dt>Recommended</dt>
            <dd>{{ [data.version.recommended_by, formatDate(data.version.recommended_on)].filter(Boolean).join(" · ") }}</dd>
          </div>
          <div v-if="data.version.senate_reference">
            <dt>{{ data.approving_body }} resolution</dt>
            <dd>{{ [data.version.senate_reference, formatDate(data.version.senate_date)].filter(Boolean).join(" · ") }}</dd>
          </div>
          <div v-if="data.version.approved_on">
            <dt>Approved</dt>
            <dd>{{ [data.version.approved_by, formatDate(data.version.approved_on)].filter(Boolean).join(" · ") }}</dd>
          </div>
          <div v-if="data.version.status === 'Returned' && data.version.review_note">
            <dt>Returned because</dt>
            <dd>{{ data.version.review_note }}</dd>
          </div>
        </dl>
        <p v-else class="ec-muted none">The faculty prepares the first version for the Dean's approval.</p>
        <template v-if="data.can_draft || data.can_submit || data.can_approve || data.can_record_senate" #footer>
          <div class="version-actions">
            <EcButton v-if="data.can_draft" label="New version" variant="secondary" :disabled="acting" @click="startDraft" />
            <template v-if="data.can_submit">
              <EcButton label="Discard draft" variant="ghost" :disabled="acting" @click="discard" />
              <EcButton label="Submit to the Dean" variant="primary" :loading="acting" @click="startSubmit" />
            </template>
            <template v-if="data.can_approve">
              <EcButton label="Return" variant="ghost" :disabled="acting" @click="returning = true" />
              <EcButton :label="data.needs_senate ? `Recommend to the ${data.approving_body}` : 'Approve'" variant="primary" :loading="acting" @click="approve" />
            </template>
            <template v-if="data.can_record_senate">
              <EcButton label="Return" variant="ghost" :disabled="acting" @click="returning = true" />
              <EcButton :label="`Record the ${data.approving_body}'s approval`" variant="primary" :disabled="acting" @click="startRecord" />
            </template>
          </div>
        </template>
      </EcPanel>

      <EcPanel v-for="year in years" :key="year" :title="`Year ${year}`" :note="yearNote(year)" flush>
        <table class="ec-table curriculum">
          <!-- the same widths in every year, so the columns line up from one year to the next -->
          <colgroup>
            <col class="c-code" />
            <col />
            <col class="c-num" />
            <col class="c-num" />
            <col class="c-required" />
            <template v-if="editable">
              <col class="c-period" />
              <col class="c-year" />
              <col class="c-remove" />
            </template>
          </colgroup>
          <thead>
            <tr>
              <th>Code</th>
              <th>Course</th>
              <th class="num">NQF</th>
              <th class="num">Credits</th>
              <th>Required</th>
              <th v-if="editable">Runs in</th>
              <th v-if="editable">Year</th>
              <th v-if="editable" aria-hidden="true"></th>
            </tr>
          </thead>
          <tbody>
            <template v-for="semester in SEMESTERS" :key="semester">
              <template v-if="inPeriod(year, semester).length">
                <tr class="group">
                  <td colspan="3">{{ semesterLabel(semester) }}</td>
                  <td class="num">{{ credits(inPeriod(year, semester)) }}</td>
                  <td :colspan="editable ? 4 : 1"></td>
                </tr>
                <tr v-for="r in inPeriod(year, semester)" :key="r.course">
                  <td class="ec-nowrap">{{ r.code }}</td>
                  <td>
                    {{ r.course_name }}
                    <div v-if="r.prerequisites.length" class="needs">Needs {{ r.prerequisites.join(", ") }} passed</div>
                    <button v-if="editable" type="button" class="needs-edit" @click="startNeeds(r)">{{ r.prerequisites.length ? "Change prerequisites" : "Add a prerequisite" }}</button>
                  </td>
                  <template v-if="editable">
                    <td class="num"><InputNumber v-model="r.nqf_level" :min="1" :max="10" :use-grouping="false" size="small" :aria-label="`NQF level of ${r.course_name}`" @input="(e) => (r.nqf_level = typeof e.value === 'number' ? e.value : null)" class="num-input" fluid /></td>
                    <td class="num"><InputNumber v-model="r.credits" :min="0" :use-grouping="false" size="small" :aria-label="`Credits of ${r.course_name}`" @input="(e) => (r.credits = typeof e.value === 'number' ? e.value : 0)" class="num-input" fluid /></td>
                  </template>
                  <template v-else>
                    <td class="num">{{ r.nqf_level ?? "" }}</td>
                    <td class="num">{{ r.credits }}</td>
                  </template>
                  <td v-if="editable"><Checkbox v-model="r.required" binary :aria-label="`${r.course_name} required`" /></td>
                  <td v-else>{{ r.required ? "Required" : "Elective" }}</td>
                  <template v-if="editable">
                    <td><Select v-model="r.semester" :options="periodOptions" option-label="label" option-value="value" size="small" :aria-label="`When ${r.course_name} runs`" class="period" /></td>
                    <td><Select v-model="r.year" :options="yearOptions" option-label="label" option-value="value" size="small" :aria-label="`Year of ${r.course_name}`" class="year" /></td>
                    <td class="num"><EcButton :icon="X" size="sm" variant="ghost" :aria-label="`Remove ${r.course_name}`" @click="remove(r)" /></td>
                  </template>
                </tr>
              </template>
            </template>
            <tr v-if="!inYear(year).length">
              <td :colspan="editable ? 8 : 5" class="ec-muted">No courses in year {{ year }} yet</td>
            </tr>
          </tbody>
        </table>
        <template v-if="editable" #footer>
          <Select
            v-model="adding[year]"
            :options="available"
            option-label="label"
            option-value="value"
            filter
            placeholder="Add a course"
            size="small"
            :aria-label="`Add a course to year ${year}`"
            class="add"
            @change="add(year)"
          />
        </template>
      </EcPanel>

      <!-- only once something changed -->
      <div v-if="editable && (changed || saving)" class="save-bar">
        <span class="ec-muted">Unsaved changes</span>
        <EcButton label="Undo" variant="ghost" :disabled="saving" @click="undo" />
        <EcButton label="Save" variant="primary" :loading="saving" @click="save" />
      </div>
    </template>
  </RecordPage>

  <EcModal :open="drafting" title="New version" description="Copied from the current version. Students already registered keep theirs." @update:open="(v: boolean) => (drafting = v)">
    <EcField label="From the intake of" for="draft-intake">
      <Select
        v-model="draftIntake"
        input-id="draft-intake"
        :options="data?.intakes ?? []"
        placeholder="Academic year"
        empty-message="Students have started in every academic year set up; the Registrar adds the next one first"
        fluid
      />
    </EcField>
    <EcField label="What changes" for="draft-changes">
      <Textarea id="draft-changes" v-model="draftChanges" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="drafting = false" />
      <EcButton label="Start draft" variant="primary" :disabled="!draftIntake" :loading="acting" @click="createDraft" />
    </template>
  </EcModal>

  <EcModal :open="submitting" title="Submit to the Dean" :description="data?.version ? versionLabel(data.version) : ''" @update:open="(v: boolean) => (submitting = v)">
    <EcField label="What changed" for="submit-changes">
      <Textarea id="submit-changes" v-model="submitChanges" rows="4" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="submitting = false" />
      <EcButton label="Submit" variant="primary" :loading="acting" @click="submitDraft" />
    </template>
  </EcModal>

  <EcModal :open="returning" title="Return to the faculty" :description="data?.version ? versionLabel(data.version) : ''" @update:open="(v: boolean) => (returning = v)">
    <EcField label="What should change" for="return-reason">
      <Textarea id="return-reason" v-model="returnReason" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="returning = false" />
      <EcButton label="Return" variant="primary" :disabled="!returnReason.trim()" :loading="acting" @click="sendBack" />
    </template>
  </EcModal>

  <EcModal
    :open="recording"
    :title="`Record the ${data?.approving_body ?? 'Senate'}'s approval`"
    :description="data?.version ? `${versionLabel(data.version)}. It takes effect from its first intake.` : ''"
    @update:open="(v: boolean) => (recording = v)"
  >
    <div class="pair">
      <EcField label="Resolution" for="senate-ref">
        <InputText id="senate-ref" v-model="resolution.reference" placeholder="e.g. SEN/2026/14" fluid />
      </EcField>
      <EcField label="Meeting date" for="senate-on">
        <DatePicker v-model="resolution.on" input-id="senate-on" date-format="dd-mm-yy" :max-date="new Date()" show-icon fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="recording = false" />
      <EcButton label="Record" variant="primary" :disabled="!resolution.reference.trim() || !resolution.on" :loading="acting" @click="storeResolution" />
    </template>
  </EcModal>

  <EcModal :open="editingNeeds !== null" :title="`Prerequisites: ${editingNeeds?.course_name ?? ''}`" description="Courses to pass first, wherever this course is taught, once the version is approved" @update:open="(v: boolean) => !v && (editingNeeds = null)">
    <EcField label="Courses to pass first" for="needs">
      <MultiSelect v-model="needs" input-id="needs" :options="needOptions" option-label="label" option-value="value" filter display="chip" placeholder="None" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingNeeds = null" />
      <EcButton label="Done" variant="primary" @click="applyNeeds" />
    </template>
  </EcModal>
</template>

<style scoped>
.curriculum {
  table-layout: fixed;
}

.curriculum td {
  vertical-align: middle;
  overflow-wrap: anywhere;
}

.c-code {
  width: 7.5rem;
}

.c-num {
  width: 5.5rem;
}

.c-required {
  width: 7rem;
}

.c-period {
  width: 10.5rem;
}

.c-year {
  width: 9rem;
}

.c-remove {
  width: 3.5rem;
}

.period,
.year,
.num-input {
  width: 100%;
}

.num-input :deep(input) {
  text-align: right;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.needs {
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.needs-edit {
  padding: 0;
  border: 0;
  background: none;
  color: var(--ec-accent);
  font: inherit;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
}

.version {
  display: grid;
  gap: 0.6rem;
  margin: 0;
  padding: 0.9rem 1rem;
}

.version div {
  display: grid;
  grid-template-columns: 9rem 1fr;
  gap: 1rem;
}

.version dt {
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.version dd {
  margin: 0;
  white-space: pre-line;
}

.none {
  margin: 0;
  padding: 0.9rem 1rem;
}

.version-pick {
  width: min(100%, 22rem);
}

.version-actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
  width: 100%;
}

.group td {
  background: var(--ec-surface-muted);
  color: var(--ec-muted);
  font-size: 0.75rem;
  font-weight: 600;
  letter-spacing: 0.02em;
}

.add {
  width: min(100%, 24rem);
  margin-right: auto;
}

.save-bar {
  position: sticky;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  background: var(--ec-surface);
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius);
  box-shadow: 0 -2px 8px rgb(0 0 0 / 0.05);
}

.save-bar .ec-muted {
  margin-right: auto;
}
</style>
