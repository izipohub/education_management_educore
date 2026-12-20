<script setup lang="ts">
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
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
  type Incident,
  type PaperToRegister,
  type RegistersOverview,
  type SittingRegister,
  fileRegister,
  getRegister,
  getRegisters,
  openRegister,
  reopenRegister,
  saveRegister,
} from "./api";

/**
 * Sitting registers (educore.academics.integrity): after each paper an invigilator, as chief invigilator, records who
 * wrote, who was absent, late or left early, and what happened in the room. Filing it marks absences on the class's
 * draft mark sheet and opens an academic misconduct case for each suspected misconduct.
 */
type Tab = "duties" | "campus";
const route = useRoute();
const toast = useToast();
const data = ref<RegistersOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("duties");

async function load() {
  try {
    data.value = await getRegisters();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(async () => {
  await load();
  if (route.query.tab === "campus" && data.value?.is_exams_officer) tab.value = "campus";
  else if (data.value && !data.value.duties.length && data.value.is_exams_officer) tab.value = "campus";
  if (typeof route.query.register === "string") await show(route.query.register);
});

const tabs = computed(() => {
  const d = data.value;
  if (!d) return [];
  const out: { value: Tab; label: string; count?: number }[] = [{ value: "duties", label: "My papers", count: d.duties.filter((p) => p.register_status !== "Filed").length || undefined }];
  if (d.is_exams_officer) out.push({ value: "campus", label: "Campus papers", count: d.campus.filter((p) => p.overdue).length || undefined });
  return out;
});
const rows = computed<PaperToRegister[]>(() => (data.value ? data.value[tab.value] : []));

function failed(e: unknown) {
  toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
}

// --- the register ------------------------------------------------------------------------------------------------
const reg = ref<SittingRegister | null>(null);
const incidents = ref<Incident[]>([]);
const remarks = ref("");
function take(r: SittingRegister) {
  reg.value = r;
  incidents.value = r.incidents.map((i) => ({ ...i }));
  remarks.value = r.remarks ?? "";
}
async function show(name: string) {
  try {
    take(await getRegister(name));
  } catch (e) {
    failed(e);
  }
}
async function start(p: PaperToRegister) {
  if (p.register) return show(p.register);
  busy.value = true;
  try {
    take(await openRegister(p.name));
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
const attendanceOptions = computed(() => data.value?.attendance ?? []);
const studentOptions = computed(() => (reg.value?.entries ?? []).map((e) => ({ value: e.student, label: e.student_name })));
const counts = computed(() => {
  const e = reg.value?.entries ?? [];
  return { absent: e.filter((x) => x.attendance === "Absent").length, wrote: e.filter((x) => x.attendance !== "Absent").length };
});
const incidentsReady = computed(() =>
  incidents.value.every(
    (i) => i.misconduct_case || (i.kind && i.description.trim() && (i.kind !== "Suspected misconduct" || (i.student && i.misconduct_kind))),
  ),
);
const timesReady = computed(() => (reg.value?.entries ?? []).every((e) => !["Arrived late", "Left early"].includes(e.attendance) || e.at));
function addIncident() {
  incidents.value.push({ kind: "Suspected misconduct", misconduct_kind: null, student: null, at: null, description: "" });
}
async function save(thenFile = false) {
  const r = reg.value;
  if (!r || !incidentsReady.value || !timesReady.value) return;
  busy.value = true;
  try {
    let next = await saveRegister(r.name, r.entries, incidents.value, remarks.value);
    if (thenFile) {
      next = await fileRegister(r.name);
      const extra = [next.marked_absent ? `${next.marked_absent} marked absent on the mark sheet` : "", next.cases ? `${next.cases} misconduct case${next.cases === 1 ? "" : "s"} opened` : ""]
        .filter(Boolean)
        .join(", ");
      toast.add({ severity: "success", summary: "Register filed", detail: extra || undefined, life: 5000 });
      reg.value = null;
    } else {
      take(next);
      toast.add({ severity: "success", summary: "Saved", life: 2500 });
    }
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
const reopening = ref(false);
const reopenNote = ref("");
async function reopen() {
  if (!reg.value || !reopenNote.value.trim()) return;
  busy.value = true;
  try {
    take(await reopenRegister(reg.value.name, reopenNote.value));
    reopening.value = false;
    reopenNote.value = "";
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
function state(p: PaperToRegister) {
  if (p.register_status === "Filed") return "Filed";
  return `${p.register_status === "Draft" ? "Started" : "Not started"}, due ${formatDate(p.due_on)}`;
}
</script>

<template>
  <section class="page">
    <PageHeader title="Examination attendance registers" subtitle="Attendance and incidents for each examination paper, filed by the chief invigilator" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Papers" />
      <EcPanel :title="tab === 'duties' ? 'Papers you invigilated' : 'Written papers on your campus'" flush>
        <p v-if="!rows.length" class="empty">{{ tab === "duties" ? "You have no written papers to register." : "No papers have been written yet." }}</p>
        <table v-else class="ec-table">
          <thead>
            <tr>
              <th>Paper</th>
              <th>Written</th>
              <th class="num">Sitting</th>
              <th>Register</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in rows" :key="p.name">
              <td>{{ p.code }} {{ p.course_name }}<span class="sub">{{ p.student_group }}</span></td>
              <td>{{ formatDate(p.exam_date) }}<span class="sub">{{ p.start_time }} to {{ p.end_time }}</span></td>
              <td class="num">{{ p.sitting }}</td>
              <td :class="{ late: p.overdue }">{{ state(p) }}</td>
              <td class="act">
                <EcButton
                  :label="p.register_status === 'Filed' ? 'View' : p.register ? 'Continue' : 'Start register'"
                  size="sm"
                  :variant="p.register_status === 'Filed' ? 'ghost' : 'primary'"
                  :loading="busy"
                  @click="start(p)"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal
      :open="!!reg"
      :title="reg ? `${reg.course_name}, ${formatDate(reg.exam_date)}` : ''"
      :description="
        reg
          ? reg.status === 'Filed'
            ? `Filed by ${reg.chief_invigilator}: ${reg.present} wrote, ${reg.absent} absent`
            : `Due by ${formatDate(reg.due_on)}. Whoever files it is recorded as the chief invigilator.`
          : undefined
      "
      size="lg"
      @update:open="(v: boolean) => !v && (reg = null)"
    >
      <div v-if="reg" class="form">
        <Message v-if="reg.reopen_note && reg.status === 'Draft'" severity="warn" :closable="false">Reopened: {{ reg.reopen_note }}</Message>
        <table class="ec-table">
          <thead>
            <tr>
              <th>Student</th>
              <th>Attendance</th>
              <th>Time</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="e in reg.entries" :key="e.student">
              <td>{{ e.student_name }}<span class="sub">{{ e.student }}</span></td>
              <td>
                <Select v-if="reg.can_edit" v-model="e.attendance" :options="attendanceOptions" :aria-label="`Attendance of ${e.student_name}`" fluid />
                <span v-else>{{ e.attendance }}</span>
              </td>
              <td>
                <InputText
                  v-if="reg.can_edit && (e.attendance === 'Arrived late' || e.attendance === 'Left early')"
                  v-model="e.at"
                  type="time"
                  :aria-label="`Time for ${e.student_name}`"
                />
                <span v-else>{{ e.at ?? "" }}</span>
              </td>
              <td>
                <InputText v-if="reg.can_edit" v-model="e.note" :aria-label="`Note on ${e.student_name}`" fluid />
                <span v-else>{{ e.note }}</span>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="sub">{{ counts.wrote }} wrote, {{ counts.absent }} absent</p>

        <h3 class="h">Incidents</h3>
        <p v-if="!incidents.length" class="sub">No incidents recorded.</p>
        <div v-for="(i, n) in incidents" :key="n" class="incident">
          <template v-if="reg.can_edit && !i.misconduct_case">
            <EcField label="What happened" :for="`inc-kind-${n}`">
              <Select v-model="i.kind" :input-id="`inc-kind-${n}`" :options="data?.incidents ?? []" fluid />
            </EcField>
            <EcField label="Student" :for="`inc-st-${n}`" :hint="i.kind === 'Suspected misconduct' ? undefined : 'If it concerns one student'">
              <Select v-model="i.student" :input-id="`inc-st-${n}`" :options="studentOptions" option-label="label" option-value="value" show-clear filter fluid />
            </EcField>
            <EcField v-if="i.kind === 'Suspected misconduct'" label="Suspected of" :for="`inc-mk-${n}`">
              <Select v-model="i.misconduct_kind" :input-id="`inc-mk-${n}`" :options="data?.suspected_of ?? []" fluid />
            </EcField>
            <EcField label="At" :for="`inc-at-${n}`">
              <InputText :id="`inc-at-${n}`" v-model="i.at" type="time" />
            </EcField>
            <EcField label="Description" :for="`inc-d-${n}`" class="wide">
              <Textarea :id="`inc-d-${n}`" v-model="i.description" rows="2" auto-resize fluid />
            </EcField>
            <div><EcButton label="Remove" size="sm" variant="ghost" @click="incidents.splice(n, 1)" /></div>
          </template>
          <p v-else class="say">
            <strong>{{ i.kind }}</strong>
            <template v-if="i.student_name">, {{ i.student_name }}</template>
            <template v-if="i.misconduct_kind"> ({{ i.misconduct_kind.toLowerCase() }})</template>
            <template v-if="i.at"> at {{ i.at }}</template>: {{ i.description }}
            <RouterLink v-if="i.misconduct_case" class="sub" :to="{ path: '/academic-misconduct', query: { case: i.misconduct_case } }">
              Misconduct case {{ i.misconduct_case }}
            </RouterLink>
          </p>
        </div>
        <div v-if="reg.can_edit"><EcButton label="Add an incident" size="sm" variant="secondary" @click="addIncident" /></div>

        <EcField v-if="reg.can_edit" label="Remarks" for="reg-remarks">
          <Textarea id="reg-remarks" v-model="remarks" rows="2" auto-resize fluid />
        </EcField>
        <p v-else-if="reg.remarks" class="say">{{ reg.remarks }}</p>

        <template v-if="reopening">
          <EcField label="What needs correcting" for="reg-reopen" hint="The invigilators are told">
            <Textarea id="reg-reopen" v-model="reopenNote" rows="2" auto-resize fluid />
          </EcField>
        </template>
      </div>
      <template #footer>
        <EcButton label="Close" variant="ghost" @click="reg = null" />
        <template v-if="reg?.can_edit">
          <EcButton label="Save" variant="secondary" :loading="busy" :disabled="!incidentsReady || !timesReady" @click="save(false)" />
          <EcButton label="File register" :loading="busy" :disabled="!incidentsReady || !timesReady" @click="save(true)" />
        </template>
        <template v-else-if="reg?.can_reopen">
          <EcButton v-if="!reopening" label="Reopen" variant="secondary" @click="reopening = true" />
          <EcButton v-else label="Reopen register" variant="danger" :loading="busy" :disabled="!reopenNote.trim()" @click="reopen" />
        </template>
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
.late {
  color: var(--ec-danger, #b42318);
}
.act {
  text-align: right;
  white-space: nowrap;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.h {
  margin: 0.5rem 0 0;
  font-size: 0.9375rem;
}
.incident {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.5rem;
  align-items: end;
  padding-bottom: 0.5rem;
  border-bottom: 1px solid var(--ec-border);
}
.incident .wide {
  grid-column: 1 / -1;
}
.say {
  margin: 0;
  font-size: 0.875rem;
}
</style>
