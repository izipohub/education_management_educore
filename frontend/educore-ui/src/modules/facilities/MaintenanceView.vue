<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSegmented from "@/core/ui/EcSegmented.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type ClockSettings,
  type Fault,
  type Maintenance,
  type Places,
  type Priority,
  assignFault,
  faultDone,
  getMaintenance,
  getPlaces,
  holdFault,
  hoursText,
  photoUrl,
  reopenFault,
  reportFault,
  resumeFault,
  saveResponseTimes,
  withdrawFault,
} from "./maintenance";

/**
 * Maintenance: anyone reports a fault, with a photo; the campus's Facilities Manager sets the priority and assigns a
 * technician or contractor; the technician marks it done; the reporter may reopen it within a week.
 */
type Tab = "mine" | "campus" | "jobs" | "times";
const toast = useToast();
const route = useRoute();
const data = ref<Maintenance | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>((route.query.tab as Tab) || "mine");

async function load() {
  try {
    data.value = await getMaintenance();
    if (!route.query.tab && data.value.manages.length) tab.value = "campus";
    else if (!route.query.tab && data.value.assigned.length) tab.value = "jobs";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);
async function run(action: () => Promise<Maintenance>, done: string) {
  busy.value = true;
  try {
    data.value = await action();
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
    return false;
  } finally {
    busy.value = false;
  }
}

const manages = computed(() => Boolean(data.value?.manages.length));
const tabs = computed(() => [
  ...(manages.value ? [{ value: "campus" as Tab, label: "Campus faults", count: data.value!.campus.filter((f) => f.status === "Reported").length }] : []),
  ...(data.value?.assigned.length ? [{ value: "jobs" as Tab, label: "My jobs", count: data.value.assigned.length }] : []),
  { value: "mine" as Tab, label: "My reports" },
  ...(manages.value && data.value?.can_edit_settings ? [{ value: "times" as Tab, label: "Response times" }] : []),
]);
/** a link to a tab this person doesn't have (a manager's, sent on) opens their first */
watch(tabs, (list) => {
  if (data.value && !list.some((t) => t.value === tab.value)) tab.value = list[0]!.value;
});
const where = (f: Fault) => [f.room_name, f.asset_name].filter(Boolean).join(" · ") || f.campus;
const status = (f: Fault) => (f.overdue ? "Overdue" : f.status);
function step(f: Fault): string {
  if (f.status === "Assigned") return `${f.technician_name ?? f.contractor}${f.due_by ? `, by ${formatDate(f.due_by)} ${f.due_by.slice(11, 16)}` : ""}`;
  if (f.status === "Done") return f.done_note ?? "";
  if (f.status === "On hold") return f.hold_reason ?? "";
  if (f.status === "Reported") return f.due_by ? `To be fixed by ${formatDate(f.due_by)} ${f.due_by.slice(11, 16)}` : "";
  return "";
}

// --- reporting ------------------------------------------------------------------------------------------
const reporting = ref(false);
const form = reactive({ campus: null as string | null, room: null as string | null, asset: null as string | null, title: "", description: "" });
const photo = ref<File | null>(null);
const places = ref<Places | null>(null);
function openReport() {
  Object.assign(form, { campus: data.value?.manages[0] ?? data.value?.campuses[0] ?? null, room: null, asset: null, title: "", description: "" });
  photo.value = null;
  reporting.value = true;
}
watch(
  () => form.campus,
  async (campus) => {
    places.value = null;
    form.room = form.asset = null;
    if (campus) places.value = await getPlaces(campus).catch(() => null);
  },
);
const assets = computed(() => (places.value?.assets ?? []).filter((a) => !form.room || a.room === form.room));
function pick(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0] ?? null;
  if (file && file.size > 5 * 1024 * 1024) {
    toast.add({ severity: "error", summary: "The photo is larger than 5 MB", life: 6000 });
    (e.target as HTMLInputElement).value = "";
    photo.value = null;
    return;
  }
  photo.value = file;
}
async function send() {
  const values = { campus: form.campus!, room: form.room, asset: form.asset, title: form.title.trim(), description: form.description.trim() };
  if (await run(() => reportFault(values, photo.value), "Reported to Facilities")) {
    reporting.value = false;
    tab.value = "mine";
  }
}

// --- one fault ------------------------------------------------------------------------------------------
const viewing = ref<Fault | null>(null);

// --- assigning ------------------------------------------------------------------------------------------
const assigning = ref<Fault | null>(null);
const job = reactive({ priority: "Normal" as Priority, to: "staff" as "staff" | "contractor", technician: null as string | null, contractor: null as string | null });
function openAssign(f: Fault) {
  Object.assign(job, { priority: f.priority, to: f.contractor ? "contractor" : "staff", technician: f.technician, contractor: f.contractor });
  assigning.value = f;
}
const dueText = computed(() => {
  const hours = data.value?.priorities.find((p) => p.value === job.priority)?.hours;
  return hours ? `To be fixed within ${hoursText(hours)} of being reported.` : "";
});
async function confirmAssign() {
  const f = assigning.value;
  if (!f) return;
  const to = job.to === "staff" ? { technician: job.technician } : { contractor: job.contractor };
  if (await run(() => assignFault(f.name, job.priority, to), "Assigned")) assigning.value = null;
}

// --- done, reopen, withdraw -----------------------------------------------------------------------------
const noting = ref<{ fault: Fault; action: "done" | "reopen" | "hold" } | null>(null);
const note = ref("");
async function confirmNote() {
  const n = noting.value;
  if (!n) return;
  const ok =
    n.action === "done"
      ? await run(() => faultDone(n.fault.name, note.value.trim()), "Marked fixed; the reporter is told")
      : n.action === "hold"
        ? await run(() => holdFault(n.fault.name, note.value.trim()), "On hold; the clock is stopped")
        : await run(() => reopenFault(n.fault.name, note.value.trim()), "Reopened");
  if (ok) {
    noting.value = null;
    viewing.value = null;
  }
}
async function resume(f: Fault) {
  if (await run(() => resumeFault(f.name), "Back to work; the target moves on by the time it was held")) viewing.value = null;
}
async function withdraw(f: Fault) {
  if (await run(() => withdrawFault(f.name), "Withdrawn")) viewing.value = null;
}

// --- response times -------------------------------------------------------------------------------------
const times = reactive<Record<Priority | "reopen_days", number> & ClockSettings>({
  Urgent: 4, High: 24, Normal: 72, Low: 336, reopen_days: 7,
  fault_clock: "Working hours", work_day_starts: "08:00", work_day_ends: "17:00", escalate_after: 2,
});
watch(
  () => tab.value === "times" && data.value,
  (d) => {
    if (!d) return;
    for (const p of d.priorities) times[p.value] = p.hours;
    times.reopen_days = d.reopen_days;
    Object.assign(times, d.clock);
  },
  { immediate: true },
);
</script>

<template>
  <section class="page">
    <PageHeader title="Maintenance" subtitle="Report a fault in a room or with equipment; Facilities fixes it and tells you">
      <template v-if="data" #actions>
        <EcButton label="New maintenance request" variant="primary" @click="openReport" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Maintenance" />

      <EcPanel v-if="tab === 'mine'" title="My reports" flush>
        <p v-if="!data.mine.length" class="empty ec-muted">Nothing reported. Report a broken window, a leak, a projector that won't start; add a photo if you can.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Fault</th><th>Where</th><th>Reported</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="f in data.mine" :key="f.name">
              <td>{{ f.title }}</td>
              <td>{{ where(f) }}</td>
              <td>{{ formatDate(f.creation) }}</td>
              <td><StatusTag kind="fault" :value="f.status" /><span class="sub">{{ step(f) }}</span></td>
              <td class="act">
                <EcButton v-if="f.can_reopen" label="Still not right" variant="ghost" size="sm" @click="(noting = { fault: f, action: 'reopen' }), (note = '')" />
                <EcButton label="Open" variant="ghost" size="sm" @click="viewing = f" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'campus'" :title="`Faults on ${data.manages.join(', ')}`" note="Open faults by when they are due, and those fixed in the last two weeks" flush>
        <p v-if="!data.campus.length" class="empty ec-muted">No faults reported.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Fault</th><th>Where</th><th>Priority</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="f in data.campus" :key="f.name">
              <td>
                <button type="button" class="linkish" @click="viewing = f">{{ f.title }}</button>
                <span class="sub">{{ f.reporter_name }} ({{ f.reporter_kind.toLowerCase() }}), {{ formatDate(f.creation) }}<template v-if="f.reopened"> · reopened</template></span>
              </td>
              <td>{{ where(f) }}</td>
              <td><StatusTag kind="fault" :value="f.priority" /></td>
              <td><StatusTag kind="fault" :value="status(f)" /><span class="sub">{{ step(f) }}</span></td>
              <td class="act">
                <EcButton v-if="f.can_assign" :label="f.status === 'Reported' ? 'Assign' : 'Reassign'" :variant="f.status === 'Reported' ? 'primary' : 'ghost'" size="sm" @click="openAssign(f)" />
                <EcButton v-if="f.can_done" label="Fixed" variant="ghost" size="sm" @click="(noting = { fault: f, action: 'done' }), (note = '')" />
                <EcButton v-if="f.can_hold" label="On hold" variant="ghost" size="sm" @click="(noting = { fault: f, action: 'hold' }), (note = '')" />
                <EcButton v-if="f.can_resume" label="Resume" variant="ghost" size="sm" @click="resume(f)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'jobs'" title="My jobs" note="Faults assigned to you, by when they are due" flush>
        <table class="ec-table">
          <thead>
            <tr><th>Fault</th><th>Where</th><th>Priority</th><th>Due</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="f in data.assigned" :key="f.name">
              <td>
                <button type="button" class="linkish" @click="viewing = f">{{ f.title }}</button>
                <span v-if="f.reopen_note" class="sub">Reopened: {{ f.reopen_note }}</span>
              </td>
              <td>{{ where(f) }}</td>
              <td><StatusTag kind="fault" :value="f.priority" /></td>
              <td>
                <StatusTag v-if="f.overdue" kind="fault" value="Overdue" />
                <StatusTag v-else-if="f.status === 'On hold'" kind="fault" value="On hold" />
                <span class="sub">{{ f.status === "On hold" ? f.hold_reason : f.due_by ? `${formatDate(f.due_by)} ${f.due_by.slice(11, 16)}` : "" }}</span>
              </td>
              <td class="act">
                <EcButton v-if="f.can_done" label="Fixed" variant="primary" size="sm" @click="(noting = { fault: f, action: 'done' }), (note = '')" />
                <EcButton v-if="f.can_hold" label="On hold" variant="ghost" size="sm" @click="(noting = { fault: f, action: 'hold' }), (note = '')" />
                <EcButton v-if="f.can_resume" label="Resume" variant="primary" size="sm" @click="resume(f)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'times'" title="Response times" note="How soon a fault is to be fixed after it is reported; one later is overdue">
        <div class="times">
          <EcField v-for="p in data.priorities" :key="p.value" :label="p.value" :for="`rt-${p.value}`" hint="Hours">
            <InputNumber v-model="times[p.value]" :input-id="`rt-${p.value}`" :min="1" fluid />
          </EcField>
          <EcField label="Reopen within" for="rt-reopen" hint="Days after it is fixed">
            <InputNumber v-model="times.reopen_days" input-id="rt-reopen" :min="1" fluid />
          </EcField>
        </div>
        <div class="times">
          <EcField label="Hours count" for="rt-clock" hint="Working hours skip nights, weekends and holidays">
            <Select v-model="times.fault_clock" input-id="rt-clock" :options="['Working hours', 'All hours']" fluid />
          </EcField>
          <template v-if="times.fault_clock === 'Working hours'">
            <EcField label="Working day starts" for="rt-starts" hint="24-hour, e.g. 08:00">
              <InputText id="rt-starts" v-model="times.work_day_starts" fluid />
            </EcField>
            <EcField label="Working day ends" for="rt-ends" hint="24-hour, e.g. 17:00">
              <InputText id="rt-ends" v-model="times.work_day_ends" fluid />
            </EcField>
          </template>
          <EcField label="Escalate further after" for="rt-escalate" hint="Times the target: then the managers' line managers are told">
            <InputNumber v-model="times.escalate_after" input-id="rt-escalate" :min="1.1" :max="10" :min-fraction-digits="0" :max-fraction-digits="1" fluid />
          </EcField>
        </div>
        <template #footer>
          <EcButton label="Save" variant="primary" :loading="busy" @click="run(() => saveResponseTimes(times), 'Response times saved')" />
        </template>
      </EcPanel>
    </template>
  </section>

  <EcModal :open="reporting" title="New maintenance request" description="Facilities is told at once; you hear when it is fixed." size="lg" @update:open="(v: boolean) => !v && (reporting = false)">
    <div class="grid">
      <EcField label="Campus" for="mt-campus">
        <Select v-model="form.campus" input-id="mt-campus" :options="data?.campuses ?? []" fluid />
      </EcField>
      <EcField label="Room" for="mt-room" hint="Optional">
        <Select v-model="form.room" input-id="mt-room" :options="places?.rooms ?? []" option-label="room_name" option-value="name" filter show-clear fluid />
      </EcField>
    </div>
    <EcField v-if="assets.length" label="Equipment" for="mt-asset" hint="Optional">
      <Select v-model="form.asset" input-id="mt-asset" :options="assets" option-label="asset_name" option-value="name" filter show-clear fluid />
    </EcField>
    <EcField label="What is wrong" for="mt-title">
      <InputText id="mt-title" v-model="form.title" placeholder="Broken window, leaking tap, projector won't start" fluid />
    </EcField>
    <EcField label="Details" for="mt-desc" hint="Where exactly, and since when">
      <Textarea id="mt-desc" v-model="form.description" rows="3" auto-resize fluid />
    </EcField>
    <EcField label="Photo" for="mt-photo" hint="Optional; JPG or PNG up to 5 MB">
      <input id="mt-photo" type="file" accept="image/jpeg,image/png" @change="pick" />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="reporting = false" />
      <EcButton label="Report" variant="primary" :disabled="!form.campus || !form.title.trim() || !form.description.trim()" :loading="busy" @click="send" />
    </template>
  </EcModal>

  <EcModal :open="viewing !== null" :title="viewing?.title ?? ''" :description="viewing ? `${viewing.name} · ${where(viewing)}` : ''" size="lg" @update:open="(v: boolean) => !v && (viewing = null)">
    <template v-if="viewing">
      <p><StatusTag kind="fault" :value="status(viewing)" /> <StatusTag kind="fault" :value="viewing.priority" /></p>
      <p class="desc">{{ viewing.description }}</p>
      <img v-if="viewing.photo" :src="photoUrl(viewing.name)" :alt="`Photo of ${viewing.title}`" class="photo" />
      <dl class="facts">
        <dt>Reported</dt>
        <dd>{{ viewing.reporter_name }}, {{ formatDate(viewing.creation) }} {{ viewing.creation.slice(11, 16) }}</dd>
        <template v-if="viewing.due_by && viewing.status !== 'Done'"><dt>Due</dt><dd>{{ formatDate(viewing.due_by) }} {{ viewing.due_by.slice(11, 16) }}</dd></template>
        <template v-if="viewing.technician_name || viewing.contractor"><dt>Assigned to</dt><dd>{{ viewing.technician_name ?? viewing.contractor }}</dd></template>
        <template v-if="viewing.reopen_note"><dt>Reopened</dt><dd>{{ viewing.reopen_note }}</dd></template>
        <template v-if="viewing.done_on"><dt>Fixed</dt><dd>{{ formatDate(viewing.done_on) }}: {{ viewing.done_note }}</dd></template>
      </dl>
      <p v-if="viewing.can_reopen" class="ec-muted hint">Not right? You can reopen it within {{ data?.reopen_days }} days of the fix.</p>
    </template>
    <template #footer>
      <EcButton v-if="viewing?.can_withdraw" label="Withdraw" variant="danger" :loading="busy" @click="withdraw(viewing!)" />
      <EcButton v-if="viewing?.can_reopen" label="Still not right" variant="ghost" @click="(noting = { fault: viewing!, action: 'reopen' }), (note = '')" />
      <EcButton label="Close" variant="ghost" @click="viewing = null" />
    </template>
  </EcModal>

  <EcModal :open="assigning !== null" :title="assigning ? `Assign: ${assigning.title}` : ''" :description="assigning ? where(assigning) : ''" @update:open="(v: boolean) => !v && (assigning = null)">
    <EcField label="Priority" for="as-priority" :hint="dueText">
      <Select v-model="job.priority" input-id="as-priority" :options="(data?.priorities ?? []).map((p) => p.value)" fluid />
    </EcField>
    <EcSegmented
      v-model="job.to"
      :options="[
        { value: 'staff', label: 'Our technician' },
        { value: 'contractor', label: 'A contractor' },
      ]"
      label="Who fixes it"
    />
    <EcField v-if="job.to === 'staff'" label="Technician" for="as-tech" hint="Told by email">
      <Select v-model="job.technician" input-id="as-tech" :options="data?.technicians ?? []" option-label="employee_name" option-value="name" filter fluid />
    </EcField>
    <EcField v-else label="Contractor" for="as-contractor" hint="A supplier in the back office">
      <Select v-model="job.contractor" input-id="as-contractor" :options="data?.contractors ?? []" filter fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="assigning = null" />
      <EcButton label="Assign" variant="primary" :disabled="job.to === 'staff' ? !job.technician : !job.contractor" :loading="busy" @click="confirmAssign" />
    </template>
  </EcModal>

  <EcModal
    :open="noting !== null"
    :title="noting ? `${noting.action === 'done' ? 'Fixed' : noting.action === 'hold' ? 'On hold' : 'Still not right'}: ${noting.fault.title}` : ''"
    :description="
      noting?.action === 'done'
        ? 'The reporter is told and may reopen it if it is not right.'
        : noting?.action === 'hold'
          ? 'The clock stops while it waits; the target moves on by the time it was held.'
          : 'It goes back to whoever fixed it, with a new target from now.'
    "
    @update:open="(v: boolean) => !v && (noting = null)"
  >
    <EcField :label="noting?.action === 'done' ? 'What was done' : noting?.action === 'hold' ? 'What it waits for' : 'What is still wrong'" for="mt-note">
      <Textarea id="mt-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="noting = null" />
      <EcButton :label="noting?.action === 'done' ? 'Mark fixed' : noting?.action === 'hold' ? 'Put on hold' : 'Reopen'" variant="primary" :disabled="!note.trim()" :loading="busy" @click="confirmNote" />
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

.act {
  text-align: right;
  white-space: nowrap;
}

.act :deep(button + button) {
  margin-left: 0.4rem;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.times {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 0.75rem;
}

.desc {
  white-space: pre-line;
}

.photo {
  display: block;
  max-width: 100%;
  max-height: 22rem;
  margin: 0.5rem 0;
  border-radius: 8px;
}

.facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0.35rem 1rem;
  margin: 1rem 0 0;
  font-size: 0.875rem;
}

.facts dt {
  color: var(--ec-muted);
}

.facts dd {
  margin: 0;
}

.hint {
  margin: 0.75rem 0 0;
  font-size: 0.8125rem;
}

.linkish {
  padding: 0;
  border: 0;
  background: none;
  color: var(--ec-primary, inherit);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
</style>
