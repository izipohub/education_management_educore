<script setup lang="ts">
import LoadError from "@/core/ui/LoadError.vue";
import { computed, onMounted, ref } from "vue";
import { examPermitUrl } from "@/core/documents";
import { formatDate, fromIsoDate } from "@/core/format";
import { type Paper, type Sitting, getMyExams } from "./examTimetable";

/** The signed-in student's examination papers, or the member of staff's invigilation, once the timetable is
 * published (on the Timetable tab of My studies and My modules); papers already written are kept, greyed */
const props = defineProps<{ duties?: boolean }>();
const papers = ref<Paper[]>([]);
const failed = ref(false);
const sitting = ref<Sitting | null>(null);
async function load() {
  failed.value = false;
  const mine = await getMyExams().catch(() => {
    failed.value = true;
    return null;
  });
  papers.value = (props.duties ? mine?.duties : mine?.papers) ?? [];
  sitting.value = props.duties ? null : (mine?.sitting ?? null);
}
onMounted(load);
const notCleared = computed(() => (sitting.value && sitting.value.rule !== "Not checked" && !sitting.value.cleared ? sitting.value.reasons : []));
const upcoming = computed(() => papers.value.filter((p) => !p.written).length);
const weekday = (iso: string) => fromIsoDate(iso).toLocaleDateString("en-GB", { weekday: "short" });
</script>

<template>
  <LoadError v-if="failed" what="your examinations" @retry="load" />
  <section v-if="papers.length" class="ec-card exams">
    <header class="head">
      <h2>{{ duties ? "Invigilation" : "Examinations" }}</h2>
      <span class="ec-muted">{{ papers[0].session }}{{ upcoming ? ` · ${upcoming} to come` : " · all written" }}</span>
    </header>
    <div v-if="notCleared.length" class="sitting" role="status">
      <strong>{{ sitting?.rule === "Required" ? "You may not sit your examinations until you are cleared" : "You are not cleared to sit your examinations" }}</strong>
      <div v-for="r in notCleared" :key="r" class="ec-muted">{{ r }}</div>
    </div>
    <div v-for="p in sitting?.permits ?? []" :key="p.session" class="sitting">
      <a v-if="p.available" :href="examPermitUrl(p.session)" target="_blank" rel="noopener">Download your examination permit ({{ p.session }})</a>
      <span v-else-if="p.papers" class="ec-muted">Your examination permit for {{ p.session }} can be printed from {{ formatDate(p.opens_on) }}</span>
    </div>
    <table class="ec-table">
      <thead>
        <tr><th>Date</th><th>Time</th><th>Module</th><th>Room</th><th v-if="duties" class="num">Writing</th></tr>
      </thead>
      <tbody>
        <tr v-for="p in papers" :key="p.name" :class="{ written: p.written }">
          <td class="ec-nowrap">{{ weekday(p.exam_date) }} {{ formatDate(p.exam_date) }}</td>
          <td class="ec-nowrap">{{ p.start_time }}–{{ p.end_time }}</td>
          <td>
            {{ p.course_name }}
            <div class="ec-muted">{{ p.code }}<template v-if="duties"> · {{ p.campus }}</template></div>
            <div v-if="p.barred" class="barred">Not cleared to sit</div>
            <div v-else-if="p.excepted" class="ec-muted">Allowed to sit by the Examinations Office</div>
          </td>
          <td>{{ p.rooms.map((r) => r.room_name).join(", ") }}</td>
          <td v-if="duties" class="num">{{ p.sitting }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.exams {
  overflow: hidden;
}

.sitting {
  padding: 0 1.25rem 0.75rem;
}

.barred {
  color: var(--ec-danger, #b42318);
  font-size: 0.85rem;
}

.head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.5rem 1rem;
  padding: 1rem 1.25rem 0.75rem;
}

h2 {
  margin: 0;
  font-size: 1.1rem;
}

.written td {
  color: var(--ec-muted);
}
</style>
