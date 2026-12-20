<script setup lang="ts">
import { BadgeCheck, BookCheck, BookOpen, CalendarDays, ClipboardCheck, FileStack, FileText, GraduationCap, HandCoins, ListChecks, NotebookPen, Percent, Send, UserPlus, Users, UsersRound, Wallet } from "@lucide/vue";
import Message from "primevue/message";
import Select from "primevue/select";
import { type Component, computed, onMounted, ref, watch } from "vue";
import { type RouteLocationRaw, useRoute, useRouter } from "vue-router";
import { useSession } from "@/core/auth/session";
import { formatDate, formatMoney, formatMoneyCompact } from "@/core/format";
import { offerLabel } from "@/core/status";
import BarList from "@/core/ui/BarList.vue";
import DonutChart from "@/core/ui/charts/DonutChart.vue";
import LineChart from "@/core/ui/charts/LineChart.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcButton from "@/core/ui/EcButton.vue";
import StatTile from "@/core/ui/StatTile.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import WelcomeHeader from "@/core/ui/WelcomeHeader.vue";
import { type Application, listApplications } from "@/modules/admissions/api";
import { RECORD_ROLES } from "@/modules/records/api";
import { type QueueRow, getQueue } from "@/modules/registration/api";
import { type DashboardStats, getStats } from "./api";
import NeedsYou from "./NeedsYou.vue";
import { daysUntil } from "./work";

/**
 * The staff home: headline figures with where to act on them, the year in charts, and the work waiting (oldest
 * first, each row opens its record), for one campus or every campus the user works on.
 */
const session = useSession();
const route = useRoute();
const router = useRouter();
const me = computed(() => session.me);
const lecturer = computed(() => session.hasRole("Lecturer"));
/** the registrations list is read for those who approve them */
const seesStudents = computed(() => session.hasRole(...RECORD_ROLES));
const approvesRegistrations = computed(() => session.holds("registration"));
/** the Registrar's home: the whole academic office at a glance, not one office's queue */
const office = computed(() => session.hasRole("Registrar"));
const FINANCE = ["Bursar", "Finance Officer", "Student Fees Officer", "Cashier"];
/** whose home this is: each sees their whole job, not one queue (the others keep the general home) */
type Hat = "office" | "leader" | "head" | "finance" | "teacher";
const HAT_TITLES: Record<Hat, string> = {
  office: "Academic administration",
  leader: "Institution overview",
  head: "Department",
  finance: "Finance",
  teacher: "Teaching",
};
/** every part of the job this person holds, most senior first: a Head of Department who teaches sees both */
const hats = computed<Hat[]>(() => {
  const list: Hat[] = [];
  if (office.value) list.push("office");
  if (session.hasRole("Executive Management")) list.push("leader");
  if (s.value.department) list.push("head");
  if (s.value.fees && session.hasRole(...FINANCE)) list.push("finance");
  if (s.value.teaching) list.push("teacher");
  return list;
});
/** the main one: it sets the actions beside the greeting */
const persona = computed<Hat | null>(() => hats.value[0] ?? null);
const hasHat = (h: Hat) => hats.value.includes(h);

/** "All campuses" in the picker; no campus in the address */
const ALL = "all";
const campus = ref<string>((route.query.campus as string) || ALL);
const chosen = computed(() => (campus.value === ALL ? "" : campus.value));
const stats = ref<DashboardStats | null>(null);
const applications = ref<Application[]>([]);
const registrations = ref<QueueRow[]>([]);
const loading = ref(false);
const error = ref("");

const LIST = 5;
const byDate = <T,>(rows: T[], key: (r: T) => string | null) => [...rows].sort((a, b) => (key(a) ?? "").localeCompare(key(b) ?? ""));

let workRead = false;
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [s, a, r] = await Promise.all([
      getStats(chosen.value || undefined),
      // the work lists are read once; the campus filter narrows them here
      workRead || !session.hasRole("Admissions Officer", "Registrar") && !session.holds("admission_decision") ? null : listApplications({ status: "Applied" }).catch(() => null),
      workRead || !session.holds("registration") ? null : getQueue("Submitted").catch(() => null),
    ]);
    stats.value = s;
    if (a) applications.value = byDate(a.rows, (x) => x.application_date);
    if (r) registrations.value = byDate(r.rows, (x) => x.submitted_on);
    workRead = true;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(load);
watch(campus, () => {
  void router.replace({ query: chosen.value ? { campus: chosen.value } : {} });
  void load();
});

const inCampus = (c: string | null | undefined) => !chosen.value || c === chosen.value;
const toDecide = computed(() => applications.value.filter((a) => inCampus(a.campus)).slice(0, LIST));
const toApprove = computed(() => registrations.value.filter((r) => inCampus(r.campus)).slice(0, LIST));

const s = computed(() => stats.value?.sections ?? {});
const campusOptions = computed(() => [
  { label: "All campuses", value: ALL },
  ...(stats.value?.campuses ?? []).map((c) => ({ label: c, value: c })),
]);
const scope = computed(() => chosen.value || (me.value?.campuses.length ? me.value.campuses.join(", ") : "All campuses"));
const day = computed(() => {
  const d = stats.value?.today ? new Date(`${stats.value.today}T12:00:00`) : new Date();
  return d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
});
/** the page's lead figure, on the dark card: what this person is mostly here for */
const lead = computed(() => (office.value && s.value.students ? "students" : s.value.admissions ? "applications" : s.value.fees ? "fees" : s.value.students ? "students" : null));
/** the person's main actions, beside the greeting: the first is the one to do */
const actions = computed(() => {
  const list: { label: string; to: string | { path: string; query?: Record<string, string> } }[] = [];
  switch (persona.value) {
    case "office":
      list.push({ label: "Academic calendar", to: "/calendar" }, { label: "Statutory returns", to: "/returns" });
      break;
    case "leader":
      list.push({ label: "Management dashboards", to: "/management" }, { label: "Calendar", to: "/calendar" });
      break;
    case "head":
      list.push({ label: "Academic approvals", to: "/approvals" }, { label: "Teaching workload", to: "/workload" });
      break;
    case "finance":
      list.push({ label: "Student payments", to: "/student-payments" }, { label: "Fee waivers", to: "/waivers" });
      break;
    case "teacher":
      list.push({ label: "My modules", to: "/my-modules" }, { label: "Gradebook", to: "/gradebook" });
      break;
    default:
      if (s.value.admissions) list.push({ label: "Review applications", to: { path: "/admissions", query: { status: "Applied" } } });
      if (s.value.fees) list.push({ label: "Student payments", to: "/student-payments" });
  }
  // the one to do goes last, beside the edge, in the loud colour
  return list.slice(0, 2).reverse();
});
const greeting = computed(() => {
  const hour = new Date().getHours();
  return `${hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening"}, ${me.value?.first_name ?? ""}`;
});
const collectionRate = computed(() => {
  const f = s.value.fees;
  return f && f.invoiced ? Math.round((f.collected / f.invoiced) * 100) : 0;
});
const results = computed(() => s.value.results);
const resultsHint = computed(() => {
  const r = results.value;
  if (!r?.total) return "No mark sheets yet";
  return `published · ${r.total - r.published} still to come`;
});
const registrationHint = computed(() => {
  const r = s.value.registration;
  if (!r?.academic_year) return "No registration period";
  const state = { upcoming: "Opens soon", open: "Open", late: "Late registration", closed: "Closed" }[r.state ?? "closed"];
  return r.closes_on && r.state !== "closed" ? `to approve · closes ${dayMonth(r.closes_on)}` : `to approve · ${state}`;
});
/** a count from "Waiting for you", and where it leads */
const work = (label: string) => stats.value?.work.find((w) => w.label === label);
const workCount = (label: string) => work(label)?.count ?? 0;
const percent = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${v}%`);

interface Tile {
  label: string;
  value: string | number;
  hint?: string;
  to?: RouteLocationRaw;
  action?: string;
  icon: Component;
  highlight?: boolean;
}
/** the figures for one part of the person's job: the lead one first, on the dark card */
function tilesFor(p: Hat): Tile[] {
  const x = s.value;
  const list: (Tile | false | undefined)[] = [];
  const studentsTile = (highlight: boolean): Tile | false =>
    Boolean(x.students) && {
      label: "Students",
      value: x.students!.total,
      hint: chosen.value ? `enrolled at ${chosen.value}` : `enrolled · ${plural(x.students!.by_campus.length, "campus", "campuses")}`,
      to: seesStudents.value ? { path: "/students", query: chosen.value ? { campus: chosen.value } : {} } : undefined,
      action: seesStudents.value ? "Student records" : undefined,
      icon: Users,
      highlight,
    };
  const resultsTile: Tile | false = Boolean(results.value) && {
    label: `Results ${results.value!.academic_year ?? ""}`,
    value: results.value!.total ? `${results.value!.published} of ${results.value!.total}` : 0,
    hint: resultsHint.value,
    to: "/examinations",
    action: "Examinations",
    icon: BookCheck,
  };
  const registrationTile: Tile | false = Boolean(x.registration) && {
    label: `Registration ${x.registration!.academic_year ?? ""}`,
    value: x.registration!.submitted ?? 0,
    hint: registrationHint.value,
    to: "/registrations",
    action: "Registrations",
    icon: ListChecks,
  };
  switch (p) {
    case "office":
      list.push(
        studentsTile(true),
        Boolean(x.admissions) && {
          label: `Admissions ${x.admissions!.academic_year ?? ""}`,
          value: x.admissions!.total,
          hint: `applications · ${x.admissions!.pipeline[0]?.value ?? 0} to decide`,
          to: "/admissions",
          action: "Admissions",
          icon: FileText,
        },
        registrationTile,
        resultsTile,
        Boolean(x.records) && {
          label: "Records requests",
          value: x.records!.total,
          hint: `${plural(x.records!.transcripts, "transcript")} · ${plural(x.records!.studies, "change to studies", "changes to studies")}`,
          to: "/transcripts",
          action: "Transcripts",
          icon: FileStack,
        },
      );
      break;
    case "leader":
      list.push(
        studentsTile(true),
        Boolean(x.staff) && { label: "Staff", value: x.staff!.total, hint: `active · ${plural(x.staff!.by_campus.length, "place", "places")} of work`, icon: UsersRound },
        Boolean(results.value) && {
          label: `Pass rate ${results.value!.academic_year ?? ""}`,
          value: percent(results.value!.pass_rate),
          hint: `of students who sat · ${results.value!.published} of ${results.value!.total} mark sheets out`,
          icon: Percent,
        },
        registrationTile,
      );
      break;
    case "head": {
      const d = x.department!;
      const sat = d.results.reduce((n, r) => n + r.sat, 0);
      const passed = d.results.reduce((n, r) => n + r.passed, 0);
      list.push(
        {
          label: "Marks pending moderation",
          value: workCount("Marks pending moderation"),
          hint: "submitted by lecturers",
          to: work("Marks pending moderation")?.to ?? "/approvals",
          action: "Moderate",
          icon: BadgeCheck,
          highlight: true,
        },
        {
          label: `Classes ${d.academic_year ?? ""}`,
          value: d.classes,
          hint: `${plural(d.lecturers, "lecturer")} · ${plural(d.students, "student")}`,
          to: "/teaching",
          action: "Teaching",
          icon: BookOpen,
        },
        {
          label: "Assessment plans",
          value: workCount("Assessment plans pending approval"),
          hint: "to approve",
          to: "/approvals",
          action: "Approvals",
          icon: NotebookPen,
        },
        { label: "Pass rate", value: sat ? `${Math.round((100 * passed) / sat)}%` : "–", hint: `${passed} of ${sat} who sat passed`, icon: Percent },
      );
      break;
    }
    case "finance":
      list.push(
        Boolean(x.fees) && {
          label: "Fees outstanding",
          value: formatMoneyCompact(x.fees!.outstanding),
          hint: `owed on ${x.fees!.year}'s fees`,
          to: "/student-payments",
          action: "Student payments",
          icon: Wallet,
          highlight: true,
        },
        Boolean(x.fees) && {
          label: `Collected ${x.fees!.year}`,
          value: `${collectionRate.value}%`,
          hint: `${formatMoneyCompact(x.fees!.collected)} of ${formatMoneyCompact(x.fees!.invoiced)}`,
          icon: HandCoins,
        },
        { label: "Unallocated payments", value: workCount("Unallocated payments"), hint: "received, not yet matched", to: "/student-payments", action: "Assign", icon: ClipboardCheck },
        { label: "Fee waivers", value: workCount("Fee waiver requests pending decision"), hint: "to decide", to: "/waivers", action: "Waivers", icon: FileText },
      );
      break;
    case "teacher": {
      const t = x.teaching!;
      list.push(
        {
          label: `My classes ${t.academic_year ?? ""}`,
          value: t.classes.length,
          hint: plural(t.students, "student"),
          to: "/my-modules",
          action: "My modules",
          icon: BookOpen,
          highlight: true,
        },
        { label: "Marks to enter", value: t.marks_open, hint: plural(t.marks_open, "class", "classes") + " not yet submitted", to: "/marks", action: "Marks", icon: NotebookPen },
        { label: "Registers to take", value: workCount("Class registers outstanding"), hint: "this week", to: "/attendance", action: "Attendance", icon: ListChecks },
        { label: "Invigilation", value: workCount("Upcoming invigilation duties"), hint: "duties ahead", to: "/my-timetable", action: "My timetable", icon: CalendarDays },
      );
      break;
    }
  }
  return list.filter((t): t is Tile => Boolean(t));
}
/** one row of figures per part of the job; only the first leads on the dark card */
const tileGroups = computed(() =>
  hats.value
    .map((hat, i) => ({ hat, title: HAT_TITLES[hat], tiles: tilesFor(hat).map((t) => (i ? { ...t, highlight: false } : t)) }))
    .filter((g) => g.tiles.length),
);
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
/** the calendar's dates and the committees' meetings, in date order */
const upcoming = computed(() => {
  const u = stats.value?.upcoming;
  if (!u) return [];
  return [
    ...u.meetings.map((m) => ({ key: m.name, date: m.meeting_date, title: m.committee, note: `Meeting${m.venue ? ` · ${m.venue}` : ""}`, committee: m.committee })),
    ...u.events.map((e) => ({
      key: e.name,
      date: e.starts_on,
      title: e.title,
      note: `${e.category}${e.ends_on && e.ends_on !== e.starts_on ? ` · until ${dayMonth(e.ends_on)}` : ""}`,
      committee: null as string | null,
    })),
  ]
    .sort((a, b) => a.date.localeCompare(b.date))
    .slice(0, 6);
});
/** a date in the coming week stands out: it is a deadline, not just a date */
const isSoon = (d: string) => (stats.value ? daysUntil(d, stats.value.today) < 7 : false);
const dayMonth = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const share = (taken: number, capacity: number) => (capacity ? Math.min(100, (taken / capacity) * 100) : 0);
const offerResponses = computed(() => (s.value.admissions?.offer_responses ?? []).map((r) => ({ label: offerLabel(r.label), value: r.value })));
const genders = computed(() => (s.value.students?.by_gender ?? []).filter((g) => g.label !== "Not set"));
/** the next dates beside the work (a lecturer sees them under today's lessons) */
const comingUp = computed(() => Boolean(stats.value?.upcoming && (stats.value.upcoming.events.length || stats.value.upcoming.meetings.length)));
const showCampusDonut = computed(() => Boolean(s.value.students && !chosen.value && s.value.students.by_campus.length > 1));
</script>

<template>
  <section v-if="me" class="home">
    <WelcomeHeader :eyebrow="day" :title="greeting" :chips="me.positions" :note="scope">
      <template v-if="(stats?.campuses.length ?? 0) > 1 || actions.length" #actions>
        <Select
          v-if="(stats?.campuses.length ?? 0) > 1"
          v-model="campus"
          :options="campusOptions"
          option-label="label"
          option-value="value"
          aria-label="Campus"
          class="campus"
        />
        <EcButton
          v-for="(a, i) in actions"
          :key="a.label"
          :label="a.label"
          :variant="i === actions.length - 1 ? 'primary' : 'secondary'"
          @click="router.push(a.to)"
        />
      </template>
    </WelcomeHeader>

    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <template v-else-if="!stats">
      <EcSkeleton shape="tiles" :rows="4" label="Loading the dashboard" />
      <div class="row two">
        <div class="card"><EcSkeleton shape="card" :rows="4" label="Loading" /></div>
        <div class="card"><EcSkeleton shape="card" :rows="3" label="Loading" /></div>
      </div>
    </template>

    <div v-else class="board" :class="{ busy: loading }" :aria-busy="loading">
      <!-- first, what needs this person; beside it, today's lessons and the next dates -->
      <div class="row" :class="{ 'wide-narrow': lecturer || comingUp }">
        <NeedsYou :items="stats.work" :today="stats.today" />
        <div v-if="lecturer || comingUp" class="side">
          <EcPanel v-if="lecturer" title="Today's schedule" :note="formatDate(stats.today)" :flush="stats.lessons.length > 0">
            <table v-if="stats.lessons.length" class="ec-table">
              <tbody>
                <tr v-for="l in stats.lessons" :key="`${l.group}-${l.start_time}`">
                  <td class="ec-nowrap">{{ l.start_time }} to {{ l.end_time }}</td>
                  <td>
                    <RouterLink :to="{ name: 'class-attendance', params: { group: l.group }, query: { from: 'my-attendance' } }" class="record">{{ l.code }}</RouterLink>
                    <div class="ec-muted">{{ l.course }} · {{ l.kind }} · {{ l.room_name }}</div>
                  </td>
                  <td class="num"><span :class="l.taken ? 'ec-muted' : ''">{{ l.taken ? "Register taken" : "Register to take" }}</span></td>
                </tr>
              </tbody>
            </table>
            <p v-else class="none ec-muted">No lessons today.</p>
          </EcPanel>
          <EcPanel v-if="comingUp && stats.upcoming" title="Upcoming dates" flush>
            <template #note><RouterLink to="/calendar" class="more">Calendar</RouterLink></template>
            <ul class="dates">
              <li v-for="u in upcoming" :key="u.key">
                <span class="when" :class="{ soon: isSoon(u.date) }">{{ dayMonth(u.date) }}</span>
                <span class="what">
                  <RouterLink v-if="u.committee" :to="`/committees/${encodeURIComponent(u.committee)}`" class="record">{{ u.title }}</RouterLink>
                  <span v-else class="title">{{ u.title }}</span>
                  <span class="ec-muted">{{ u.note }}</span>
                </span>
                <CalendarDays v-if="u.committee" :size="16" aria-hidden="true" class="kind meeting" />
              </li>
            </ul>
          </EcPanel>
        </div>
      </div>

      <!-- the headline figures for each part of the job, each with where to act on it -->
      <template v-if="hats.length">
        <section v-for="g in tileGroups" :key="g.hat" class="hat" :aria-label="g.title">
          <h2 v-if="tileGroups.length > 1" class="hat-title">{{ g.title }}</h2>
          <div class="tiles">
            <StatTile
              v-for="t in g.tiles"
              :key="t.label"
              :label="t.label"
              :value="t.value"
              :hint="t.hint"
              :to="t.to"
              :action="t.action"
              :icon="t.icon"
              :highlight="t.highlight"
              :tone="t.highlight ? undefined : 'blue'"
            />
          </div>
        </section>
      </template>
      <div v-else class="tiles">
        <StatTile
          v-if="s.admissions"
          :label="`Applications ${s.admissions.academic_year ?? ''}`"
          :value="s.admissions.total"
          :hint="`${s.admissions.by_channel[0]?.value ?? 0} online · ${s.admissions.by_channel[1]?.value ?? 0} paper`"
          to="/admissions"
          action="All applications"
          :icon="FileText"
          :highlight="lead === 'applications'"
        />
        <StatTile
          v-if="s.fees"
          label="Fees outstanding"
          :value="formatMoneyCompact(s.fees.outstanding)"
          :hint="`${collectionRate}% collected in ${s.fees.year}`"
          :icon="Wallet"
          tone="gold"
          :highlight="lead === 'fees'"
        />
        <StatTile
          v-if="s.admissions"
          label="To decide"
          :value="s.admissions.pipeline[0]?.value ?? 0"
          :hint="`${s.admissions.fee_unpaid} with the fee outstanding`"
          :to="{ path: '/admissions', query: { status: 'Applied' } }"
          action="Review"
          :icon="ClipboardCheck"
          tone="orange"
        />
        <StatTile
          v-if="s.admissions"
          label="Offers pending"
          :value="s.admissions.offers_pending"
          hint="Awaiting the applicant"
          :to="{ path: '/admissions', query: { status: 'Approved' } }"
          action="View offers"
          :icon="Send"
          tone="blue"
        />
        <StatTile
          v-if="s.enrolment"
          label="To register"
          :value="s.enrolment.waiting"
          :hint="`${s.enrolment.enrolled} first-year students registered`"
          :to="{ path: '/registrations', query: { group: 'first-year' } }"
          action="Register"
          :icon="UserPlus"
          tone="green"
        />
        <StatTile
          v-if="s.registration?.academic_year"
          label="Registrations pending approval"
          :value="s.registration.submitted ?? 0"
          :hint="`${s.registration.approved ?? 0} approved · ${s.registration.returned ?? 0} returned`"
          :to="{ path: '/registrations', query: { group: 'senior' } }"
          action="Approve"
          :icon="ListChecks"
          tone="gold"
        />
        <StatTile
          v-if="s.students && !s.admissions"
          label="Students"
          :value="s.students.total"
          :hint="chosen || (s.students.by_campus.length === 1 ? s.students.by_campus[0]!.label : `${s.students.by_campus.length} campuses`)"
          :to="seesStudents ? { path: '/students', query: chosen ? { campus: chosen } : {} } : undefined"
          :action="seesStudents ? 'View students' : undefined"
          :icon="GraduationCap"
          tone="blue"
          :highlight="lead === 'students'"
        />
      </div>

      <!-- the Registrar: each office in one row -->
      <div v-if="office" class="row three">
        <EcPanel v-if="s.admissions" :title="`Admissions ${s.admissions.academic_year ?? ''}`">
          <template #note><RouterLink to="/admissions" class="more">Admissions</RouterLink></template>
          <BarList :rows="s.admissions.pipeline" label="Applications by stage" />
          <p class="ec-muted foot">{{ s.admissions.unsuccessful }} unsuccessful · {{ s.admissions.declined_or_lapsed }} declined or lapsed</p>
        </EcPanel>
        <EcPanel v-if="s.registration?.academic_year" :title="`Registration ${s.registration.academic_year}`">
          <template #note><StatusTag kind="period" :value="s.registration.state" /></template>
          <dl class="ec-facts counts">
            <div><dt>Submitted</dt><dd>{{ s.registration.submitted ?? 0 }}</dd></div>
            <div><dt>Returned</dt><dd>{{ s.registration.returned ?? 0 }}</dd></div>
            <div><dt>Approved</dt><dd>{{ s.registration.approved ?? 0 }}</dd></div>
          </dl>
          <p v-if="s.registration.closes_on" class="ec-muted foot">Closes {{ formatDate(s.registration.closes_on) }}</p>
        </EcPanel>
        <EcPanel v-if="results?.total" :title="`Results ${results.academic_year}`">
          <template #note><RouterLink to="/examinations" class="more">Examinations</RouterLink></template>
          <BarList :rows="results.by_status" label="Mark sheets by stage" />
          <p class="ec-muted foot">{{ results.published }} of {{ results.total }} mark sheets published</p>
        </EcPanel>
      </div>
      <!-- leaders: the university in figures; the detail is on Management -->
      <div v-if="hasHat('leader')" class="row three">
        <EcPanel v-if="showCampusDonut" title="Students by campus">
          <DonutChart :slices="s.students!.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.value }))" label="Students by campus" centre-label="Students" />
        </EcPanel>
        <EcPanel v-if="s.staff" title="Staff by place of work">
          <BarList :rows="s.staff.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.value }))" label="Staff by place of work" />
        </EcPanel>
        <EcPanel v-if="results?.total" :title="`Results ${results.academic_year}`">
          <template #note><RouterLink to="/management" class="more">Management</RouterLink></template>
          <BarList :rows="results.by_status" label="Mark sheets by stage" />
        </EcPanel>
      </div>

      <!-- heads: how their courses did, and who teaches them -->
      <div v-if="hasHat('head') && s.department" class="row two">
        <EcPanel title="Pass rate by course" note="Lowest first">
          <BarList
            v-if="s.department.results.length"
            :rows="s.department.results.map((r) => ({ label: r.label, value: r.value, note: `${r.passed} of ${r.sat}` }))"
            :format="(v: number) => `${v}%`"
            label="Pass rate by course"
          />
          <p v-else class="ec-muted">No results published yet.</p>
        </EcPanel>
        <EcPanel v-if="showCampusDonut" title="Students by campus">
          <DonutChart :slices="s.students!.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.value }))" label="Students by campus" centre-label="Students" />
        </EcPanel>
      </div>

      <!-- finance: money coming in, and who owes most -->
      <div v-if="hasHat('finance') && s.fees" class="row wide-narrow">
        <EcPanel title="Fees received" note="Last 12 months">
          <LineChart :points="s.fees.by_month" :format="formatMoneyCompact" label="Student fees received per month" />
        </EcPanel>
        <EcPanel :title="`Collected per campus`" :note="`${collectionRate}% overall`">
          <BarList
            :rows="s.fees.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.collected, max: c.invoiced }))"
            :format="formatMoneyCompact"
            label="Fees collected against invoiced, per campus"
          />
        </EcPanel>
      </div>
      <EcPanel v-if="hasHat('finance') && s.fees?.largest.length" title="Largest balances" flush>
        <template #note><RouterLink to="/student-payments" class="more">Student payments</RouterLink></template>
        <table class="ec-table">
          <thead>
            <tr><th>Student</th><th>Student number</th><th class="num">Owes</th></tr>
          </thead>
          <tbody>
            <tr v-for="b in s.fees.largest" :key="b.student">
              <td><RouterLink :to="{ name: 'student-record', params: { name: b.student } }" class="record">{{ b.student_name }}</RouterLink></td>
              <td class="ec-muted">{{ b.student }}</td>
              <td class="num">{{ formatMoney(b.owed) }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <!-- lecturers: their classes, and where each one's marks are -->
      <EcPanel v-if="hasHat('teacher') && s.teaching?.classes.length" :title="`My classes ${s.teaching.academic_year ?? ''}`" flush>
        <template #note><RouterLink to="/my-modules" class="more">My modules</RouterLink></template>
        <table class="ec-table">
          <thead>
            <tr><th>Module</th><th class="wide">Course</th><th class="num">Students</th><th>Marks</th></tr>
          </thead>
          <tbody>
            <tr v-for="c in s.teaching.classes" :key="c.group">
              <td><RouterLink :to="{ name: 'my-class', params: { group: c.group } }" class="record">{{ c.code }}</RouterLink></td>
              <td class="wide">{{ c.course }}</td>
              <td class="num">{{ c.students }}</td>
              <td><span :class="{ 'ec-muted': c.marks === 'Not started' }">{{ c.marks }}</span></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <div v-if="office && (s.admissions || showCampusDonut)" class="row wide-narrow">
        <EcPanel v-if="s.admissions" title="Applications received" note="Last 12 months">
          <LineChart :points="s.admissions.by_month" label="Applications received per month" />
        </EcPanel>
        <EcPanel v-if="showCampusDonut" title="Students by campus">
          <DonutChart :slices="s.students!.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.value }))" label="Students by campus" centre-label="Students" />
        </EcPanel>
      </div>

      <!-- admissions: over time, how they arrived -->
      <div v-if="s.admissions && !office" class="row wide-narrow">
        <EcPanel title="Applications received" note="Last 12 months">
          <LineChart :points="s.admissions.by_month" label="Applications received per month" />
        </EcPanel>
        <EcPanel title="How applications arrived">
          <DonutChart :slices="s.admissions.by_channel" label="Applications by channel" centre-label="Applications" />
        </EcPanel>
      </div>

      <div v-if="s.admissions && !office" class="row three">
        <EcPanel :title="`Admissions ${s.admissions.academic_year ?? ''}`">
          <BarList :rows="s.admissions.pipeline" label="Applications by stage" />
          <p class="ec-muted foot">{{ s.admissions.unsuccessful }} unsuccessful · {{ s.admissions.declined_or_lapsed }} declined or lapsed</p>
        </EcPanel>
        <EcPanel title="Entry pathway">
          <DonutChart :slices="s.admissions.by_pathway" label="Applications by entry pathway" centre-label="Applications" />
        </EcPanel>
        <EcPanel title="Offer responses">
          <DonutChart :slices="offerResponses" label="Offers by response" centre-label="Offers" />
        </EcPanel>
      </div>

      <div v-if="s.admissions?.by_programme.length && !office" class="row two">
        <EcPanel title="Applications by programme" note="Most applied for">
          <BarList :rows="s.admissions.by_programme" label="Applications by programme" />
        </EcPanel>
        <EcPanel v-if="s.admissions.offerings.length" title="Places offered" note="Fullest first" flush>
          <table class="ec-table">
            <thead>
              <tr><th>Offering</th><th class="meter-col wide" aria-hidden="true"></th><th class="num">Offered</th></tr>
            </thead>
            <tbody>
              <tr v-for="o in s.admissions.offerings" :key="o.label">
                <td class="ec-nowrap">{{ o.label }}</td>
                <td class="wide"><span class="meter" aria-hidden="true"><span :style="{ width: `${share(o.taken, o.capacity)}%` }" /></span></td>
                <td class="num ec-nowrap">
                  {{ o.taken }} <span class="ec-muted">of {{ o.capacity }}</span><span v-if="o.capacity && o.taken >= o.capacity" class="full"> · Full</span>
                </td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
      </div>

      <!-- the work waiting -->
      <div v-if="!hats.length && (s.admissions || (s.registration?.academic_year && approvesRegistrations))" class="row two">
        <EcPanel v-if="s.admissions" title="Awaiting a decision" flush>
          <template #note><RouterLink :to="{ path: '/admissions', query: { status: 'Applied' } }" class="more">View all</RouterLink></template>
          <table v-if="toDecide.length" class="ec-table">
            <thead>
              <tr><th>Applicant</th><th>Programme</th><th class="wide">Applied</th><th>Fee</th></tr>
            </thead>
            <tbody>
              <tr v-for="a in toDecide" :key="a.name">
                <td><RouterLink :to="{ name: 'application-record', params: { name: a.name } }" class="record">{{ a.applicant }}</RouterLink></td>
                <td>{{ a.offering }}</td>
                <td class="wide ec-nowrap">{{ formatDate(a.application_date) }}</td>
                <td><StatusTag v-if="a.online" kind="fee" :value="a.fee_status" /><span v-else class="ec-muted">Paper</span></td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No applications waiting.</p>
        </EcPanel>

        <EcPanel v-if="s.registration?.academic_year && approvesRegistrations" title="Registrations pending approval" flush>
          <template #note><RouterLink :to="{ path: '/registrations', query: { group: 'senior' } }" class="more">View all</RouterLink></template>
          <table v-if="toApprove.length" class="ec-table">
            <thead>
              <tr><th>Student</th><th>Programme</th><th class="wide">Submitted</th><th class="num">Credits</th></tr>
            </thead>
            <tbody>
              <tr v-for="r in toApprove" :key="r.name">
                <td><RouterLink :to="{ name: 'registration-record', params: { name: r.name } }" class="record">{{ r.student_name }}</RouterLink></td>
                <td>{{ r.offering }}</td>
                <td class="wide ec-nowrap">{{ formatDate(r.submitted_on) }}</td>
                <td class="num">{{ r.credits }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="none ec-muted">No registrations waiting.</p>
        </EcPanel>
      </div>

      <!-- students, registration and fees -->
      <div v-if="!hats.length && (showCampusDonut || genders.length > 1 || s.registration?.academic_year || s.fees)" class="row three">
        <EcPanel v-if="showCampusDonut" title="Students by campus">
          <DonutChart :slices="s.students!.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.value }))" label="Students by campus" centre-label="Students" />
        </EcPanel>
        <EcPanel v-if="genders.length > 1" title="Students by gender">
          <DonutChart :slices="genders" label="Students by gender" centre-label="Students" />
        </EcPanel>
        <EcPanel v-if="s.registration?.academic_year" :title="`Registration ${s.registration.academic_year}`">
          <template #note><StatusTag kind="period" :value="s.registration.state" /></template>
          <dl class="ec-facts counts">
            <div><dt>Submitted</dt><dd>{{ s.registration.submitted ?? 0 }}</dd></div>
            <div><dt>Returned</dt><dd>{{ s.registration.returned ?? 0 }}</dd></div>
            <div><dt>Approved</dt><dd>{{ s.registration.approved ?? 0 }}</dd></div>
          </dl>
          <p v-if="s.registration.closes_on" class="ec-muted foot">Closes {{ formatDate(s.registration.closes_on) }}</p>
        </EcPanel>
        <EcPanel v-if="s.fees" :title="`Student fees ${s.fees.year}`" :note="`${collectionRate}% collected`">
          <BarList
            :rows="s.fees.by_campus.map((c) => ({ label: c.label.replace(' Campus', ''), value: c.collected, max: c.invoiced }))"
            :format="formatMoneyCompact"
            label="Fees collected against invoiced, per campus"
          />
          <p class="ec-muted foot">{{ formatMoney(s.fees.collected) }} of {{ formatMoney(s.fees.invoiced) }}</p>
        </EcPanel>
      </div>
    </div>
  </section>
</template>

<style scoped>
.home,
.board {
  display: grid;
  gap: 1.25rem;
}

.board {
  transition: opacity 0.15s ease;
}

.board.busy {
  opacity: 0.6;
}

.campus {
  min-width: 12rem;
  background: var(--ec-surface);
}

.side {
  display: grid;
  gap: 1rem;
  align-content: start;
}

.hat {
  display: grid;
  gap: 0.6rem;
}

.hat-title {
  margin: 0;
  font-size: 0.9375rem;
  color: var(--ec-ink);
}

.when.soon {
  background: var(--ec-loud-soft);
  color: var(--ec-ink);
}

.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr));
  gap: 1rem;
}

.row {
  display: grid;
  gap: 1rem;
  /* side by side, cards end level */
  align-items: stretch;
}

.row.two {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 26rem), 1fr));
}

.row.three {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
}

.row.wide-narrow {
  grid-template-columns: minmax(0, 2fr) minmax(min(100%, 20rem), 1fr);
}

.more {
  color: var(--ec-accent);
  font-size: 0.8125rem;
  font-weight: 600;
  text-decoration: none;
}

.more:hover,
.record:hover {
  text-decoration: underline;
}

.record {
  color: var(--ec-ink);
  font-weight: 600;
  text-decoration: none;
}

.none {
  margin: 0;
  padding: 1rem 1.25rem;
}

.foot {
  margin: 0.9rem 0 0;
}

.meter-col {
  width: 45%;
}

.meter {
  display: block;
  height: 0.4rem;
  border-radius: 999px;
  background: color-mix(in srgb, var(--ec-accent) 12%, white);
}

.meter span {
  display: block;
  height: 100%;
  min-width: 2px;
  border-radius: 999px;
  background: var(--ec-accent);
}

.full {
  color: var(--ec-ink);
  font-weight: 600;
}

.counts {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.counts dd {
  font-size: 1.375rem;
  font-weight: 600;
  color: var(--ec-ink);
}

@media (max-width: 1023px) {
  .row.wide-narrow {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 767px) {
  .wide {
    display: none;
  }
}

.dates {
  margin: 0;
  padding: 0;
  list-style: none;
}

.dates li {
  display: flex;
  align-items: center;
  gap: 0.9rem;
  padding: 0.6rem 1rem;
}

.dates li + li {
  border-top: 1px solid var(--ec-border-soft);
}

.when {
  flex: none;
  width: 3.6rem;
  padding: 0.2rem 0;
  border-radius: 0.5rem;
  background: var(--ec-accent-soft);
  color: var(--ec-accent);
  font-size: 0.78rem;
  font-weight: 700;
  text-align: center;
}

.what {
  flex: 1;
  display: grid;
  min-width: 0;
  font-size: 0.875rem;
}

.what .ec-muted {
  font-size: 0.78rem;
}

.title {
  font-weight: 600;
  color: var(--ec-ink);
}

.kind.meeting {
  color: var(--ec-loud);
}
</style>
