<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate, formatMoney, moneySymbol } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type Residence,
  type ResidencesOverview,
  type Resident,
  type Room,
  type Waiting,
  allocate,
  allocateAll,
  checkIn,
  checkOut,
  getResidences,
  notPlaced,
  saveResidence,
  saveRoom,
  withdrawApplication,
} from "./api";

/**
 * Residences: students' applications in the order the university's rules place them, residences with their rooms
 * and beds, and residents to check in and out. The Accommodation Officer runs it; others read it.
 */
type Tab = "waiting" | "residents" | "residences";
const route = useRoute();
const toast = useToast();
const data = ref<ResidencesOverview | null>(null);
const error = ref("");
const busy = ref(false);
const year = ref<string | null>(null);
const tab = ref<Tab>((route.query.tab as Tab) || "waiting");

async function load() {
  try {
    data.value = await getResidences(year.value);
    if (!year.value) year.value = data.value.academic_year;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(year, (value, before) => {
  if (before !== null && value !== data.value?.academic_year) void load();
});

const tabs = computed(() => [
  { value: "waiting", label: `Applications${data.value?.waiting.length ? ` (${data.value.waiting.length})` : ""}` },
  { value: "residents", label: "Residents" },
  { value: "residences", label: "Residences and rooms" },
]);

async function run(action: () => Promise<ResidencesOverview>, done: string) {
  busy.value = true;
  try {
    data.value = await action();
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}

async function placeAll() {
  if (await run(() => allocateAll(year.value), "Allocated")) {
    const r = data.value?.result;
    if (r) toast.add({ severity: r.waiting ? "warn" : "info", summary: `${r.placed} placed`, detail: r.waiting ? `${r.waiting} still waiting: no bed fits` : undefined, life: 6000 });
  }
}

// placing one application
const placing = ref<Waiting | null>(null);
const room = ref<string | null>(null);
const freeRooms = computed(() =>
  (data.value?.residences ?? [])
    .filter((r) => !r.disabled)
    .flatMap((r) =>
      r.rooms
        .filter((x) => !x.disabled && x.taken < x.beds)
        .map((x) => ({ value: x.name, label: `${r.residence_name}, room ${x.room_number} (${x.beds - x.taken} free${x.accessible ? ", accessible" : ""})` })),
    ),
);
async function place() {
  const a = placing.value!;
  if (await run(() => allocate(a.name, room.value!), `${a.student_name} placed`)) placing.value = null;
}

const closing = ref<Waiting | null>(null);
const closeNote = ref("");
async function close() {
  const a = closing.value!;
  if (await run(() => notPlaced(a.name, closeNote.value), `${a.student_name} told there is no place`)) {
    closing.value = null;
    closeNote.value = "";
  }
}

// checking out
const leaving = ref<Resident | null>(null);
const damage = ref(0);
const damageNote = ref("");
async function out() {
  const r = leaving.value!;
  if (await run(() => checkOut(r.name, damage.value, damageNote.value), `${r.student_name} checked out`)) {
    leaving.value = null;
    damage.value = 0;
    damageNote.value = "";
  }
}

// residences and rooms
const editingResidence = ref<Partial<Residence> | null>(null);
async function keepResidence() {
  const r = editingResidence.value!;
  if (await run(() => saveResidence({ residence_name: r.residence_name, campus: r.campus, gender: r.gender, disabled: r.disabled }, r.name), "Residence saved"))
    editingResidence.value = null;
}
const editingRoom = ref<(Partial<Room> & { residence: string }) | null>(null);
async function keepRoom() {
  const r = editingRoom.value!;
  if (await run(() => saveRoom({ residence: r.residence, room_number: r.room_number, beds: r.beds, fee: r.fee, accessible: r.accessible, disabled: r.disabled }, r.name), "Room saved"))
    editingRoom.value = null;
}
const roomName = (name: string) => {
  for (const r of data.value?.residences ?? []) {
    const x = r.rooms.find((room) => room.name === name);
    if (x) return `${r.residence_name}, room ${x.room_number}`;
  }
  return name;
};
const why = (a: Waiting) =>
  [a.needs_accessible ? "disability declared" : null, a.first_year ? "first year" : null, a.distance_km ? `home ${a.distance_km} km away` : null].filter(Boolean).join(", ");
</script>

<template>
  <section class="page">
    <PageHeader title="Residences" subtitle="Applications placed by the university's priority rules, rooms and beds, check-in and check-out">
      <template v-if="data" #actions>
        <EcButton v-if="data.can_run && tab === 'waiting' && data.waiting.length" label="Place everyone who fits" variant="primary" :loading="busy" @click="placeAll" />
        <EcButton v-if="data.can_run && tab === 'residences'" label="Add a residence" variant="primary" @click="editingResidence = { gender: 'Mixed', disabled: 0, campus: data.campuses[0] }" />
        <Select v-model="year" :options="data.academic_years" aria-label="Academic year" size="small" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-model="tab" :tabs="tabs" label="Residences" />

      <EcPanel v-if="tab === 'waiting'" title="Waiting to be placed" note="In the order they are placed: priority, then who applied first" flush>
        <p v-if="!data.waiting.length" class="empty ec-muted">Nobody is waiting.</p>
        <table v-else class="ec-table">
          <thead><tr><th>Student</th><th>Why first</th><th>Preferred</th><th>Applied</th><th></th></tr></thead>
          <tbody>
            <tr v-for="a in data.waiting" :key="a.name">
              <td>{{ a.student_name }}<span class="sub">{{ a.student }} · {{ a.campus }}</span><span v-if="a.note" class="sub">{{ a.note }}</span></td>
              <td>{{ why(a) || "No priority" }}</td>
              <td>{{ data.residences.find((r) => r.name === a.preferred_residence)?.residence_name ?? "Any" }}</td>
              <td>{{ formatDate(a.applied_on) }}</td>
              <td class="act">
                <template v-if="data.can_run">
                  <EcButton label="No place" size="sm" variant="quiet-danger" @click="closing = a" />
                  <EcButton label="Place" size="sm" variant="ghost" @click="(placing = a), (room = null)" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'residents'" :title="`Residents ${data.academic_year ?? ''}`" :note="`The residence fee is charged ${data.fee_when.toLowerCase()}`" flush>
        <p v-if="!data.residents.length" class="empty ec-muted">Nobody is placed yet.</p>
        <table v-else class="ec-table">
          <thead><tr><th>Student</th><th>Room</th><th>Status</th><th></th></tr></thead>
          <tbody>
            <tr v-for="r in data.residents" :key="r.name">
              <td>{{ r.student_name }}<span class="sub">{{ r.student }}</span></td>
              <td>{{ roomName(r.room) }}<span v-if="r.fee_invoice" class="sub">Fee invoice {{ r.fee_invoice }}</span></td>
              <td>
                {{ r.status }}
                <span v-if="r.checked_in_on" class="sub">In {{ formatDate(r.checked_in_on) }}</span>
                <span v-if="r.checked_out_on" class="sub">Out {{ formatDate(r.checked_out_on) }}</span>
                <span v-if="r.damage_amount" class="sub warn">Damage {{ formatMoney(r.damage_amount) }}: {{ r.damage_note }}</span>
              </td>
              <td class="act">
                <template v-if="data.can_run">
                  <template v-if="r.status === 'Allocated'">
                    <EcButton label="Withdraw" size="sm" variant="quiet-danger" :loading="busy" @click="run(() => withdrawApplication(r.name), `${r.student_name}'s place released`)" />
                    <EcButton label="Check in" size="sm" variant="ghost" :loading="busy" @click="run(() => checkIn(r.name), `${r.student_name} checked in`)" />
                  </template>
                  <EcButton v-if="r.status === 'Checked in'" label="Check out" size="sm" variant="ghost" @click="leaving = r" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <template v-else>
        <p v-if="!data.residences.length" class="empty ec-muted">No residences yet.</p>
        <EcPanel v-for="r in data.residences" :key="r.name" :title="r.residence_name" :note="`${r.campus} · ${r.gender === 'Mixed' ? 'Mixed' : r.gender + ' students'} · ${r.taken} of ${r.beds} beds taken${r.disabled ? ' · closed' : ''}`" flush>
          <table class="ec-table">
            <thead><tr><th>Room</th><th>Beds</th><th>Taken</th><th class="num">Fee per bed</th><th></th></tr></thead>
            <tbody>
              <tr v-for="x in r.rooms" :key="x.name">
                <td>{{ x.room_number }}<span v-if="x.accessible" class="sub">Accessible</span><span v-if="x.disabled" class="sub">Closed</span></td>
                <td>{{ x.beds }}</td>
                <td>{{ x.taken }}</td>
                <td class="num">{{ formatMoney(x.fee) }}</td>
                <td class="act"><EcButton v-if="data.can_run" label="Edit" size="sm" variant="ghost" @click="editingRoom = { ...x, residence: r.name }" /></td>
              </tr>
            </tbody>
          </table>
          <template v-if="data.can_run" #footer>
            <EcButton label="Edit residence" size="sm" variant="ghost" @click="editingResidence = { ...r }" />
            <EcButton label="Add a room" size="sm" variant="ghost" @click="editingRoom = { residence: r.name, beds: 2, fee: 0, accessible: 0, disabled: 0 }" />
          </template>
        </EcPanel>
      </template>
    </template>

    <EcModal :open="!!placing" :title="`Place ${placing?.student_name ?? ''}`" size="md" @update:open="(v: boolean) => !v && (placing = null)">
      <EcField label="Room" for="place-room" :hint="freeRooms.length ? undefined : 'No room has a free bed'">
        <Select v-model="room" input-id="place-room" :options="freeRooms" option-label="label" option-value="value" filter fluid />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="placing = null" />
        <EcButton label="Place" variant="primary" :loading="busy" :disabled="!room" @click="place" />
      </template>
    </EcModal>

    <EcModal :open="!!closing" :title="`No place for ${closing?.student_name ?? ''}`" description="The student is told" size="md" @update:open="(v: boolean) => !v && (closing = null)">
      <EcField label="Note to the student" for="close-note">
        <Textarea id="close-note" v-model="closeNote" rows="3" auto-resize fluid />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="closing = null" />
        <EcButton label="Tell the student" variant="danger" :loading="busy" @click="close" />
      </template>
    </EcModal>

    <EcModal :open="!!leaving" :title="`Check out ${leaving?.student_name ?? ''}`" description="Damage is charged to the student's fee account" size="md" @update:open="(v: boolean) => !v && (leaving = null)">
      <div class="form">
        <EcField label="Damage to charge" for="out-damage" hint="0 when the room is in order">
          <InputNumber v-model="damage" input-id="out-damage" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
        </EcField>
        <EcField v-if="damage > 0" label="What was damaged" for="out-note">
          <Textarea id="out-note" v-model="damageNote" rows="2" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="leaving = null" />
        <EcButton label="Check out" variant="primary" :loading="busy" :disabled="damage > 0 && !damageNote.trim()" @click="out" />
      </template>
    </EcModal>

    <EcModal :open="!!editingResidence" :title="editingResidence?.name ? 'Edit residence' : 'Add a residence'" size="md" @update:open="(v: boolean) => !v && (editingResidence = null)">
      <div v-if="editingResidence" class="form">
        <EcField label="Name" for="res-name"><InputText id="res-name" v-model="editingResidence.residence_name" fluid /></EcField>
        <EcField label="Campus" for="res-campus"><Select v-model="editingResidence.campus" input-id="res-campus" :options="data?.campuses ?? []" fluid /></EcField>
        <EcField label="Who lives here" for="res-gender"><Select v-model="editingResidence.gender" input-id="res-gender" :options="['Mixed', 'Female', 'Male']" fluid /></EcField>
        <label class="check"><Checkbox v-model="editingResidence.disabled" :true-value="1" :false-value="0" binary /> Closed</label>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="editingResidence = null" />
        <EcButton label="Save" variant="primary" :loading="busy" :disabled="!editingResidence?.residence_name?.trim() || !editingResidence?.campus" @click="keepResidence" />
      </template>
    </EcModal>

    <EcModal :open="!!editingRoom" :title="editingRoom?.name ? `Edit room ${editingRoom.room_number}` : 'Add a room'" size="md" @update:open="(v: boolean) => !v && (editingRoom = null)">
      <div v-if="editingRoom" class="form">
        <EcField label="Room" for="room-number"><InputText id="room-number" v-model="editingRoom.room_number" fluid /></EcField>
        <EcField label="Beds" for="room-beds"><InputNumber v-model="editingRoom.beds" input-id="room-beds" :min="1" :max="20" show-buttons fluid /></EcField>
        <EcField label="Fee per bed for the year" for="room-fee">
          <InputNumber v-model="editingRoom.fee" input-id="room-fee" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
        </EcField>
        <label class="check"><Checkbox v-model="editingRoom.accessible" :true-value="1" :false-value="0" binary /> Accessible: step-free, adapted bathroom</label>
        <label class="check"><Checkbox v-model="editingRoom.disabled" :true-value="1" :false-value="0" binary /> Closed</label>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="editingRoom = null" />
        <EcButton label="Save" variant="primary" :loading="busy" :disabled="!editingRoom?.room_number?.trim()" @click="keepRoom" />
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
.warn {
  color: var(--ec-danger, #b42318);
}
.act {
  text-align: right;
  white-space: nowrap;
}
.act :deep(button + button) {
  margin-left: 0.4rem;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.check {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.875rem;
}
</style>
