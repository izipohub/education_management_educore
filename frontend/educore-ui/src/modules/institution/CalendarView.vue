<script setup lang="ts">
import { ChevronLeft, ChevronRight, Pencil } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { fromIsoDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSegmented from "@/core/ui/EcSegmented.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type CalendarDate,
  type CalendarYear,
  type Category,
  MODES,
  cancelDate,
  getYear,
  holidayCountries,
  importHolidays,
  monthOf,
  saveDate,
  saveYear,
  when,
} from "./calendar";

/**
 * The university calendar for an academic year, month by month: the semesters, registration and examinations (kept
 * on their own screens), committee meetings (staff only) and the university's own dates, which the Registrar keeps
 * here with the academic year and its semesters.
 */
const toast = useToast();
const data = ref<CalendarYear | null>(null);
const loading = ref(true);
const error = ref("");
const category = ref<Category | null>(null);

async function load(year?: string | null) {
  loading.value = true;
  try {
    data.value = await getYear(year);
    showMonth(data.value);
    error.value = "";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(() => load());

const LABELS: Record<Category, string> = {
  Holiday: "Holidays",
  Teaching: "Semesters",
  Registration: "Registration",
  Examinations: "Examinations",
  Graduation: "Graduation",
  Meeting: "Meetings",
  Other: "University dates",
};
const categoryOptions = computed(() =>
  (data.value?.categories ?? []).filter((c) => data.value?.staff || c !== "Meeting").map((c) => ({ value: c, label: LABELS[c] })),
);
const shown = computed(() => (data.value?.dates ?? []).filter((d) => !category.value || d.category === category.value));
const months = computed(() => {
  const groups: { month: string; dates: CalendarDate[] }[] = [];
  for (const d of shown.value) {
    const month = monthOf(d.starts_on);
    const last = groups[groups.length - 1];
    if (last && last.month === month) last.dates.push(d);
    else groups.push({ month, dates: [d] });
  }
  return groups;
});
const past = (d: CalendarDate) => (d.ends_on ?? d.starts_on) < (data.value?.today ?? "");
const short = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const subtitle = computed(() =>
  (data.value?.semesters ?? []).map((s) => `${s.term_name}: ${short.format(fromIsoDate(s.starts_on))} to ${short.format(fromIsoDate(s.ends_on))}`).join(" · ") ||
  "The university's dates for the academic year",
);
const SOURCES: Record<string, string> = {
  term: "Academic year",
  registration: "Registration setup",
  examinations: "Examination timetable",
  meeting: "Committees",
};
function detail(d: CalendarDate) {
  return [d.notes, d.no_classes && d.category !== "Holiday" ? "No classes" : "", d.draft ? "Not yet published to students" : "", d.source === "event" && d.for_students === false ? "Staff only" : ""]
    .filter(Boolean)
    .join(" · ");
}

// the month view: a grid of weeks, Monday first; remembered on this browser
type View = "list" | "month";
const VIEW_KEY = "ec-calendar-view";
const view = ref<View>((() => {
  try {
    return localStorage.getItem(VIEW_KEY) === "month" ? "month" : "list";
  } catch {
    return "list";
  }
})());
watch(view, (v) => {
  try {
    localStorage.setItem(VIEW_KEY, v);
  } catch {
    // private browsing: for this visit
  }
});
const views = [
  { value: "list" as View, label: "List" },
  { value: "month" as View, label: "Month" },
];
const month = ref(new Date());
const iso = (d: Date) => toIsoDate(d);
const firstOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), 1);
function showMonth(y: CalendarYear | null) {
  if (!y?.starts_on || !y.ends_on) return;
  const today = y.today;
  month.value = firstOf(fromIsoDate(today >= y.starts_on && today <= y.ends_on ? today : y.starts_on));
}
const bounds = computed(() => {
  const d = data.value;
  if (!d?.starts_on || !d.ends_on) return null;
  const first = [d.starts_on, ...d.dates.map((x) => x.starts_on)].sort()[0]!;
  return { min: firstOf(fromIsoDate(first)), max: new Date(fromIsoDate(d.ends_on).getFullYear(), 11, 1) };
});
const canStep = (step: number) => {
  const b = bounds.value;
  if (!b) return false;
  const next = new Date(month.value.getFullYear(), month.value.getMonth() + step, 1);
  return next >= b.min && next <= b.max;
};
function step(by: number) {
  if (canStep(by)) month.value = new Date(month.value.getFullYear(), month.value.getMonth() + by, 1);
}
const monthTitle = computed(() => monthOf(iso(month.value)));
/** a date shown on a day: a long span (a semester) only on its first and last day */
function onDay(day: string) {
  return shown.value
    .filter((d) => d.starts_on <= day && day <= (d.ends_on ?? d.starts_on))
    .flatMap((d) => {
      const days = d.ends_on ? (fromIsoDate(d.ends_on).getTime() - fromIsoDate(d.starts_on).getTime()) / 86400000 + 1 : 1;
      if (days <= 14) return [{ date: d, label: d.title }];
      if (day === d.starts_on) return [{ date: d, label: `${d.title} starts` }];
      if (day === d.ends_on) return [{ date: d, label: `${d.title} ends` }];
      return [];
    });
}
const weeks = computed(() => {
  const first = firstOf(month.value);
  const start = new Date(first);
  start.setDate(first.getDate() - ((first.getDay() + 6) % 7));
  const rows: { iso: string; day: number; inMonth: boolean; items: ReturnType<typeof onDay> }[][] = [];
  const cursor = new Date(start);
  do {
    const week = [];
    for (let i = 0; i < 7; i++) {
      const day = iso(cursor);
      week.push({ iso: day, day: cursor.getDate(), inMonth: cursor.getMonth() === first.getMonth(), items: onDay(day) });
      cursor.setDate(cursor.getDate() + 1);
    }
    rows.push(week);
  } while (cursor.getMonth() === first.getMonth());
  return rows;
});
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MAX_PER_DAY = 3;
function openItem(d: CalendarDate) {
  if (data.value?.can_edit && d.source === "event") startDate(d);
}

const saving = ref(false);
async function run(action: () => Promise<CalendarYear>, done: string): Promise<boolean> {
  saving.value = true;
  try {
    data.value = await action();
    toast.add({ severity: "success", summary: done, life: 2500 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    saving.value = false;
  }
}

// a date of the university's own
const editing = ref<string | null | undefined>(undefined); // undefined: closed; null: new
const form = ref({
  title: "",
  category: "Other" as Category,
  starts_on: null as Date | null,
  ends_on: null as Date | null,
  no_classes: false,
  for_students: true,
  notes: "",
  campus: null as string | null,
  mode_of_study: null as string | null,
});
const ownCategories = computed(() => (data.value?.categories ?? []).filter((c) => !["Teaching", "Registration", "Examinations", "Meeting"].includes(c)).map((c) => ({ value: c, label: c === "Other" ? "University date" : c })));
function startDate(d?: CalendarDate) {
  form.value = {
    title: d?.title ?? "",
    category: d?.category ?? "Other",
    starts_on: d ? fromIsoDate(d.starts_on) : null,
    ends_on: d?.ends_on ? fromIsoDate(d.ends_on) : null,
    no_classes: d?.no_classes ?? false,
    for_students: d?.for_students ?? true,
    notes: d?.notes ?? "",
    campus: d?.campus ?? null,
    mode_of_study: d?.mode_of_study ?? null,
  };
  editing.value = d ? d.name : null;
}
async function storeDate() {
  const f = form.value;
  const year = data.value?.academic_year;
  if (!year || !f.title.trim() || !f.starts_on) return;
  const values = {
    title: f.title,
    category: f.category,
    starts_on: toIsoDate(f.starts_on),
    ends_on: f.ends_on ? toIsoDate(f.ends_on) : "",
    no_classes: f.category === "Holiday" || f.no_classes,
    for_students: f.for_students,
    notes: f.notes,
    campus: f.campus,
    mode_of_study: f.mode_of_study,
  };
  if (await run(() => saveDate(year, editing.value ?? null, values), "Date saved")) editing.value = undefined;
}
// the country's public holidays added to the year, each once
const importing = ref(false);
const countries = ref<{ code: string; name: string; subdivisions: string[] }[]>([]);
const country = ref<string | null>(null);
const subdivision = ref<string | null>(null);
const subdivisions = computed(() => countries.value.find((c) => c.code === country.value)?.subdivisions ?? []);
async function startImport() {
  importing.value = true;
  if (!countries.value.length) countries.value = await holidayCountries().catch(() => []);
  country.value = countries.value[0]?.code ?? null;
  subdivision.value = null;
}
async function storeImport() {
  const year = data.value?.academic_year;
  if (!year || !country.value) return;
  let added = 0;
  const ok = await run(async () => {
    const out = await importHolidays(year, country.value!, subdivision.value);
    added = out.holidays_added;
    return out;
  }, "Public holidays added");
  if (ok) {
    importing.value = false;
    if (!added) toast.add({ severity: "info", summary: "Nothing new", detail: "Every public holiday is on the calendar already", life: 3500 });
  }
}
// a date that will not happen: kept on record, off the calendar
async function cancelIt() {
  const year = data.value?.academic_year;
  if (year && editing.value && (await run(() => cancelDate(year, editing.value as string), "Date cancelled"))) editing.value = undefined;
}

// the academic year and its semesters
const editingYear = ref(false);
const yearForm = ref({ name: "", starts_on: null as Date | null, ends_on: null as Date | null, semesters: [] as { term_name: string; starts_on: Date | null; ends_on: Date | null }[] });
function startYear(next: boolean) {
  const d = data.value;
  if (next || !d?.academic_year) {
    const last = Number(d?.years[d.years.length - 1] ?? new Date().getFullYear()) + 1;
    yearForm.value = {
      name: String(last),
      starts_on: fromIsoDate(`${last}-02-01`),
      ends_on: fromIsoDate(`${last}-11-30`),
      semesters: [
        { term_name: "Semester 1", starts_on: fromIsoDate(`${last}-02-01`), ends_on: fromIsoDate(`${last}-06-30`) },
        { term_name: "Semester 2", starts_on: fromIsoDate(`${last}-07-01`), ends_on: fromIsoDate(`${last}-11-30`) },
      ],
    };
  } else {
    yearForm.value = {
      name: d.academic_year,
      starts_on: d.starts_on ? fromIsoDate(d.starts_on) : null,
      ends_on: d.ends_on ? fromIsoDate(d.ends_on) : null,
      semesters: d.semesters.map((s) => ({ term_name: s.term_name, starts_on: fromIsoDate(s.starts_on), ends_on: fromIsoDate(s.ends_on) })),
    };
  }
  editingYear.value = true;
}
const isNewYear = computed(() => !data.value?.years.includes(yearForm.value.name));
const yearReady = computed(() => {
  const y = yearForm.value;
  return Boolean(y.name.trim() && y.starts_on && y.ends_on && y.semesters.every((s) => s.term_name.trim() && s.starts_on && s.ends_on));
});
async function storeYear() {
  const y = yearForm.value;
  if (!yearReady.value || !y.starts_on || !y.ends_on) return;
  const semesters = y.semesters.map((s) => ({ term_name: s.term_name, starts_on: toIsoDate(s.starts_on as Date), ends_on: toIsoDate(s.ends_on as Date) }));
  if (await run(() => saveYear(y.name.trim(), toIsoDate(y.starts_on as Date), toIsoDate(y.ends_on as Date), semesters), "Academic year saved")) editingYear.value = false;
}
</script>

<template>
  <section class="list-page">
    <PageHeader :title="data?.academic_year ? `Calendar ${data.academic_year}` : 'Calendar'" :subtitle="subtitle">
      <template #actions>
        <Select
          v-if="data && data.years.length > 1"
          :model-value="data.academic_year"
          :options="data.years"
          size="small"
          aria-label="Academic year"
          class="year"
          @update:model-value="(y: string) => load(y)"
        />
        <template v-if="data?.can_edit">
          <EcButton label="Academic year" variant="secondary" @click="startYear(false)" />
          <EcButton label="Public holidays" variant="secondary" :disabled="!data.academic_year" @click="startImport" />
          <EcButton label="Add a date" variant="primary" :disabled="!data.academic_year" @click="startDate()" />
        </template>
      </template>
      <div v-if="data?.academic_year" class="filters">
        <EcSegmented v-model="view" :options="views" label="Show as" />
      <Select v-if="data?.academic_year" v-model="category" :options="categoryOptions" option-label="label" option-value="value" placeholder="All dates" show-clear size="small" aria-label="Show" class="show" />
      </div>
    </PageHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="loading && !data" :rows="6" />
    <Message v-else-if="data && !data.academic_year" severity="info" :closable="false">No academic year is set up yet. The Registrar adds it here.</Message>

    <EcPanel v-if="view === 'month' && data?.academic_year" :title="monthTitle" flush>
      <template #note>
        <div class="steps">
          <EcButton :icon="ChevronLeft" size="sm" variant="ghost" aria-label="Previous month" :disabled="!canStep(-1)" @click="step(-1)" />
          <EcButton :icon="ChevronRight" size="sm" variant="ghost" aria-label="Next month" :disabled="!canStep(1)" @click="step(1)" />
        </div>
      </template>
      <div class="month" role="grid" :aria-label="monthTitle">
        <div v-for="w in WEEKDAYS" :key="w" class="weekday" role="columnheader">{{ w }}</div>
        <template v-for="(week, wi) in weeks" :key="wi">
          <div
            v-for="d in week"
            :key="d.iso"
            class="day"
            :class="{ out: !d.inMonth, today: d.iso === data.today, weekend: week.indexOf(d) > 4 }"
            role="gridcell"
            :aria-label="d.iso"
          >
            <span class="num">{{ d.day }}</span>
            <button
              v-for="item in d.items.slice(0, MAX_PER_DAY)"
              :key="`${item.date.source}-${item.date.name}-${item.label}`"
              type="button"
              class="chip"
              :class="[`c-${item.date.category.toLowerCase()}`, { editable: data.can_edit && item.date.source === 'event' }]"
              :title="[item.label, detail(item.date)].filter(Boolean).join(' · ')"
              @click="openItem(item.date)"
            >
              {{ item.label }}
            </button>
            <span v-if="d.items.length > MAX_PER_DAY" class="more" :title="d.items.slice(MAX_PER_DAY).map((i) => i.label).join(', ')">+{{ d.items.length - MAX_PER_DAY }} more</span>
          </div>
        </template>
      </div>
    </EcPanel>

    <EcPanel v-for="m in view === 'list' ? months : []" :key="m.month" :title="m.month" flush>
      <table class="ec-table dates">
        <colgroup>
          <col class="c-when" />
          <col />
          <col class="c-kind" />
          <col v-if="data?.can_edit" class="c-edit" />
        </colgroup>
        <tbody>
          <tr v-for="d in m.dates" :key="`${d.source}-${d.name}-${d.title}`" :class="{ past: past(d) }">
            <td class="ec-nowrap">{{ when(d) }}</td>
            <td>
              <span class="what">{{ d.title }}</span>
              <span v-if="detail(d)" class="sub">{{ detail(d) }}</span>
            </td>
            <td><StatusTag kind="calendar" :value="d.category" /></td>
            <td v-if="data?.can_edit" class="num">
              <EcButton v-if="d.source === 'event'" :icon="Pencil" size="sm" variant="ghost" :aria-label="`Change ${d.title}`" @click="startDate(d)" />
              <span v-else class="from" :title="`Kept in ${SOURCES[d.source]}`">{{ SOURCES[d.source] }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </EcPanel>
    <p v-if="view === 'list' && data?.academic_year && !months.length" class="ec-muted">Nothing on the calendar{{ category ? " of this kind" : "" }} yet.</p>
  </section>

  <EcModal :open="editing !== undefined" :title="editing ? 'Change the date' : 'Add a date'" @update:open="(v: boolean) => !v && (editing = undefined)">
    <EcField label="What" for="d-title">
      <InputText id="d-title" v-model="form.title" placeholder="e.g. Graduation ceremony" fluid />
    </EcField>
    <EcField label="Kind" for="d-category">
      <Select v-model="form.category" input-id="d-category" :options="ownCategories" option-label="label" option-value="value" fluid />
    </EcField>
    <div class="pair">
      <EcField label="From" for="d-start">
        <DatePicker v-model="form.starts_on" input-id="d-start" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="To (if more than a day)" for="d-end">
        <DatePicker v-model="form.ends_on" input-id="d-end" date-format="dd-mm-yy" :min-date="form.starts_on ?? undefined" show-icon show-clear fluid />
      </EcField>
    </div>
    <EcField label="Notes" for="d-notes">
      <Textarea id="d-notes" v-model="form.notes" rows="2" auto-resize fluid />
    </EcField>
    <div class="pair">
      <EcField label="Campus" for="d-campus" hint="Blank: every campus">
        <Select v-model="form.campus" input-id="d-campus" :options="data?.campuses ?? []" placeholder="Every campus" show-clear fluid />
      </EcField>
      <EcField label="Mode of study" for="d-mode" hint="Blank: everyone">
        <Select v-model="form.mode_of_study" input-id="d-mode" :options="MODES" placeholder="Everyone" show-clear fluid />
      </EcField>
    </div>
    <div class="check">
      <Checkbox v-model="form.no_classes" binary input-id="d-classes" :disabled="form.category === 'Holiday'" />
      <label for="d-classes">No classes (no attendance is taken)</label>
    </div>
    <div class="check">
      <Checkbox v-model="form.for_students" binary input-id="d-students" />
      <label for="d-students">Shown to students</label>
    </div>
    <template #footer>
      <EcButton v-if="editing" label="Cancel the date" variant="quiet-danger" class="remove" :disabled="saving" @click="cancelIt" />
      <EcButton label="Cancel" variant="ghost" @click="editing = undefined" />
      <EcButton label="Save" variant="primary" :disabled="!form.title.trim() || !form.starts_on" :loading="saving" @click="storeDate" />
    </template>
  </EcModal>

  <EcModal :open="importing" title="Add public holidays" :description="`The country's public holidays in ${data?.academic_year ?? ''}, each added once, with no classes`" @update:open="(v: boolean) => (importing = v)">
    <EcField label="Country" for="h-country">
      <Select v-model="country" input-id="h-country" :options="countries" option-label="name" option-value="code" filter fluid />
    </EcField>
    <EcField v-if="subdivisions.length" label="Region" for="h-region" hint="Blank: the national holidays only">
      <Select v-model="subdivision" input-id="h-region" :options="subdivisions" show-clear fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="importing = false" />
      <EcButton label="Add" variant="primary" :disabled="!country" :loading="saving" @click="storeImport" />
    </template>
  </EcModal>

  <EcModal size="md" :open="editingYear" :title="isNewYear ? 'New academic year' : `Academic year ${yearForm.name}`" description="Its semesters' dates are used by registration, the timetable and attendance." @update:open="(v: boolean) => (editingYear = v)">
    <div class="trio">
      <EcField label="Year" for="y-name">
        <InputText id="y-name" v-model="yearForm.name" :disabled="!isNewYear" fluid />
      </EcField>
      <EcField label="Starts" for="y-start">
        <DatePicker v-model="yearForm.starts_on" input-id="y-start" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="Ends" for="y-end">
        <DatePicker v-model="yearForm.ends_on" input-id="y-end" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
    </div>
    <div v-for="(s, i) in yearForm.semesters" :key="i" class="trio">
      <EcField label="Semester" :for="`s-name-${i}`">
        <InputText :id="`s-name-${i}`" v-model="s.term_name" fluid />
      </EcField>
      <EcField label="Starts" :for="`s-start-${i}`">
        <DatePicker v-model="s.starts_on" :input-id="`s-start-${i}`" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="Ends" :for="`s-end-${i}`">
        <DatePicker v-model="s.ends_on" :input-id="`s-end-${i}`" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton v-if="!isNewYear" label="Next academic year" variant="ghost" class="remove" @click="startYear(true)" />
      <EcButton label="Cancel" variant="ghost" @click="editingYear = false" />
      <EcButton label="Save" variant="primary" :disabled="!yearReady" :loading="saving" @click="storeYear" />
    </template>
  </EcModal>
</template>

<style scoped>
.list-page {
  display: grid;
  gap: 1rem;
}

.year {
  min-width: 6.5rem;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}

.steps {
  display: flex;
  gap: 0.25rem;
}

.month {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
}

.weekday {
  padding: 0.5rem 0.6rem;
  border-bottom: 1px solid var(--ec-border);
  color: var(--ec-muted);
  font-size: 0.75rem;
  font-weight: 600;
}

.day {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  min-height: 6.5rem;
  min-width: 0;
  padding: 0.35rem 0.4rem 0.5rem;
  border-right: 1px solid var(--ec-border-soft);
  border-bottom: 1px solid var(--ec-border-soft);
}

.day:nth-child(7n + 7) {
  border-right: 0;
}

.day.weekend {
  background: var(--ec-surface-muted);
}

.day.out .num,
.day.out .chip {
  opacity: 0.45;
}

.num {
  align-self: flex-end;
  min-width: 1.6rem;
  padding: 0.05rem 0.3rem;
  border-radius: 999px;
  font-size: 0.75rem;
  text-align: center;
}

.day.today .num {
  background: var(--ec-accent);
  color: var(--ec-surface);
  font-weight: 700;
}

.chip {
  display: block;
  width: 100%;
  overflow: hidden;
  padding: 0.15rem 0.4rem;
  border: 0;
  border-left: 3px solid var(--ec-border);
  border-radius: 4px;
  background: var(--ec-surface-muted);
  color: var(--ec-ink);
  font: inherit;
  font-size: 0.72rem;
  line-height: 1.3;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: default;
}

.chip.editable {
  cursor: pointer;
}

.chip.c-holiday {
  border-left-color: var(--ec-warn);
  background: color-mix(in srgb, var(--ec-warn) 12%, var(--ec-surface));
}

.chip.c-teaching {
  border-left-color: var(--ec-accent);
  background: var(--ec-accent-soft);
}

.chip.c-registration,
.chip.c-graduation {
  border-left-color: var(--ec-success);
  background: color-mix(in srgb, var(--ec-success) 10%, var(--ec-surface));
}

.chip.c-examinations {
  border-left-color: var(--ec-ink);
  background: color-mix(in srgb, var(--ec-ink) 8%, var(--ec-surface));
}

.more {
  color: var(--ec-muted);
  font-size: 0.7rem;
}

.show {
  min-width: 12rem;
}

.dates {
  table-layout: fixed;
}

.dates td {
  vertical-align: middle;
}

.c-when {
  width: 15rem;
}

.c-kind {
  width: 9.5rem;
}

.c-edit {
  width: 12rem;
}

.what {
  display: block;
}

.sub {
  display: block;
  margin-top: 0.1rem;
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.from {
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.past td {
  color: var(--ec-muted);
}

.past :deep(.p-tag) {
  opacity: 0.6;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.trio {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 0.75rem;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  margin-top: 0.5rem;
}

.remove {
  margin-right: auto;
}
</style>
