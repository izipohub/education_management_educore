<script setup lang="ts">
import Message from "primevue/message";
import Select from "primevue/select";
import { computed, onMounted, ref, watch } from "vue";
import { academicRecordUrl, feeStatementUrl } from "@/core/documents";
import { formatDate, formatMoney } from "@/core/format";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatTile from "@/core/ui/StatTile.vue";
import { type Ward, type WardRecord, getWard, getWards } from "./api";

/**
 * A guardian's page: each ward's modules and results, the days ahead, attendance, fees and notices. A ward shows only
 * while the student is under 18, or has chosen to share their records with this guardian.
 */
const wards = ref<Ward[] | null>(null);
const chosen = ref<string | null>(null);
const record = ref<WardRecord | null>(null);
const error = ref("");

onMounted(async () => {
  try {
    wards.value = (await getWards()).wards;
    chosen.value = wards.value[0]?.student ?? null;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

watch(chosen, async (student) => {
  record.value = null;
  if (!student) return;
  try {
    record.value = await getWard(student);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

const enrolment = computed(() => record.value?.enrolments[0] ?? null);
const lowAttendance = computed(() => record.value?.attendance.filter((a) => a.below) ?? []);
const time = (t: string) => t.slice(0, 5);
</script>

<template>
  <section class="page">
    <PageHeader title="My wards" subtitle="Results, timetable, attendance and fees of the students who share them with you">
      <template v-if="wards && wards.length > 1" #actions>
        <Select v-model="chosen" :options="wards" option-label="name" option-value="student" aria-label="Student" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!wards" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <EcPanel v-else-if="!wards.length" title="No records yet">
      <p class="ec-muted none">
        A student's records show here while they are under 18, or once they choose to share them with you in EduCore.
      </p>
    </EcPanel>
    <div v-else-if="!record" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcPanel :title="record.student.name" :note="`Student number ${record.student.number}`">
        <dl class="ec-facts">
          <div v-if="enrolment"><dt>Programme</dt><dd>{{ enrolment.program }}</dd></div>
          <div v-if="enrolment"><dt>Year</dt><dd>{{ enrolment.academic_year }}<template v-if="enrolment.year_of_study">, year {{ enrolment.year_of_study }}</template></dd></div>
          <div><dt>Campus</dt><dd>{{ record.student.campus || "Not recorded" }}</dd></div>
        </dl>
        <div class="downloads">
          <a class="pdf" :href="academicRecordUrl(record.student.number)" target="_blank" rel="noopener">Academic record (PDF)</a>
          <a v-if="record.fees" class="pdf" :href="feeStatementUrl(record.student.number)" target="_blank" rel="noopener">Fee statement (PDF)</a>
        </div>
      </EcPanel>

      <Message v-for="h in record.holds" :key="h.name" severity="warn" :closable="false">
        {{ h.office }} has placed a hold: {{ h.reason }}
      </Message>
      <Message v-if="lowAttendance.length" severity="warn" :closable="false">
        Attendance is below the minimum in {{ lowAttendance.map((a) => a.code || a.course).join(", ") }}.
      </Message>

      <div v-if="record.fees" class="tiles">
        <StatTile label="Fees owing" :value="formatMoney(record.fees.owing)" />
        <StatTile label="Overdue" :value="formatMoney(record.fees.overdue)" />
        <StatTile label="Next payment" :value="record.fees.next_due ? `${formatMoney(record.fees.next_amount)} by ${formatDate(record.fees.next_due)}` : 'Nothing due'" />
      </div>

      <EcPanel title="Notices" v-if="record.notices.length">
        <ul class="notices">
          <li v-for="n in record.notices" :key="n.name">
            <span class="who">{{ n.title }}</span>
            <span class="sub">{{ formatDate(n.published_on) }}</span>
            <p>{{ n.message }}</p>
          </li>
        </ul>
      </EcPanel>

      <EcPanel title="Modules and results" :note="record.results.academic_year ?? undefined" flush>
        <p v-if="!record.results.modules.length" class="none ec-muted">No modules this year yet.</p>
        <table v-else class="ec-table">
          <thead><tr><th>Module</th><th>Marked</th><th>Continuous assessment</th></tr></thead>
          <tbody>
            <tr v-for="m in record.results.modules" :key="m.group">
              <td>{{ m.code }} {{ m.course }}</td>
              <td>{{ m.scores_shown ? `${m.marked} of ${m.assessments.length}` : "Shown once published" }}</td>
              <td>{{ m.ca === null ? "Not yet" : `${m.ca}%` }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel title="Upcoming dates">
        <p v-if="!record.ahead.lessons.length && !record.ahead.papers.length && !record.ahead.due.length" class="none ec-muted">Nothing in the next three weeks.</p>
        <ul class="notices">
          <li v-for="l in record.ahead.lessons" :key="`${l.code}${l.start_time}`">
            <span class="who">Today {{ time(l.start_time) }} to {{ time(l.end_time) }}: {{ l.code || l.course }}</span>
            <span class="sub">{{ l.kind }}, {{ l.room_name }}</span>
          </li>
          <li v-for="d in record.ahead.due" :key="`${d.code}${d.title}`">
            <span class="who">{{ d.title }} due {{ formatDate(d.due_date) }}</span>
            <span class="sub">{{ d.code || d.course }}</span>
          </li>
          <li v-for="p in record.ahead.papers" :key="`${p.code}${p.exam_date}`">
            <span class="who">Examination {{ formatDate(p.exam_date) }} at {{ time(p.start_time) }}: {{ p.code }} {{ p.course_name }}</span>
            <span class="sub">{{ p.rooms.map((r) => r.room_name).join(", ") }}</span>
          </li>
        </ul>
      </EcPanel>

      <EcPanel title="Attendance" flush>
        <p v-if="!record.attendance.length" class="none ec-muted">No classes recorded yet.</p>
        <table v-else class="ec-table">
          <thead><tr><th>Module</th><th>Present</th><th>Absent</th><th>Rate</th></tr></thead>
          <tbody>
            <tr v-for="a in record.attendance" :key="a.group">
              <td>{{ a.code || a.course }}</td>
              <td>{{ a.present }}</td>
              <td>{{ a.absent }}</td>
              <td :class="{ warn: a.below }">{{ a.rate === null ? "Not yet" : `${a.rate}%` }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
.none {
  margin: 0;
  padding: 1rem;
  font-size: 0.875rem;
}
.downloads {
  display: flex;
  gap: 1rem;
  margin-top: 0.75rem;
  font-size: 0.875rem;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 1rem;
}
.notices {
  display: grid;
  gap: 0.75rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
.notices p {
  margin: 0.25rem 0 0;
  font-size: 0.875rem;
}
.who {
  display: block;
  font-weight: 600;
}
.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}
.warn {
  color: var(--ec-danger, #b42318);
}
</style>
