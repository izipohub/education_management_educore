<script setup lang="ts">
import { Search } from "@lucide/vue";
import IconField from "primevue/iconfield";
import InputIcon from "primevue/inputicon";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useSession } from "@/core/auth/session";
import DataTable, { type Column } from "@/core/ui/DataTable.vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import ExamTimetableTab from "./ExamTimetableTab.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import HistoryImport from "./HistoryImport.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import ModuleSchemes from "./ModuleSchemes.vue";
import {
  AWARD_MEASURES,
  AWARD_YEARS,
  type AwardBand,
  type AwardMeasure,
  type AwardYears,
  type GradePoint,
  type Rules,
  type SheetRow,
  type SheetStatus,
  type SheetsPage,
  ROUNDING,
  type Rounding,
  type SittingClearance,
  getRules,
  listSheets,
  publish,
  saveRules,
} from "./api";

/**
 * Examinations: every class of the year with where its marks stand (with the lecturer, to moderate, to approve,
 * approved, published); a row opens the class's marks. The examinations officer publishes approved results; the
 * Registrar sets the rules.
 */
type Tab = "all" | "Draft" | "Submitted" | "Moderated" | "Approved" | "Published" | "supplementary" | "timetable" | "rules";
/** the page the menu opened: the classes' marks (filtered by the tabs), the examination timetable, or the rules */
type View = "sheets" | "timetable" | "rules";
const props = withDefaults(defineProps<{ view?: View }>(), { view: "sheets" });
const route = useRoute();
const router = useRouter();
const toast = useToast();
const session = useSession();
const LISTS: Tab[] = ["all", "Draft", "Submitted", "Moderated", "Approved", "Published", "supplementary"];
const tab = ref<Tab>(props.view !== "sheets" ? props.view : LISTS.includes(route.query.tab as Tab) ? (route.query.tab as Tab) : "all");
const TITLES: Record<View, [string, string]> = {
  sheets: ["Examinations", "Marks from the lecturers, moderated by the department, approved by the examination board"],
  timetable: ["Examination timetable", "Each class's paper: date, hours, rooms and invigilators"],
  rules: ["Examination rules", "How course results are worked out, set by the Registrar"],
};
const year = ref<string | undefined>((route.query.year as string) || undefined);
const search = ref("");
const page = ref<SheetsPage | null>(null);
const loading = ref(false);
const error = ref("");

let adopting = false;
async function load() {
  loading.value = true;
  error.value = "";
  try {
    page.value = await listSheets(year.value);
    if (!year.value && page.value.academic_year) {
      adopting = true;
      year.value = page.value.academic_year;
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(load);
watch(year, () => {
  if (adopting) {
    adopting = false;
    return;
  }
  void load();
});
watch([tab, year], () => {
  if (props.view === "rules") return;
  void router.replace({ query: { ...(props.view === "sheets" && tab.value !== "all" ? { tab: tab.value } : {}), ...(year.value ? { year: year.value } : {}) } });
});

const matching = computed(() => {
  const q = search.value.trim().toLowerCase();
  return (page.value?.rows ?? []).filter((r) => !q || `${r.code} ${r.course} ${r.lecturers.join(" ")}`.toLowerCase().includes(q));
});
const count = (s: SheetStatus | "Draft") => matching.value.filter((r) => (s === "Draft" ? r.status === "Draft" || r.status === "Not started" : r.status === s)).length;
const tabs = computed(() => [
  { label: "All", value: "all" as Tab, count: matching.value.length },
  { label: "With lecturer", value: "Draft" as Tab, count: count("Draft") },
  { label: "To moderate", value: "Submitted" as Tab, count: count("Submitted") },
  { label: "To approve", value: "Moderated" as Tab, count: count("Moderated") },
  { label: "Approved", value: "Approved" as Tab, count: count("Approved") },
  { label: "Published", value: "Published" as Tab, count: count("Published") },
  { label: "Supplementary", value: "supplementary" as Tab, count: matching.value.filter((r) => r.supp_status === "Open" || r.supp_status === "Submitted" || r.supp_status === "Moderated").length },
]);
const rows = computed(
  () =>
    matching.value.filter((r) =>
      tab.value === "all"
        ? true
        : tab.value === "supplementary"
          ? r.supp_status === "Open" || r.supp_status === "Submitted" || r.supp_status === "Moderated"
          : tab.value === "Draft"
            ? r.status === "Draft" || r.status === "Not started"
            : r.status === tab.value,
    ) as unknown as Record<string, unknown>[],
);
const row = (r: Record<string, unknown>) => r as unknown as SheetRow;
/** a lecturer's assessment plan waiting for the department */
function planToApprove(r: SheetRow) {
  return r.status === "Draft" && r.plan_status === "Proposed";
}
const columns: Column[] = [
  { key: "course", label: "Course" },
  { key: "campus", label: "Campus", wide: true },
  { key: "lecturers", label: "Lecturers", wide: true },
  { key: "students", label: "Students", align: "right", wide: true },
  { key: "pass_rate", label: "Pass rate", align: "right" },
  { key: "status", label: "Status" },
];

// publishing every approved class at once
const approved = computed(() => (page.value?.rows ?? []).filter((r) => r.status === "Approved").map((r) => r.group));
const publishing = ref(false);
async function publishAll() {
  publishing.value = true;
  try {
    const { published } = await publish(approved.value);
    toast.add({ severity: "success", summary: `${published} classes' results published`, life: 3000 });
    await load();
  } catch (e) {
    toast.add({ severity: "error", summary: "Not published", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    publishing.value = false;
  }
}

// the rules (Registrar)
const rules = ref<(Rules & { grading_scales: string[]; can_edit: boolean }) | null>(null);
const form = reactive({
  ca_weight: 50,
  exam_admission_ca: 40,
  exam_subminimum: 0,
  rounding: "Half up" as Rounding,
  min_attendance: 0,
  attendance_bars_exam: 0 as 0 | 1,
  pass_mark: 50,
  supplementary_from: 45,
  supplementary_cap: 50,
  supplementary_after_special: 1 as 0 | 1,
  remark_days: 10,
  ca_close_days: 3,
  supp_moderation: 1 as 0 | 1,
  recognition_cap: 50,
  probation_share: 50,
  grading_scale: "" as string | null,
  students_see_scores: 1 as 0 | 1,
  award_measure: "Average mark" as AwardMeasure,
  award_years: "All years" as AwardYears,
  award_counts_fails: 0 as 0 | 1,
  sitting_clearance: "Shown" as SittingClearance | null,
  exam_permits: 0 as 0 | 1,
  permit_days_before: 7,
});
// the classes of an award and the points of each grade: lists, edited apart from the rest
const awardBands = ref<AwardBand[]>([]);
const gradePoints = ref<GradePoint[]>([]);
const SITTING: { value: SittingClearance; label: string }[] = [
  { value: "Shown", label: "Shown, nobody barred" },
  { value: "Required", label: "Required to sit" },
  { value: "Not checked", label: "Not checked" },
];
function takeRules(r: NonNullable<typeof rules.value>) {
  rules.value = r;
  Object.assign(form, r);
  awardBands.value = r.award_bands.map((b) => ({ ...b }));
  gradePoints.value = r.grade_points.map((p) => ({ ...p }));
}
watch(
  tab,
  async (t) => {
    if (t !== "rules" || rules.value) return;
    takeRules(await getRules());
  },
  { immediate: true },
);
const listsChanged = computed(
  () => Boolean(rules.value) && (JSON.stringify(awardBands.value) !== JSON.stringify(rules.value!.award_bands) || JSON.stringify(gradePoints.value) !== JSON.stringify(rules.value!.grade_points)),
);
const rulesChanged = computed(() => Boolean(rules.value) && (listsChanged.value || (Object.keys(form) as (keyof typeof form)[]).some((k) => form[k] !== rules.value![k])));
const savingRules = ref(false);
async function saveTheRules() {
  savingRules.value = true;
  try {
    takeRules(await saveRules({ ...form, award_bands: awardBands.value, grade_points: gradePoints.value }));
    toast.add({ severity: "success", summary: "Rules saved", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    savingRules.value = false;
  }
}
</script>

<template>
  <section class="list-page">
    <PageHeader :title="TITLES[view][0]" :subtitle="TITLES[view][1]">
      <template v-if="view !== 'rules'" #actions>
        <EcButton v-if="view === 'sheets' && page?.can_publish && approved.length" :label="`Publish ${approved.length} approved`" variant="primary" :loading="publishing" @click="publishAll" />
        <Select v-model="year" :options="page?.academic_years ?? []" placeholder="Year" aria-label="Academic year" size="small" class="year" />
      </template>
      <EcTabs v-if="view === 'sheets'" v-model="tab" :tabs="tabs" label="Status" class="tabs" />
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <ExamTimetableTab v-if="tab === 'timetable'" :year="year" />

    <div v-else-if="tab === 'rules'" class="rules">
      <template v-if="rules">
        <EcPanel title="Final mark" :note="rules.can_edit ? undefined : 'Set by the Registrar'">
          <SettingRow label="Continuous assessment weight" help="The rest is the examination" for="caw">
            <InputNumber v-model="form.ca_weight" input-id="caw" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Continuous assessment for examination admission" for="adm">
            <InputNumber v-model="form.exam_admission_ca" input-id="adm" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Examination sub-minimum" help="The examination mark needed to pass, whatever the CA. 0: none" for="submin">
            <InputNumber v-model="form.exam_subminimum" input-id="submin" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Rounding of the final mark" help="Half up: 49.5 is 50" for="rounding">
            <Select v-model="form.rounding" input-id="rounding" :options="ROUNDING" option-label="label" option-value="value" :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Minimum class attendance" help="Students below it are flagged. 0: none" for="att">
            <InputNumber v-model="form.min_attendance" input-id="att" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Attendance below the minimum bars the examination" help="Decided when the lecturer closes the CA" for="att-bars">
            <ToggleSwitch
              :model-value="Boolean(form.attendance_bars_exam)"
              input-id="att-bars"
              :disabled="!rules.can_edit || !form.min_attendance"
              @update:model-value="(v: boolean) => (form.attendance_bars_exam = v ? 1 : 0)"
            />
          </SettingRow>
          <SettingRow label="Fee clearance to sit" help="Shown: students and the office see who owes or has a hold. Required: they may not sit unless the office allows a paper" for="sit-clear">
            <Select v-model="form.sitting_clearance" input-id="sit-clear" :options="SITTING" option-label="label" option-value="value" :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Students print an examination permit" help="Off: the student card is enough" for="permits">
            <ToggleSwitch
              :model-value="Boolean(form.exam_permits)"
              input-id="permits"
              :disabled="!rules.can_edit"
              @update:model-value="(v: boolean) => (form.exam_permits = v ? 1 : 0)"
            />
          </SettingRow>
          <SettingRow v-if="form.exam_permits" label="Permit printable from" help="Days before the session's first day" for="permit-days">
            <InputNumber v-model="form.permit_days_before" input-id="permit-days" :min="0" suffix=" days" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Pass mark" for="pass">
            <InputNumber v-model="form.pass_mark" input-id="pass" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Supplementary examination from" help="Up to the pass mark" for="supp">
            <InputNumber v-model="form.supplementary_from" input-id="supp" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Highest mark after a supplementary" for="supp-cap">
            <InputNumber v-model="form.supplementary_cap" input-id="supp-cap" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="A special examination in the supplementary band earns a supplementary" for="after-special">
            <ToggleSwitch
              :model-value="Boolean(form.supplementary_after_special)"
              input-id="after-special"
              :disabled="!rules.can_edit"
              @update:model-value="(v: boolean) => (form.supplementary_after_special = v ? 1 : 0)"
            />
          </SettingRow>
          <SettingRow label="Second sittings are moderated" help="The department moderates supplementary and special examination marks and the external examiner reviews them before the board. Off: they go straight to the board" for="supp-mod">
            <ToggleSwitch
              :model-value="Boolean(form.supp_moderation)"
              input-id="supp-mod"
              :disabled="!rules.can_edit"
              @update:model-value="(v: boolean) => (form.supp_moderation = v ? 1 : 0)"
            />
          </SettingRow>
          <SettingRow label="Days to ask for a re-mark or appeal" help="After the results are published. 0: no limit" for="remark">
            <InputNumber v-model="form.remark_days" input-id="remark" :min="0" :max="365" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Days before the examination the CA closes" help="It closes by itself if every CA mark is in, and lecturers are reminded until then. 0: the lecturer closes it" for="ca-close">
            <InputNumber v-model="form.ca_close_days" input-id="ca-close" :min="0" :max="60" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Students see their assessment scores as marked" help="Off: once the results are published" for="see-scores">
            <ToggleSwitch
              :model-value="Boolean(form.students_see_scores)"
              input-id="see-scores"
              :disabled="!rules.can_edit"
              @update:model-value="(v: boolean) => (form.students_see_scores = v ? 1 : 0)"
            />
          </SettingRow>
        </EcPanel>
        <EcPanel title="Grades and standing">
          <SettingRow label="Grading scale" for="scale">
            <Select v-model="form.grading_scale" input-id="scale" :options="rules.grading_scales" :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <dl class="bands">
            <div v-for="b in rules.bands" :key="b.grade"><dt>{{ b.grade }}</dt><dd>from {{ b.from }}</dd></div>
          </dl>
          <SettingRow label="Credits failed for probation" help="Share of the year's credits" for="prob">
            <InputNumber v-model="form.probation_share" input-id="prob" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Most of a programme by exemption or credit transfer" help="Share of the programme's credits. 0: no limit" for="rec-cap">
            <InputNumber v-model="form.recognition_cap" input-id="rec-cap" :min="0" :max="100" suffix=" %" show-buttons :disabled="!rules.can_edit" fluid />
          </SettingRow>
        </EcPanel>
        <EcPanel title="Classification of awards" :note="rules.can_edit ? undefined : 'Set by the Registrar'">
          <SettingRow label="Classify awards by" help="The credit-weighted average final mark, or the grade point average" for="award-measure">
            <Select v-model="form.award_measure" input-id="award-measure" :options="[...AWARD_MEASURES]" :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Years that count" for="award-years">
            <Select v-model="form.award_years" input-id="award-years" :options="[...AWARD_YEARS]" :disabled="!rules.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Failed attempts count" help="As in a cumulative GPA. Off: only each module's passing result" for="award-fails">
            <ToggleSwitch
              :model-value="Boolean(form.award_counts_fails)"
              input-id="award-fails"
              :disabled="!rules.can_edit"
              @update:model-value="(v: boolean) => (form.award_counts_fails = v ? 1 : 0)"
            />
          </SettingRow>
          <div class="list-edit">
            <h4>Classes <span class="ec-muted">from the lowest {{ form.award_measure === "GPA" ? "GPA" : "average" }}. None: awards are not classified</span></h4>
            <div v-for="(b, i) in awardBands" :key="i" class="list-row">
              <InputText v-model="b.class_name" :aria-label="`Class ${i + 1}`" placeholder="Class" :disabled="!rules.can_edit" />
              <InputNumber v-model="b.lowest" :aria-label="`Class ${i + 1} from`" :min="0" :max="form.award_measure === 'GPA' ? 10 : 100" :max-fraction-digits="2" :disabled="!rules.can_edit" />
              <EcButton v-if="rules.can_edit" label="Remove" variant="ghost" size="sm" @click="awardBands.splice(i, 1)" />
            </div>
            <EcButton v-if="rules.can_edit" label="Add a class" variant="ghost" size="sm" @click="awardBands.push({ class_name: '', lowest: 0 })" />
          </div>
          <div class="list-edit">
            <h4>Grade points <span class="ec-muted">for the GPA</span></h4>
            <div v-for="(p, i) in gradePoints" :key="i" class="list-row">
              <InputText v-model="p.grade" :aria-label="`Grade ${i + 1}`" placeholder="Grade" :disabled="!rules.can_edit" />
              <InputNumber v-model="p.points" :aria-label="`Grade ${i + 1} points`" :min="0" :max="10" :max-fraction-digits="2" :disabled="!rules.can_edit" />
              <EcButton v-if="rules.can_edit" label="Remove" variant="ghost" size="sm" @click="gradePoints.splice(i, 1)" />
            </div>
            <EcButton v-if="rules.can_edit" label="Add a grade" variant="ghost" size="sm" @click="gradePoints.push({ grade: '', points: 0 })" />
          </div>
        </EcPanel>
        <ModuleSchemes :rules="rules" />
        <HistoryImport v-if="session.holds('recognition')" />
        <div v-if="rules.can_edit && rulesChanged" class="save-bar">
          <span class="ec-muted">Unsaved changes</span>
          <EcButton label="Undo" variant="ghost" @click="takeRules(rules)" />
          <EcButton label="Save" variant="primary" :loading="savingRules" @click="saveTheRules" />
        </div>
      </template>
      <p class="ec-muted types-link">Each faculty's assessment types are on <RouterLink :to="{ name: 'assessment-types' }">Assessment types</RouterLink>.</p>
    </div>

    <DataTable
      v-else
      :columns="columns"
      :rows="rows"
      row-key="group"
      :to="(r) => ({ name: 'mark-sheet', params: { group: String(r.group) }, query: route.query })"
      :loading="loading"
      noun="classes"
      empty-title="No classes here"
    >
      <template #toolbar>
        <IconField class="search">
          <InputIcon><Search :size="15" /></InputIcon>
          <InputText v-model="search" placeholder="Course, code or lecturer" aria-label="Search" fluid size="small" />
        </IconField>
      </template>
      <template #cell-course="{ row: r }">
        <span class="who">{{ row(r).course }}</span>
        <span class="sub">{{ row(r).code }}</span>
      </template>
      <template #cell-campus="{ row: r }">{{ row(r).campus?.replace(" Campus", "") }}</template>
      <template #cell-lecturers="{ row: r }">{{ row(r).lecturers.join(", ") }}</template>
      <template #cell-pass_rate="{ row: r }">{{ row(r).pass_rate !== null ? `${row(r).pass_rate}%` : "" }}</template>
      <template #cell-status="{ row: r }">
        <StatusTag kind="marks" :value="row(r).status" />
        <span v-if="planToApprove(row(r))" class="sub">Assessment plan to approve</span>
        <span v-if="row(r).supp_status === 'Submitted'" class="sub">{{ page?.supp_moderation ? "Supplementary to moderate" : "Supplementary to publish" }}</span>
        <span v-else-if="row(r).supp_status === 'Moderated'" class="sub">Supplementary to publish</span>
        <span v-else-if="row(r).supp_status === 'Open'" class="sub">Supplementary with lecturer</span>
      </template>
    </DataTable>
  </section>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
}

.tabs {
  flex: 1;
}

.year {
  width: 7.5rem;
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
}

.rules {
  display: grid;
  gap: 1rem;
  max-width: 52rem;
}

.types-link {
  margin: 0;
  font-size: 0.875rem;
}

.types-link a {
  color: var(--ec-accent);
  font-weight: 600;
}

.bands {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1.25rem;
  margin: 0.25rem 0 0.9rem;
  padding: 0.75rem 0.9rem;
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface-muted);
  font-size: 0.85rem;
}

.bands div {
  display: flex;
  gap: 0.35rem;
}

.bands dt {
  font-weight: 700;
}

.bands dd {
  margin: 0;
  color: var(--ec-muted);
}

.list-edit {
  padding: 12px 16px;
  border-top: 1px solid var(--ec-border);
}
.list-edit h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
}
.list-edit h4 .ec-muted {
  font-weight: 400;
}
.list-row {
  display: grid;
  grid-template-columns: 1fr 140px auto;
  gap: 8px;
  align-items: center;
  margin-bottom: 6px;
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
