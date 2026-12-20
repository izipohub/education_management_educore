<script setup lang="ts">
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import MultiSelect from "primevue/multiselect";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useSession } from "@/core/auth/session";
import { toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { HR_ROLES } from "./api";
import {
  type AttendanceSetup,
  type CampusPoint,
  type Outcome,
  type ReportRow,
  type StaffDay,
  type TeamAttendance,
  decideDay,
  describeDay,
  getReport,
  getSetup,
  getTeam,
  locate,
  saveCampus,
  saveSetup,
  shiftMonth,
} from "./attendance";

/**
 * Staff attendance, for line managers (the staff who report to them) and HR (its campuses): who is in today, the
 * flagged days to decide, the month's report, and for HR the working day and each campus's check-in point.
 */
type Tab = "today" | "review" | "month" | "setup";
const toast = useToast();
const route = useRoute();
const session = useSession();
const isHr = computed(() => session.hasRole(...HR_ROLES));
const tab = ref<Tab>((route.query.tab as Tab) || "today");
const team = ref<TeamAttendance | null>(null);
const report = ref<{ month: string; rows: ReportRow[] } | null>(null);
const setup = ref<AttendanceSetup | null>(null);
const error = ref("");
const busy = ref(false);
const fail = (e: unknown) => toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });

async function load() {
  try {
    team.value = await getTeam();
    if (isHr.value) applySetup(await getSetup());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);
watch(tab, async (t) => {
  if (t === "month" && !report.value) await loadMonth(new Date().toISOString().slice(0, 8) + "01");
});

const tabs = computed(() => [
  { value: "today" as Tab, label: "Today" },
  { value: "review" as Tab, label: "To review", count: team.value?.review.length ?? 0 },
  { value: "month" as Tab, label: "Month" },
  ...(isHr.value ? [{ value: "setup" as Tab, label: "Working day" }] : []),
]);
const unit = (d: string | null | undefined) => (d ?? "").replace(/ - [A-Z]+$/, "");
const weekday = (date: string) => new Date(date).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
const counts = computed(() => {
  const rows = team.value?.today ?? [];
  return {
    in: rows.filter((r) => r.in_now).length,
    out: rows.filter((r) => r.first_in && !r.in_now).length,
    leave: rows.filter((r) => r.leave && !r.half_day).length,
    none: rows.filter((r) => !r.first_in && r.judged).length,
  };
});
function todayStatus(r: StaffDay): string {
  if (r.in_now) return `In since ${r.first_in}`;
  if (r.first_in) return `${r.first_in} to ${r.last_out}`;
  if (r.leave && !r.half_day) return `On ${r.leave.toLowerCase()}`;
  if (r.holiday) return r.holiday;
  return "Not in";
}

// --- deciding a flagged day ---------------------------------------------------------------------------
const deciding = ref<{ day: StaffDay; outcome: Outcome } | null>(null);
const note = ref("");
function decide(day: StaffDay, outcome: Outcome) {
  deciding.value = { day, outcome };
  note.value = "";
}
const DECIDE_HELP: Record<Outcome, string> = {
  Excused: "A note is optional.",
  "Not excused": "Say why: the staff member reads it. Their pay does not change.",
  "Unpaid leave": "The day becomes unpaid leave and is deducted from the month's pay. Say why: the staff member is told by email.",
};
async function confirm() {
  const d = deciding.value;
  if (!d) return;
  busy.value = true;
  try {
    team.value = await decideDay(d.day.employee, d.day.date, d.outcome, note.value.trim());
    toast.add({ severity: "success", summary: "Decision recorded", life: 3000 });
    deciding.value = null;
    report.value = null;
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}

// --- the month ------------------------------------------------------------------------------------------
async function loadMonth(month: string) {
  try {
    report.value = await getReport(month);
  } catch (e) {
    fail(e);
  }
}
const monthLabel = computed(() => (report.value ? new Date(report.value.month).toLocaleDateString("en-GB", { month: "long", year: "numeric" }) : ""));
const thisMonth = computed(() => report.value?.month.slice(0, 7) === new Date().toISOString().slice(0, 7));

// --- HR: the working day and the campus points --------------------------------------------------------
const hours = reactive({ starts_at: "", ends_at: "", grace_minutes: 0, checking_from: null as Date | null, exempt: [] as string[] });
const points = reactive<Record<string, { latitude: number | null; longitude: number | null; radius: number }>>({});
function applySetup(s: AttendanceSetup) {
  setup.value = s;
  Object.assign(hours, { starts_at: s.starts_at, ends_at: s.ends_at, grace_minutes: s.grace_minutes, exempt: [...s.exempt] });
  hours.checking_from = s.checking_from ? new Date(s.checking_from) : null;
  for (const c of s.campuses) points[c.name] = { latitude: c.latitude, longitude: c.longitude, radius: c.check_in_radius };
}
const unlocated = computed(() => (setup.value?.campuses ?? []).filter((c) => c.latitude === null));
async function storeHours() {
  busy.value = true;
  try {
    applySetup(await saveSetup({ ...hours, checking_from: hours.checking_from ? toIsoDate(hours.checking_from) : null }));
    team.value = await getTeam();
    toast.add({ severity: "success", summary: "Working day saved", life: 3000 });
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
const pointChanged = (c: CampusPoint) => {
  const p = points[c.name];
  return !!p && (p.latitude !== c.latitude || p.longitude !== c.longitude || p.radius !== c.check_in_radius);
};
async function here(c: CampusPoint) {
  busy.value = true;
  const place = await locate();
  busy.value = false;
  if (!place) return fail(new Error("Your device did not give its location"));
  points[c.name] = { ...points[c.name]!, latitude: Number(place.latitude.toFixed(6)), longitude: Number(place.longitude.toFixed(6)) };
}
async function storePoint(c: CampusPoint) {
  const p = points[c.name]!;
  busy.value = true;
  try {
    applySetup(await saveCampus(c.name, p.latitude, p.longitude, p.radius));
    toast.add({ severity: "success", summary: `${c.campus_name}: saved`, life: 3000 });
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader
      title="Staff attendance"
      :subtitle="team ? `Working day ${team.hours.starts_at} to ${team.hours.ends_at}, ${team.hours.grace_minutes} minutes' grace` : 'Check-ins of your staff'"
    />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!team" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <Message v-if="isHr && unlocated.length" severity="warn" :closable="false">
        {{ unlocated.map((c) => c.campus_name).join(", ") }}: no check-in point yet, so check-ins there are not tested. Set it under Working day.
      </Message>
      <EcTabs v-model="tab" :tabs="tabs" label="Staff attendance" />

      <EcPanel v-if="tab === 'today'" title="Today" :note="`${counts.in} in · ${counts.out} left · ${counts.leave} on leave · ${counts.none} not in`" flush>
        <p v-if="!team.today.length" class="empty ec-muted">None of your staff check in.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th>Today</th><th>Flagged</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in team.today" :key="r.employee">
              <td>{{ r.employee_name }}<span class="sub">{{ r.designation }}<template v-if="r.department"> · {{ unit(r.department) }}</template></span></td>
              <td>
                {{ todayStatus(r) }}
                <span v-if="r.away.length" class="sub">Away: {{ r.away.join("; ") }}</span>
              </td>
              <td><span class="tags"><StatusTag v-for="f in r.flags" :key="f" kind="attendance" :value="f" /></span></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'review'" title="Flagged days to decide" note="The last 31 days; only an absence can become unpaid leave" flush>
        <p v-if="!team.review.length" class="empty ec-muted">No items pending a decision.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th>Day</th><th>Flagged</th><th>Explanation</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in team.review" :key="`${r.employee}-${r.date}`">
              <td>{{ r.employee_name }}</td>
              <td>
                {{ weekday(r.date) }}
                <span class="sub">{{ describeDay(r) }}</span>
                <span v-if="r.away.length" class="sub">Away: {{ r.away.join("; ") }}</span>
              </td>
              <td><span class="tags"><StatusTag v-for="f in r.flags" :key="f" kind="attendance" :value="f" /></span></td>
              <td>
                <template v-if="r.explanation">{{ r.explanation }}</template>
                <span v-else class="ec-muted">None given</span>
              </td>
              <td class="act">
                <EcButton v-if="r.flags.includes('Absent')" label="Unpaid leave" variant="ghost" size="sm" @click="decide(r, 'Unpaid leave')" />
                <EcButton label="Not excused" variant="ghost" size="sm" @click="decide(r, 'Not excused')" />
                <EcButton label="Excused" variant="primary" size="sm" @click="decide(r, 'Excused')" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'month'" :title="monthLabel || 'Month'" flush>
        <template v-if="report" #note>
          <EcButton label="Previous month" variant="ghost" size="sm" @click="loadMonth(shiftMonth(report.month, -1))" />
          <EcButton v-if="!thisMonth" label="Next month" variant="ghost" size="sm" @click="loadMonth(shiftMonth(report.month, 1))" />
        </template>
        <div v-if="!report" class="empty"><EcSkeleton shape="lines" :rows="4" label="Loading" /></div>
        <p v-else-if="!report.rows.length" class="empty ec-muted">None of your staff check in.</p>
        <table v-else class="ec-table">
          <thead>
            <tr>
              <th>Staff member</th><th class="num">Working days</th><th class="num">Present</th><th class="num">Late</th><th class="num">Left early</th>
              <th class="num">No check-out</th><th class="num">Absent</th><th class="num">Unpaid</th><th class="num">On leave</th><th class="num">Away</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in report.rows" :key="r.employee">
              <td>{{ r.employee_name }}</td>
              <td class="num">{{ r.working_days }}</td>
              <td class="num">{{ r.present }}</td>
              <td class="num">{{ r.late || "" }}</td>
              <td class="num">{{ r.left_early || "" }}</td>
              <td class="num">{{ r.no_check_out || "" }}</td>
              <td class="num">{{ r.absent || "" }}</td>
              <td class="num">{{ r.unpaid || "" }}</td>
              <td class="num">{{ r.on_leave || "" }}</td>
              <td class="num">{{ r.away || "" }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <template v-else-if="setup">
        <EcPanel title="Working day" note="Weekends and university holidays are not working days">
          <SettingRow label="Starts" help="Arriving after this and the grace is late." for="att-start">
            <InputText id="att-start" v-model="hours.starts_at" type="time" :disabled="!setup.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Ends" help="Leaving before this less the grace is early." for="att-end">
            <InputText id="att-end" v-model="hours.ends_at" type="time" :disabled="!setup.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Grace" for="att-grace">
            <InputNumber v-model="hours.grace_minutes" input-id="att-grace" :min="0" :max="120" suffix=" minutes" :disabled="!setup.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Checking in from" help="Days before this are not judged." for="att-from">
            <DatePicker v-model="hours.checking_from" input-id="att-from" date-format="dd-mm-yy" show-icon :disabled="!setup.can_edit" fluid />
          </SettingRow>
          <SettingRow label="Positions that do not check in" help="Their teaching shows in class registers and the timetable." for="att-exempt">
            <MultiSelect v-model="hours.exempt" input-id="att-exempt" :options="setup.positions" display="chip" filter :disabled="!setup.can_edit" fluid />
          </SettingRow>
          <template v-if="setup.can_edit" #footer>
            <EcButton label="Save" variant="primary" size="sm" :loading="busy" @click="storeHours" />
          </template>
        </EcPanel>

        <EcPanel title="Campus check-in points" note="On campus means within the radius of the point; stand on campus and use your location, or type it from a map" flush>
          <table class="ec-table">
            <thead>
              <tr><th>Campus</th><th>Latitude</th><th>Longitude</th><th>Radius (metres)</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="c in setup.campuses" :key="c.name">
                <td>{{ c.campus_name }}</td>
                <td><InputNumber v-model="points[c.name]!.latitude" :min-fraction-digits="0" :max-fraction-digits="6" :min="-90" :max="90" :disabled="!setup.can_edit" :aria-label="`${c.campus_name} latitude`" fluid /></td>
                <td><InputNumber v-model="points[c.name]!.longitude" :min-fraction-digits="0" :max-fraction-digits="6" :min="-180" :max="180" :disabled="!setup.can_edit" :aria-label="`${c.campus_name} longitude`" fluid /></td>
                <td><InputNumber v-model="points[c.name]!.radius" :min="50" :max="5000" :disabled="!setup.can_edit" :aria-label="`${c.campus_name} radius`" fluid /></td>
                <td class="act">
                  <template v-if="setup.can_edit">
                    <EcButton label="Use my location" variant="ghost" size="sm" :loading="busy" @click="here(c)" />
                    <EcButton label="Save" variant="primary" size="sm" :disabled="!pointChanged(c)" :loading="busy" @click="storePoint(c)" />
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
      </template>
    </template>
  </section>

  <EcModal
    :open="deciding !== null"
    :title="deciding ? `${deciding.day.employee_name}, ${weekday(deciding.day.date)}: ${deciding.outcome.toLowerCase()}` : ''"
    :description="deciding ? DECIDE_HELP[deciding.outcome] : ''"
    @update:open="(v: boolean) => !v && (deciding = null)"
  >
    <EcField :label="deciding?.outcome === 'Excused' ? 'Note' : 'Why'" for="att-note">
      <Textarea id="att-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
      <EcButton
        :label="deciding?.outcome ?? ''"
        :variant="deciding?.outcome === 'Excused' ? 'primary' : 'danger'"
        :disabled="deciding?.outcome !== 'Excused' && !note.trim()"
        :loading="busy"
        @click="confirm"
      />
    </template>
  </EcModal>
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

.tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 0.25rem;
}

.num {
  text-align: right;
}

.act {
  text-align: right;
  white-space: nowrap;
}

.act :deep(button + button) {
  margin-left: 0.4rem;
}
</style>
