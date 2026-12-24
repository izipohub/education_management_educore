<script setup lang="ts">
import PayOnline from "@/core/payments/PayOnline.vue";
import { payFees } from "@/core/payments/api";
import { academicRecordUrl, feeStatementUrl, proofOfRegistrationUrl } from "@/core/documents";
import { BookOpen, CalendarCheck, GraduationCap, Wallet } from "@lucide/vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatTile from "@/core/ui/StatTile.vue";
import WelcomeHeader from "@/core/ui/WelcomeHeader.vue";
import Column from "primevue/column";
import DataTable from "primevue/datatable";
import Message from "primevue/message";
import { officeName } from "@/modules/records/api";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import Tag from "primevue/tag";
import { computed, onMounted, ref } from "vue";
import { formatDate, formatMoney, framework } from "@/core/format";
import StatusTag from "@/core/ui/StatusTag.vue";
import { myResults } from "@/modules/examinations/api";
import { resultLabel } from "@/modules/records/api";
import { type StudentOverview, getOverview } from "./api";
import StudiesRequestCard from "./StudiesRequestCard.vue";
import DisciplineCard from "./DisciplineCard.vue";
import ServiceRequestsCard from "./ServiceRequestsCard.vue";
import TranscriptCard from "./TranscriptCard.vue";
import BursaryCard from "@/modules/bursaries/BursaryCard.vue";
import ResidenceCard from "@/modules/residences/ResidenceCard.vue";
import MyWeek from "@/modules/teaching/MyWeek.vue";
import MyExams from "@/modules/examinations/MyExams.vue";
import MyAssessments from "./MyAssessments.vue";

const data = ref<StudentOverview | null>(null);
/** the student's pages, each its own menu item: their studies (programme, results, courses, attendance), their
 * assessments, timetable, fees and requests (transcripts, interrupting or cancelling studies, moving campus) */
type View = "studies" | "assessments" | "timetable" | "fees" | "requests";
const props = withDefaults(defineProps<{ view?: View }>(), { view: "studies" });
const TITLES: Record<Exclude<View, "studies">, string> = { assessments: "Assessments", timetable: "Timetable", fees: "Fees", requests: "Requests" };
const error = ref("");

/** the student's published results, by year */
const results = ref<Awaited<ReturnType<typeof myResults>>["results"]>([]);
const resultYears = computed(() => [...new Set(results.value.map((r) => r.academic_year))]);
onMounted(async () => {
  results.value = (await myResults().catch(() => ({ results: [] }))).results;
});

onMounted(async () => {
  try {
    data.value = await getOverview();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

const current = computed(() => data.value?.enrolments[0] ?? null);
/** today's classes, then assessments due and examinations, soonest first */
const comingUp = computed(() => {
  const a = data.value?.ahead;
  if (!a) return [];
  return [
    ...a.lessons.map((l, i) => ({ key: `l${i}`, when: `Today ${l.start_time}`, what: `${l.code ?? ""} ${l.course}`, detail: `${l.kind} · ${l.room_name}`, to: { name: "my-study-timetable" } })),
    ...a.due.map((d, i) => ({ key: `d${i}`, when: formatDate(d.due_date), what: `${d.title} due`, detail: `${d.code ?? ""} ${d.course}`, to: { name: "my-assessments" } })),
    ...a.papers.map((p, i) => ({
      key: `p${i}`,
      when: `${formatDate(p.exam_date)} ${p.start_time}`,
      what: `${p.code} examination`,
      detail: [p.course_name, p.rooms.map((r) => r.room_name).join(", ")].filter(Boolean).join(" · "),
      to: { name: "my-study-timetable" },
    })),
  ];
});
const totalCredits = computed(() => current.value?.courses.reduce((sum, c) => sum + (c.credits ?? 0), 0) ?? 0);

/** the overview's header: the day, the greeting, and the four figures a student looks for */
const day = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const greeting = computed(() => {
  const hour = new Date().getHours();
  const first = data.value?.student.name.split(" ")[0] ?? "";
  return `${hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening"}, ${first}`;
});
const latestResults = computed(() => {
  const year = resultYears.value[0];
  const rows = results.value.filter((r) => r.academic_year === year && r.result);
  const marks = rows.map((r) => r.final_mark).filter((m): m is number => m !== null);
  return {
    year,
    sat: rows.length,
    passed: rows.filter((r) => r.result === "Pass").length,
    average: marks.length ? Math.round(marks.reduce((a, b) => a + b, 0) / marks.length) : null,
  };
});
const attendanceRate = computed(() => {
  const rows = (data.value?.attendance ?? []).filter((a) => a.rate !== null);
  if (!rows.length) return null;
  return { rate: Math.round(rows.reduce((n, a) => n + (a.rate ?? 0), 0) / rows.length), below: rows.filter((a) => a.below).length };
});

const feeStatus = computed(() => {
  const fees = data.value?.fees;
  if (!fees) return null;
  if (fees.overdue > 0) return { severity: "danger", label: `${formatMoney(fees.overdue)} overdue` };
  if (fees.owing > 0 && fees.next_due) return { severity: "warn", label: `${formatMoney(fees.next_amount)} due ${formatDate(fees.next_due)}` };
  return { severity: "success", label: "Paid up" };
});
</script>

<template>
  <section class="my-studies">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="loading"><EcSkeleton shape="card" :rows="4" label="Loading" /></div>

    <template v-else>
      <Message v-for="h in data.holds" :key="h.name" severity="warn" :closable="false" class="hold">
        <strong>{{ h.office === "Registry" ? "The Registry" : h.office }} placed a hold on your studies:</strong> {{ h.reason }}.
        Registration waits until it is lifted. Contact {{ officeName(h.office) }}.
      </Message>
      <template v-if="view === 'studies'">
        <WelcomeHeader
          :eyebrow="day"
          :title="greeting"
          :chips="[current?.programme_code ?? 'Student', ...(current?.year_of_study ? [`Year ${current.year_of_study}`] : []), ...(current ? [current.mode_of_study] : [])]"
          :note="[`Student number ${data.student.number}`, data.student.campus].filter(Boolean).join(' · ')"
        />
        <div class="tiles">
          <StatTile
            label="Fees"
            :value="data.fees.owing > 0 ? formatMoney(data.fees.owing) : 'Paid up'"
            :hint="data.fees.owing > 0 ? (feeStatus?.label ?? 'owing') : `of ${formatMoney(data.fees.billed)} billed`"
            :to="{ name: 'my-fees' }"
            :action="data.fees.owing > 0 ? 'Pay' : 'Fee statement'"
            :icon="Wallet"
            highlight
          />
          <StatTile
            :label="`Courses ${current?.academic_year ?? ''}`"
            :value="current?.courses.length ?? 0"
            :hint="`${totalCredits} credits`"
            :to="{ name: 'my-assessments' }"
            action="Assessments"
            :icon="BookOpen"
            tone="blue"
          />
          <StatTile
            :label="`Results ${latestResults.year ?? ''}`"
            :value="latestResults.sat ? `${latestResults.passed} of ${latestResults.sat}` : '–'"
            :hint="latestResults.sat ? `passed${latestResults.average !== null ? ` · average ${latestResults.average}%` : ''}` : 'none published yet'"
            :icon="GraduationCap"
            tone="blue"
          />
          <StatTile
            label="Attendance"
            :value="attendanceRate ? `${attendanceRate.rate}%` : '–'"
            :hint="attendanceRate ? (attendanceRate.below ? `below the minimum in ${attendanceRate.below}` : 'of classes attended') : 'no registers yet'"
            :to="{ name: 'my-study-timetable' }"
            action="Timetable"
            :icon="CalendarCheck"
            tone="blue"
          />
        </div>
      </template>
      <PageHeader
        v-else
        :title="TITLES[view as Exclude<View, 'studies'>]"
        :subtitle="`${data.student.name} · Student number ${data.student.number}`"
      />

      <div v-if="view === 'assessments'" class="assessments"><MyAssessments /></div>

      <template v-else-if="view === 'timetable'">
        <MyWeek />
        <MyExams />
      </template>

      <template v-else-if="view === 'requests'">
        <ServiceRequestsCard />
        <ResidenceCard />
        <BursaryCard />
        <TranscriptCard />
        <StudiesRequestCard />
      </template>

      <template v-else>
      <DisciplineCard v-if="view === 'studies'" />
      <!-- the overview: what is coming up -->
      <section v-if="view === 'studies'" class="ec-card ahead" aria-labelledby="ahead-title">
        <h2 id="ahead-title">Upcoming</h2>
        <ul v-if="comingUp.length" class="ahead-list">
          <li v-for="c in comingUp" :key="c.key">
            <span class="when">{{ c.when }}</span>
            <span class="what">
              <RouterLink v-if="c.to" :to="c.to" class="what-link">{{ c.what }}</RouterLink>
              <template v-else>{{ c.what }}</template>
              <span class="sub">{{ c.detail }}</span>
            </span>
          </li>
        </ul>
        <p v-else class="sub">Nothing today, and nothing due in the next three weeks.</p>
      </section>

      <div class="cards" :class="{ single: view === 'fees' }">
        <template v-if="view === 'studies'">
        <article v-if="current" class="card programme">
          <h2>Programme</h2>
          <p class="big">{{ current.program }}</p>
          <p class="sub">
            {{ current.qualification }}<template v-if="current.nqf_level"> · {{ framework() }} level {{ current.nqf_level }}</template>
          </p>
          <dl class="facts">
            <div><dt>Offering</dt><dd>{{ current.offering }}</dd></div>
            <div><dt>Mode</dt><dd>{{ current.mode_of_study }}</dd></div>
            <div><dt>Academic year</dt><dd>{{ current.academic_year }}</dd></div>
            <div><dt>Enrolled from</dt><dd>{{ formatDate(current.enrollment_date) }}</dd></div>
          </dl>
          <a class="pdf" :href="proofOfRegistrationUrl(current.name)" target="_blank" rel="noopener">Proof of registration (PDF)</a>
          <a class="pdf" :href="academicRecordUrl(data.student.number)" target="_blank" rel="noopener">Academic record (PDF)</a>
        </article>
        <article v-else class="card">
          <h2>Programme</h2>
          <p class="sub">You are not enrolled on a programme yet.</p>
        </article>
        </template>

        <article class="card fees">
          <h2>Fees</h2>
          <p class="big">{{ formatMoney(data.fees.owing) }}</p>
          <p class="sub">owing of {{ formatMoney(data.fees.billed) }} billed</p>
          <Tag v-if="feeStatus" :severity="feeStatus.severity" :value="feeStatus.label" />
          <p v-if="data.fees.in_advance" class="sub">{{ formatMoney(data.fees.in_advance) }} paid in advance</p>
          <p v-if="data.fees.instalments.length > 1" class="sub">
            Instalments: {{ data.fees.instalments.map((i) => `${formatMoney(i.left)} by ${formatDate(i.due_date)}`).join(" · ") }}
          </p>
          <PayOnline v-if="data.fees.how_to_pay.online" :start="payFees" :amount="data.fees.next_amount || data.fees.owing" class="pay-online" />
          <dl v-if="data.fees.how_to_pay.bank.account_number" class="pay">
            <div><dt>Pay by EFT to</dt><dd>{{ data.fees.how_to_pay.bank.bank_name }} · {{ data.fees.how_to_pay.bank.account_name }}</dd></div>
            <div><dt>Account number</dt><dd>{{ data.fees.how_to_pay.bank.account_number }}<template v-if="data.fees.how_to_pay.bank.branch_code"> · branch {{ data.fees.how_to_pay.bank.branch_code }}</template></dd></div>
            <div><dt>Reference</dt><dd class="reference">{{ data.fees.how_to_pay.reference }}</dd></div>
          </dl>
          <RouterLink v-if="view === 'studies'" :to="{ name: 'my-fees' }" class="pdf">Fee statement</RouterLink>
        </article>
      </div>

      <template v-if="view === 'studies'">
      <section v-for="year in resultYears" :key="year" class="block">
        <h2>{{ year ? `Results ${year}` : "Recognised modules" }}</h2>
        <table class="results">
          <thead>
            <tr><th>Code</th><th>Course</th><th class="num">Credits</th><th class="num">Final mark</th><th>Grade</th><th>Result</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in results.filter((x) => x.academic_year === year)" :key="`${r.student_group ?? r.recognised}-${r.course}`">
              <td>{{ r.code }}</td>
              <td>{{ r.course }}</td>
              <td class="num">{{ r.credits }}</td>
              <td class="num">{{ r.final_mark ?? "" }}</td>
              <td>{{ r.grade ?? "" }}</td>
              <td><span v-if="r.recognised && r.recognised !== 'Earlier result'">{{ resultLabel(r) }}</span><StatusTag v-else kind="result" :value="r.result" /></td>
            </tr>
          </tbody>
        </table>
      </section>

      <section v-if="current" class="block">
        <h2>Courses this year <span class="sub">({{ current.courses.length }} courses, {{ totalCredits }} credits)</span></h2>
        <DataTable :value="current.courses" data-key="course" class="table" size="small">
          <Column field="code" header="Code" />
          <Column field="course" header="Course" />
          <Column field="credits" header="Credits" />
          <Column :header="`${framework()} level`">
            <template #body="{ data: course }">{{ course.nqf_level ?? "" }}</template>
          </Column>
        </DataTable>
      </section>

      <section v-if="data.attendance.some((a) => a.rate !== null)" class="block">
        <h2>Class attendance {{ data.attendance[0].academic_year }}</h2>
        <table class="results">
          <thead>
            <tr><th>Code</th><th>Course</th><th class="num">Present</th><th class="num">Absent</th><th class="num">Attendance</th></tr>
          </thead>
          <tbody>
            <tr v-for="a in data.attendance" :key="a.group">
              <td>{{ a.code }}</td>
              <td>{{ a.course }}</td>
              <td class="num">{{ a.present }}</td>
              <td class="num">{{ a.absent }}<template v-if="a.excused"> · {{ a.excused }} excused</template></td>
              <td class="num">
                <template v-if="a.rate !== null">{{ a.rate }}%</template>
                <div v-if="a.below" class="sub">Below the {{ a.minimum }}% required</div>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      </template>

      <section v-if="view === 'fees'" class="block">
        <div class="block-head">
          <h2>Fee statement</h2>
          <a class="pdf" :href="feeStatementUrl(data.student.number)" target="_blank" rel="noopener">Print statement (PDF)</a>
        </div>
        <DataTable :value="data.fees.entries" data-key="reference" class="table" size="small">
          <template #empty><p class="empty">No fees charged yet.</p></template>
          <Column header="Date">
            <template #body="{ data: entry }"><span class="nowrap">{{ formatDate(entry.date) }}</span></template>
          </Column>
          <Column header="Description">
            <template #body="{ data: entry }">
              {{ entry.description }}
              <div class="sub">{{ entry.reference }}</div>
            </template>
          </Column>
          <Column header="Charged" header-class="num" body-class="num">
            <template #body="{ data: entry }">
              <span v-if="entry.amount > 0" class="nowrap">{{ formatMoney(entry.amount) }}</span>
            </template>
          </Column>
          <Column header="Paid" header-class="num" body-class="num">
            <template #body="{ data: entry }">
              <span v-if="entry.amount < 0" class="nowrap paid">{{ formatMoney(-entry.amount) }}</span>
            </template>
          </Column>
          <Column header="Balance" header-class="num" body-class="num">
            <template #body="{ data: entry }"><strong class="nowrap">{{ formatMoney(entry.balance) }}</strong></template>
          </Column>
        </DataTable>
      </section>

      </template>
    </template>
  </section>
</template>

<style scoped>
.assessments {
  display: grid;
  gap: 1rem;
}

.loading {
  display: flex;
  justify-content: center;
  padding: 3rem;
}

.head h1 {
  margin: 0 0 0.25rem;
  font-size: 1.6rem;
}

.sub {
  margin: 0;
  font-size: 0.85rem;
  font-weight: 400;
  color: var(--ec-muted);
}

.cards {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 1rem;
  margin: 1.5rem 0;
}

.ahead {
  margin-top: 1.5rem;
  padding: 1rem 1.25rem;
}

.ahead h2 {
  margin: 0 0 0.6rem;
  font-size: 0.8rem;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--ec-muted);
}

.ahead-list {
  display: grid;
  gap: 0.55rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.ahead-list li {
  display: grid;
  grid-template-columns: 9.5rem minmax(0, 1fr);
  gap: 0.75rem;
}

.when {
  color: var(--ec-muted);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}

.what {
  display: grid;
}

.what-link {
  color: var(--ec-accent);
  font-weight: 600;
  text-decoration: none;
}

.cards.single {
  grid-template-columns: minmax(0, 32rem);
  margin-top: 0;
}


.card h2,
.block h2 {
  margin: 0 0 0.75rem;
  font-size: 0.8rem;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--ec-muted);
}

.big {
  margin: 0 0 0.25rem;
  font-size: 1.25rem;
  font-weight: 600;
}

.facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr));
  gap: 0.75rem;
  margin: 1rem 0 0;
}

.facts dt {
  font-size: 0.75rem;
  color: var(--ec-muted);
}

.facts dd {
  margin: 0.15rem 0 0;
}

.fees :deep(.p-tag) {
  margin-top: 0.75rem;
}

.block {
  margin-bottom: 1.5rem;
}

.table {
  width: 100%;
  background: var(--ec-surface);
  border: 1px solid var(--ec-border);
  border-radius: 0.75rem;
  overflow: hidden;
}

.table :deep(table) {
  width: 100%;
}

:deep(.num) {
  text-align: right;
}

:deep(th.num .p-datatable-column-header-content) {
  justify-content: flex-end;
}

.nowrap {
  white-space: nowrap;
}

.paid {
  color: var(--ec-success);
}

.empty {
  margin: 1rem 0;
  text-align: center;
  color: var(--ec-muted);
}

@media (max-width: 767px) {
  .cards {
    grid-template-columns: minmax(0, 1fr);
  }
}

.pdf {
  display: inline-block;
  margin: 0.5rem 1.25rem 0 0;
  color: var(--ec-accent);
  font-size: 0.875rem;
  font-weight: 600;
  text-decoration: none;
}

.pay-online {
  margin-top: 0.75rem;
}

.pay {
  display: grid;
  gap: 0.4rem;
  margin: 0.75rem 0 0;
  padding-top: 0.75rem;
  border-top: 1px solid var(--ec-border-soft);
  font-size: 0.85rem;
}

.pay dt {
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.pay dd {
  margin: 0.1rem 0 0;
}

/* never broken across lines: students copy it into their banking app */
.reference {
  font-weight: 700;
  white-space: nowrap;
  user-select: all;
}

.results {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
}

.results th {
  padding: 0.5rem 0.6rem;
  border-bottom: 1px solid var(--ec-border);
  color: var(--ec-muted);
  font-size: 0.75rem;
  font-weight: 600;
  text-align: left;
}

.results td {
  padding: 0.55rem 0.6rem;
  border-bottom: 1px solid var(--ec-border-soft);
}

.results .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.tabs {
  flex: 1;
}

.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr));
  gap: 1rem;
  margin-top: 1.25rem;
}
.hold {
  margin-bottom: 1rem;
}
.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
</style>
