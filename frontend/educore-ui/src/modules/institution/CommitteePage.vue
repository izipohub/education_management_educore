<script setup lang="ts">
import { Pencil } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import InputNumber from "primevue/inputnumber";
import { computed, ref, watch } from "vue";
import { formatDate, fromIsoDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type Attendance,
  type Committee,
  confirmMinutes,
  saveAttendance,
  saveMinutes,
  type Meeting,
  type Member,
  type Resolution,
  rescindResolution,
  getCommittee,
  listFaculties,
  listStaff,
  saveCommittee,
  saveMeeting,
  saveResolution,
  subjectLink,
} from "./committees";

/**
 * A committee: its resolutions (what other records cite: a curriculum version the Senate approved, an appeal
 * decided, a policy approved), its meetings and its members. The Registrar's office sets up the committee and its
 * members; its secretary records the meetings and resolutions.
 */
const props = defineProps<{ name: string }>();
const toast = useToast();
const data = ref<Committee | null>(null);
const error = ref("");

watch(
  () => props.name,
  async () => {
    data.value = null;
    error.value = "";
    try {
      data.value = await getCommittee(props.name);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);

const saving = ref(false);
async function run(action: () => Promise<Committee>, done: string): Promise<boolean> {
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

const subtitle = computed(() => (data.value ? [data.value.name.toLowerCase().includes(data.value.kind.toLowerCase()) ? "" : data.value.kind, data.value.faculty_name, data.value.active ? "" : "No longer meets"].filter(Boolean).join(" · ") : ""));
const current = computed(() => (data.value?.members ?? []).filter((m) => m.in_office));
const former = computed(() => (data.value?.members ?? []).filter((m) => !m.in_office));
const term = (m: Member) => (m.until ? `until ${formatDate(m.until)}` : m.from_date ? `since ${formatDate(m.from_date)}` : "");
const breakable = (reference: string) => reference.replaceAll("/", "/​");
const meetingLabel = (name: string | null) => {
  const m = data.value?.meetings.find((x) => x.name === name);
  return m ? `Meeting of ${formatDate(m.meeting_date)}` : "";
};

// resolutions
const editingResolution = ref<string | null | undefined>(undefined);
const resolution = ref({ reference: "", resolved_on: null as Date | null, title: "", decision: "", meeting: null as string | null });
const meetingOptions = computed(() => (data.value?.meetings ?? []).filter((m) => m.status === "Held").map((m) => ({ value: m.name, label: formatDate(m.meeting_date) })));
function startResolution(r?: Resolution) {
  const held = data.value?.meetings.find((m) => m.status === "Held");
  resolution.value = {
    reference: r?.reference ?? "",
    resolved_on: r ? fromIsoDate(r.resolved_on) : held ? fromIsoDate(held.meeting_date) : null,
    title: r?.title ?? "",
    decision: r?.decision ?? "",
    meeting: r ? r.meeting : (held?.name ?? null),
  };
  editingResolution.value = r ? r.name : null;
}
watch(
  () => resolution.value.meeting,
  (meeting) => {
    const m = data.value?.meetings.find((x) => x.name === meeting);
    if (m && editingResolution.value === null) resolution.value.resolved_on = fromIsoDate(m.meeting_date);
  },
);
async function storeResolution() {
  const r = resolution.value;
  if (!data.value || !r.reference.trim() || !r.title.trim() || !r.resolved_on) return;
  const values = { reference: r.reference.trim(), resolved_on: toIsoDate(r.resolved_on), title: r.title, decision: r.decision, meeting: r.meeting };
  if (await run(() => saveResolution(data.value!.name, editingResolution.value ?? null, values), "Resolution recorded")) editingResolution.value = undefined;
}
const editedResolution = computed(() => data.value?.resolutions.find((r) => r.name === editingResolution.value));
// set aside: kept in the register, marked Rescinded (never deleted)
const rescinding = ref<Resolution | null>(null);
const rescindReason = ref("");
async function storeRescind() {
  const r = rescinding.value;
  if (r && rescindReason.value.trim() && (await run(() => rescindResolution(r.name, rescindReason.value), "Resolution rescinded"))) {
    rescinding.value = null;
    editingResolution.value = undefined;
  }
}

// meetings
const editingMeeting = ref<string | null | undefined>(undefined);
const meeting = ref({ meeting_date: null as Date | null, status: "Scheduled" as Meeting["status"], venue: "", notes: "" });
function startMeeting(m?: Meeting) {
  meeting.value = { meeting_date: m ? fromIsoDate(m.meeting_date) : null, status: m?.status ?? "Scheduled", venue: m?.venue ?? "", notes: m?.notes ?? "" };
  editingMeeting.value = m ? m.name : null;
}
async function storeMeeting() {
  const m = meeting.value;
  if (!data.value || !m.meeting_date) return;
  const values = { meeting_date: toIsoDate(m.meeting_date), status: m.status, venue: m.venue, notes: m.notes };
  if (await run(() => saveMeeting(data.value!.name, editingMeeting.value ?? null, values), "Meeting saved")) editingMeeting.value = undefined;
}

// a meeting held: who attended (the quorum), and its minutes, confirmed at a later meeting
const recording = ref<Meeting | null>(null);
const rows = ref<Attendance[]>([]);
const minutes = ref("");
const confirmAt = ref<string | null>(null);
function startRecord(m: Meeting) {
  const serving = (data.value?.members ?? []).filter((x) => x.in_office);
  const had = new Map((m.attendance ?? []).map((a) => [a.member_name, a.attendance]));
  rows.value = serving.map((x) => ({ member_name: x.member_name, member_role: x.role, attendance: had.get(x.member_name) ?? "Present" }));
  minutes.value = m.minutes ?? "";
  confirmAt.value = null;
  recording.value = m;
}
const present = computed(() => rows.value.filter((r) => r.attendance === "Present").length);
const laterHeld = computed(() =>
  (data.value?.meetings ?? []).filter((m) => m.status === "Held" && recording.value && m.meeting_date > recording.value.meeting_date).map((m) => ({ value: m.name, label: formatDate(m.meeting_date) })),
);
async function storeRecord() {
  const m = recording.value;
  if (!m) return;
  let ok = await run(() => saveAttendance(m.name, rows.value), "Attendance saved");
  if (ok && m.minutes_status !== "Confirmed" && minutes.value.trim() !== (m.minutes ?? "")) ok = await run(() => saveMinutes(m.name, minutes.value), "Minutes saved");
  if (ok && confirmAt.value) ok = await run(() => confirmMinutes(m.name, confirmAt.value!), "Minutes confirmed");
  if (ok) recording.value = null;
}

// members (the Registrar's office): one at a time, the whole list saved
const staff = ref<{ value: string; label: string }[]>([]);
const editingMember = ref<number | null | undefined>(undefined); // index in data.members; null: new
const member = ref({ user: null as string | null, member_name: "", role: "Member", from_date: null as Date | null, until: null as Date | null });
async function startMember(m?: Member) {
  const all = data.value?.members ?? [];
  member.value = {
    user: m?.user ?? null,
    member_name: m?.member_name ?? "",
    role: m?.role ?? "Member",
    from_date: m?.from_date ? fromIsoDate(m.from_date) : null,
    until: m?.until ? fromIsoDate(m.until) : null,
  };
  editingMember.value = m ? all.indexOf(m) : null;
  if (!staff.value.length) staff.value = await listStaff().catch(() => []);
}
watch(
  () => member.value.user,
  (user) => {
    const s = staff.value.find((x) => x.value === user);
    if (s) member.value.member_name = s.label;
  },
);
const plain = (m: Member): Member => ({ name: m.name, member_name: m.member_name, user: m.user, role: m.role, from_date: m.from_date, until: m.until });
function input(members: Member[]) {
  const d = data.value!;
  return { kind: d.kind, faculty: d.faculty, active: d.active, terms_of_reference: d.terms_of_reference ?? "", members: members.map(plain), quorum: d.own_quorum };
}
async function storeMember() {
  const m = member.value;
  if (!data.value || !m.member_name.trim()) return;
  const row: Member = { member_name: m.member_name.trim(), user: m.user, role: m.role, from_date: m.from_date ? toIsoDate(m.from_date) : null, until: m.until ? toIsoDate(m.until) : null };
  const members = [...data.value.members];
  if (editingMember.value === null || editingMember.value === undefined) members.push(row);
  else members[editingMember.value] = { ...row, name: members[editingMember.value]!.name };
  if (await run(() => saveCommittee(data.value!.name, input(members)), "Members saved")) editingMember.value = undefined;
}
// a member who no longer serves: their term ends today (they stay on record as a former member)
async function endMembership() {
  if (!data.value || editingMember.value === null || editingMember.value === undefined) return;
  const today = toIsoDate(new Date());
  const members = data.value.members.map((m, i) => (i === editingMember.value ? { ...m, until: today } : m));
  if (await run(() => saveCommittee(data.value!.name, input(members)), "Membership ended")) editingMember.value = undefined;
}

// the committee itself
const faculties = ref<{ value: string; label: string }[]>([]);
const editingAbout = ref(false);
const about = ref({ kind: "", faculty: null as string | null, active: true, terms_of_reference: "", quorum: null as number | null });
async function startAbout() {
  const d = data.value!;
  about.value = { kind: d.kind, faculty: d.faculty, active: d.active, terms_of_reference: d.terms_of_reference ?? "", quorum: d.own_quorum };
  editingAbout.value = true;
  if (!faculties.value.length) faculties.value = await listFaculties().catch(() => []);
}
async function storeAbout() {
  const d = data.value!;
  if (await run(() => saveCommittee(d.name, { ...about.value, quorum: about.value.quorum ?? 0, members: d.members.map(plain) }), "Committee saved")) editingAbout.value = false;
}
</script>

<template>
  <RecordPage :back="{ to: { name: 'committees' }, label: 'Committees' }" :title="data?.name" :subtitle="subtitle" :error="error">
    <template v-if="data">
      <EcPanel title="Resolutions" flush>
        <table class="ec-table">
          <colgroup>
            <col class="c-ref" />
            <col class="c-date" />
            <col />
            <col v-if="data.can_record" class="c-edit" />
          </colgroup>
          <thead>
            <tr>
              <th>Reference</th>
              <th>Date</th>
              <th>Resolution</th>
              <th v-if="data.can_record" aria-hidden="true"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in data.resolutions" :key="r.name" :class="{ rescinded: r.status === 'Rescinded' }">
              <td>{{ breakable(r.reference) }}</td>
              <td class="ec-nowrap">{{ formatDate(r.resolved_on) }}</td>
              <td>
                <span class="what">{{ r.title }}</span>
                <span v-if="r.status === 'Rescinded'" class="sub">Rescinded {{ formatDate(r.rescinded_on) }}: {{ r.rescinded_reason }}</span>
                <span v-if="r.decision" class="sub">{{ r.decision }}</span>
                <span v-if="subjectLink(r.subject)" class="sub">
                  <RouterLink v-if="subjectLink(r.subject)!.to" :to="subjectLink(r.subject)!.to">{{ subjectLink(r.subject)!.label }}</RouterLink>
                  <template v-else>{{ subjectLink(r.subject)!.label }}</template>
                </span>
              </td>
              <td v-if="data.can_record" class="num">
                <EcButton v-if="r.status !== 'Rescinded'" :icon="Pencil" size="sm" variant="ghost" :aria-label="`Correct ${r.reference}`" @click="startResolution(r)" />
              </td>
            </tr>
            <tr v-if="!data.resolutions.length">
              <td :colspan="data.can_record ? 4 : 3" class="ec-muted">
                {{ data.confidential ? "Kept for the committee's members and the Registrar's office" : "No resolutions recorded" }}
              </td>
            </tr>
          </tbody>
        </table>
        <template v-if="data.can_record" #footer>
          <div class="actions"><EcButton label="Record a resolution" variant="secondary" @click="startResolution()" /></div>
        </template>
      </EcPanel>

      <EcPanel title="Meetings" flush>
        <table class="ec-table">
          <colgroup>
            <col class="c-date" />
            <col class="c-status" />
            <col />
            <col v-if="data.can_record" class="c-edit" />
          </colgroup>
          <thead>
            <tr>
              <th>Date</th>
              <th>Status</th>
              <th>Venue</th>
              <th v-if="data.can_record" aria-hidden="true"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in data.meetings" :key="m.name">
              <td class="ec-nowrap">{{ formatDate(m.meeting_date) }}</td>
              <td><StatusTag kind="meeting" :value="m.status" /></td>
              <td>
                {{ m.venue ?? "" }}
                <span v-if="m.notes" class="sub">{{ m.notes }}</span>
                <span v-if="m.status === 'Held' && m.attendance?.length" class="sub">
                  {{ m.present }} present, quorum {{ m.quorum }}{{ m.quorate ? "" : ": no quorum" }}
                </span>
                <span v-if="m.minutes_status" class="sub">Minutes {{ m.minutes_status === "Confirmed" ? "confirmed" : "in draft" }}</span>
              </td>
              <td v-if="data.can_record" class="num">
                <EcButton v-if="m.status === 'Held'" label="Attendance and minutes" size="sm" variant="ghost" @click="startRecord(m)" />
                <EcButton :icon="Pencil" size="sm" variant="ghost" :aria-label="`Change the meeting of ${formatDate(m.meeting_date)}`" @click="startMeeting(m)" />
              </td>
            </tr>
            <tr v-if="!data.meetings.length">
              <td :colspan="data.can_record ? 4 : 3" class="ec-muted">No meetings recorded</td>
            </tr>
          </tbody>
        </table>
        <template v-if="data.can_record" #footer>
          <div class="actions"><EcButton label="Add a meeting" variant="secondary" @click="startMeeting()" /></div>
        </template>
      </EcPanel>
    </template>

    <template v-if="data" #aside>
      <EcPanel title="Members" :note="`${current.length} in office`">
        <ul class="members">
          <li v-for="m in current" :key="m.name">
            <span>
              {{ m.member_name }}
              <span class="sub">{{ [m.role, term(m)].filter(Boolean).join(" · ") }}</span>
            </span>
            <EcButton v-if="data.can_edit" :icon="Pencil" size="sm" variant="ghost" :aria-label="`Change ${m.member_name}`" @click="startMember(m)" />
          </li>
          <li v-if="!current.length" class="ec-muted">No members in office</li>
        </ul>
        <details v-if="former.length" class="former">
          <summary>Former and future members ({{ former.length }})</summary>
          <ul class="members">
            <li v-for="m in former" :key="m.name">
              <span>
                {{ m.member_name }}
                <span class="sub">{{ [m.role, m.from_date ? `${formatDate(m.from_date)} to ${formatDate(m.until)}` : term(m)].filter(Boolean).join(" · ") }}</span>
              </span>
              <EcButton v-if="data.can_edit" :icon="Pencil" size="sm" variant="ghost" :aria-label="`Change ${m.member_name}`" @click="startMember(m)" />
            </li>
          </ul>
        </details>
        <template v-if="data.can_edit" #footer>
          <EcButton label="Add a member" variant="ghost" size="sm" @click="startMember()" />
        </template>
      </EcPanel>
      <EcPanel title="Terms of reference">
        <p class="terms">{{ data.terms_of_reference ?? "Not set" }}</p>
        <template v-if="data.can_edit" #footer>
          <EcButton label="Change" variant="ghost" size="sm" @click="startAbout" />
        </template>
      </EcPanel>
    </template>
  </RecordPage>

  <EcModal :open="editingResolution !== undefined" :title="editingResolution ? 'Correct the resolution' : 'Record a resolution'" size="md" @update:open="(v: boolean) => !v && (editingResolution = undefined)">
    <div class="pair">
      <EcField label="Reference" for="r-ref">
        <InputText id="r-ref" v-model="resolution.reference" placeholder="e.g. SEN/2026/14" fluid />
      </EcField>
      <EcField label="Meeting" for="r-meeting">
        <Select v-model="resolution.meeting" input-id="r-meeting" :options="meetingOptions" option-label="label" option-value="value" placeholder="Not at a meeting" show-clear fluid />
      </EcField>
    </div>
    <EcField label="Date" for="r-date">
      <DatePicker v-model="resolution.resolved_on" input-id="r-date" date-format="dd-mm-yy" :max-date="new Date()" show-icon fluid />
    </EcField>
    <EcField label="Resolution" for="r-title">
      <InputText id="r-title" v-model="resolution.title" placeholder="e.g. Assessment Policy version 3.0 approved" fluid />
    </EcField>
    <EcField label="Details (optional)" for="r-decision">
      <Textarea id="r-decision" v-model="resolution.decision" rows="3" auto-resize fluid />
    </EcField>
    <p v-if="editedResolution && meetingLabel(editedResolution.meeting)" class="ec-muted hint">{{ meetingLabel(editedResolution.meeting) }}</p>
    <template #footer>
      <EcButton v-if="editingResolution && editedResolution && !editedResolution.subject" label="Rescind" variant="quiet-danger" class="remove" :disabled="saving" @click="(rescinding = editedResolution), (rescindReason = '')" />
      <EcButton label="Cancel" variant="ghost" @click="editingResolution = undefined" />
      <EcButton label="Save" variant="primary" :disabled="!resolution.reference.trim() || !resolution.title.trim() || !resolution.resolved_on" :loading="saving" @click="storeResolution" />
    </template>
  </EcModal>

  <EcModal :open="rescinding !== null" :title="`Rescind ${rescinding?.reference ?? ''}`" description="It stays in the register, marked Rescinded, and can no longer be cited." @update:open="(v: boolean) => !v && (rescinding = null)">
    <EcField label="Why" for="rescind-reason">
      <Textarea id="rescind-reason" v-model="rescindReason" rows="2" auto-resize placeholder="e.g. Recorded in error; rescinded by the committee on ..." fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="rescinding = null" />
      <EcButton label="Rescind" variant="danger" :disabled="!rescindReason.trim()" :loading="saving" @click="storeRescind" />
    </template>
  </EcModal>

  <EcModal :open="editingMeeting !== undefined" :title="editingMeeting ? 'Change the meeting' : 'Add a meeting'" @update:open="(v: boolean) => !v && (editingMeeting = undefined)">
    <div class="pair">
      <EcField label="Date" for="m-date">
        <DatePicker v-model="meeting.meeting_date" input-id="m-date" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="Status" for="m-status">
        <Select v-model="meeting.status" input-id="m-status" :options="['Scheduled', 'Held', 'Cancelled']" fluid />
      </EcField>
    </div>
    <EcField label="Venue" for="m-venue">
      <InputText id="m-venue" v-model="meeting.venue" fluid />
    </EcField>
    <EcField label="Notes" for="m-notes">
      <Textarea id="m-notes" v-model="meeting.notes" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingMeeting = undefined" />
      <EcButton label="Save" variant="primary" :disabled="!meeting.meeting_date" :loading="saving" @click="storeMeeting" />
    </template>
  </EcModal>

  <EcModal :open="editingMember !== undefined" :title="editingMember === null ? 'Add a member' : 'Change the member'" size="md" @update:open="(v: boolean) => !v && (editingMember = undefined)">
    <EcField label="Staff member" for="mb-user">
      <Select v-model="member.user" input-id="mb-user" :options="staff" option-label="label" option-value="value" filter placeholder="Someone outside the staff" show-clear fluid />
    </EcField>
    <div class="pair">
      <EcField label="Name" for="mb-name">
        <InputText id="mb-name" v-model="member.member_name" fluid />
      </EcField>
      <EcField label="Role" for="mb-role">
        <Select v-model="member.role" input-id="mb-role" :options="data?.roles ?? []" fluid />
      </EcField>
    </div>
    <div class="pair">
      <EcField label="From" for="mb-from">
        <DatePicker v-model="member.from_date" input-id="mb-from" date-format="dd-mm-yy" show-icon show-clear fluid />
      </EcField>
      <EcField label="Until" for="mb-until">
        <DatePicker v-model="member.until" input-id="mb-until" date-format="dd-mm-yy" show-icon show-clear fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton v-if="editingMember !== null && !member.until" label="End membership" variant="quiet-danger" class="remove" :disabled="saving" @click="endMembership" />
      <EcButton label="Cancel" variant="ghost" @click="editingMember = undefined" />
      <EcButton label="Save" variant="primary" :disabled="!member.member_name.trim()" :loading="saving" @click="storeMember" />
    </template>
  </EcModal>

  <EcModal :open="recording !== null" :title="recording ? `Meeting of ${formatDate(recording.meeting_date)}` : ''" size="md" @update:open="(v: boolean) => !v && (recording = null)">
    <p class="ec-muted">{{ present }} present; {{ data?.quorum }} needed for a quorum{{ present >= (data?.quorum ?? 0) ? "" : ". Without one, it cannot resolve" }}</p>
    <table class="ec-table">
      <tbody>
        <tr v-for="r in rows" :key="r.member_name">
          <td>{{ r.member_name }}<span class="sub">{{ r.member_role }}</span></td>
          <td><Select v-model="r.attendance" :options="['Present', 'Apologies', 'Absent']" size="small" :aria-label="`${r.member_name}'s attendance`" /></td>
        </tr>
      </tbody>
    </table>
    <EcField label="Minutes" for="m-minutes" :hint="recording?.minutes_status === 'Confirmed' ? 'Confirmed: a later meeting records any correction' : 'A draft until a later meeting confirms them'">
      <Textarea id="m-minutes" v-model="minutes" rows="6" auto-resize fluid :disabled="recording?.minutes_status === 'Confirmed'" />
    </EcField>
    <EcField v-if="recording?.minutes_status !== 'Confirmed' && laterHeld.length" label="Confirmed at" for="m-confirm" hint="The later meeting that confirmed these minutes">
      <Select v-model="confirmAt" input-id="m-confirm" :options="laterHeld" option-label="label" option-value="value" placeholder="Not yet confirmed" show-clear fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="recording = null" />
      <EcButton label="Save" variant="primary" :loading="saving" @click="storeRecord" />
    </template>
  </EcModal>

  <EcModal :open="editingAbout" title="The committee" size="md" @update:open="(v: boolean) => (editingAbout = v)">
    <div class="pair">
      <EcField label="Kind" for="a-kind">
        <Select v-model="about.kind" input-id="a-kind" :options="data?.kinds ?? []" fluid />
      </EcField>
      <EcField label="Faculty" for="a-faculty">
        <Select v-model="about.faculty" input-id="a-faculty" :options="faculties" option-label="label" option-value="value" placeholder="University-wide" show-clear fluid />
      </EcField>
    </div>
    <EcField label="Terms of reference" for="a-terms">
      <Textarea id="a-terms" v-model="about.terms_of_reference" rows="4" auto-resize fluid />
    </EcField>
    <EcField label="Quorum" for="a-quorum" :hint="`Members present for it to decide; blank: more than half of those in office (now ${data?.quorum ?? ''})`">
      <InputNumber v-model="about.quorum" input-id="a-quorum" :min="1" :max="99" show-buttons fluid />
    </EcField>
    <div class="check">
      <Checkbox v-model="about.active" binary input-id="a-active" />
      <label for="a-active">Meets (active)</label>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingAbout = false" />
      <EcButton label="Save" variant="primary" :loading="saving" @click="storeAbout" />
    </template>
  </EcModal>
</template>

<style scoped>
.ec-table {
  table-layout: fixed;
}

.ec-table td {
  vertical-align: top;
  overflow-wrap: anywhere;
}

.c-ref {
  width: 9.5rem;
}

.c-date {
  width: 7.5rem;
}

.c-status {
  width: 8rem;
}

.c-edit {
  width: 3.5rem;
}

.what {
  display: block;
}

.rescinded td,
.rescinded .what {
  color: var(--ec-muted);
}

.rescinded .what {
  text-decoration: line-through;
}

.sub {
  display: block;
  margin-top: 0.1rem;
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.sub a {
  color: var(--ec-accent);
}

.actions {
  display: flex;
  justify-content: flex-end;
  width: 100%;
}

.members {
  display: grid;
  gap: 0.6rem;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.875rem;
}

.members li {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.5rem;
}

.former {
  margin-top: 0.9rem;
  font-size: 0.8125rem;
}

.former summary {
  margin-bottom: 0.6rem;
  color: var(--ec-muted);
  cursor: pointer;
}

.terms {
  margin: 0;
  font-size: 0.875rem;
  white-space: pre-line;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  margin-top: 0.5rem;
}

.hint {
  margin: 0.25rem 0 0;
  font-size: 0.8125rem;
}

.remove {
  margin-right: auto;
}
</style>
