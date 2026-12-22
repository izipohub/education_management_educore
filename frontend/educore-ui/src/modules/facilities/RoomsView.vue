<script setup lang="ts">
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import { formatDate, formatMoney, moneySymbol, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type Closure, type FacilityRoom, type RoomList, closeRoom, listRooms, reopenRoom, saveRoom } from "./api";

/**
 * Rooms: each campus's lecture rooms, laboratories and halls, with their seats and facilities, the person who
 * looks after each, how it is booked, its safety rules, and when it is closed. Kept by the Facilities Manager and
 * the Timetable Officer.
 */
const toast = useToast();
const data = ref<RoomList | null>(null);
const error = ref("");
const busy = ref(false);

async function load(campus?: string | null) {
  try {
    data.value = await listRooms(campus);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(() => load());
async function run(action: () => Promise<RoomList>, done: string) {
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

const today = toIsoDate(new Date());
const closedNow = (r: FacilityRoom) => (r.closures ?? []).find((c) => c.from_date <= today && c.to_date >= today);
const nextClosure = (r: FacilityRoom) => (r.closures ?? []).find((c) => c.from_date > today);

// --- a room ---------------------------------------------------------------------------------------------
const room = ref<FacilityRoom | null>(null);
function edit(r?: FacilityRoom) {
  room.value = r
    ? { ...r }
    : {
        room_name: "",
        room_number: "",
        seats: 30,
        room_type: "Lecture room",
        disabled: false,
        educore_projector: false,
        educore_computers: 0,
        educore_whiteboard: false,
        educore_air_conditioning: false,
        educore_accessible: false,
        responsible: null,
        needs_approval: false,
        safety_rules: "",
        for_hire: false,
        hire_rate: 0,
      };
}
async function keep() {
  const r = room.value;
  if (r && data.value?.campus && (await run(() => saveRoom({ ...r, campus: data.value!.campus! }), "Room saved"))) room.value = null;
}

// --- closing one ----------------------------------------------------------------------------------------
const closing = ref<FacilityRoom | null>(null);
const closure = ref<{ from: Date | null; to: Date | null; reason: string }>({ from: null, to: null, reason: "" });
const affected = ref<string[]>([]);
function openClose(r: FacilityRoom) {
  closure.value = { from: new Date(), to: new Date(), reason: "" };
  closing.value = r;
}
async function close() {
  const r = closing.value;
  const c = closure.value;
  if (!r?.name || !c.from || !c.to) return;
  busy.value = true;
  try {
    const out = await closeRoom(r.name, toIsoDate(c.from), toIsoDate(c.to), c.reason.trim());
    data.value = out;
    affected.value = out.affected ?? [];
    closing.value = null;
    toast.add({ severity: "success", summary: `${r.room_name} is out of service`, life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
async function reopen(c: Closure) {
  if (await run(() => reopenRoom(c.name), "Closure ended")) room.value = room.value && (data.value?.rooms.find((r) => r.name === room.value?.name) ?? null);
}
</script>

<template>
  <section class="page">
    <PageHeader title="Rooms" subtitle="Each campus's rooms, what they have, who looks after them and how they are booked">
      <template v-if="data?.can_edit && data.campus" #actions>
        <EcButton label="Add a room" variant="primary" @click="edit()" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <div v-if="data.campuses.length > 1" class="bar">
        <Select :model-value="data.campus" :options="data.campuses" aria-label="Campus" @update:model-value="load" />
      </div>
      <Message v-if="affected.length" severity="warn" closable @close="affected = []">
        Booked while it is out of service; tell the bookers or move them: {{ affected.join("; ") }}
      </Message>
      <EcPanel :title="data.campus ?? 'Rooms'" flush>
        <p v-if="!data.rooms.length" class="empty ec-muted">No rooms on this campus yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Room</th><th class="num">Seats</th><th>Facilities</th><th>Booking</th><th>Looked after by</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in data.rooms" :key="r.name" :class="{ off: r.disabled }">
              <td>
                {{ r.room_name }}<span v-if="r.room_number" class="ec-muted"> · {{ r.room_number }}</span>
                <span class="sub">
                  {{ r.room_type }}<template v-if="r.disabled"> · not in use</template><template v-if="r.safety_rules"> · safety rules</template>
                </span>
                <span v-if="closedNow(r)" class="sub warn">Out of service until {{ formatDate(closedNow(r)!.to_date) }}: {{ closedNow(r)!.reason }}</span>
                <span v-else-if="nextClosure(r)" class="sub">Out of service from {{ formatDate(nextClosure(r)!.from_date) }}: {{ nextClosure(r)!.reason }}</span>
              </td>
              <td class="num">{{ r.seats }}</td>
              <td>{{ r.facilities?.join(", ") || "—" }}</td>
              <td>
                {{ r.needs_approval ? "Approved by the Facilities Manager" : "Confirmed at once" }}
                <span v-if="r.for_hire" class="sub">Hired out at {{ formatMoney(r.hire_rate) }} an hour</span>
              </td>
              <td>{{ r.responsible_name ?? "—" }}</td>
              <td class="act">
                <template v-if="data.can_edit">
                  <EcButton v-if="!r.disabled" label="Out of service" variant="ghost" size="sm" @click="openClose(r)" />
                  <EcButton label="Edit" variant="ghost" size="sm" @click="edit(r)" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>
  </section>

  <EcModal :open="room !== null" :title="room?.name ? room.room_name : 'Add a room'" :description="data?.campus ?? ''" size="lg" @update:open="(v: boolean) => !v && (room = null)">
    <div v-if="room" class="form">
      <div class="grid three">
        <EcField label="Name" for="room-name">
          <InputText id="room-name" v-model="room.room_name" fluid />
        </EcField>
        <EcField label="Number" for="room-number" hint="Optional">
          <InputText id="room-number" v-model="room.room_number" fluid />
        </EcField>
        <EcField label="Seats" for="room-seats">
          <InputNumber v-model="room.seats" input-id="room-seats" :min="1" fluid />
        </EcField>
      </div>
      <div class="grid">
        <EcField label="Type" for="room-type">
          <Select v-model="room.room_type" input-id="room-type" :options="data?.room_types ?? []" fluid />
        </EcField>
        <EcField label="Looked after by" for="room-responsible" hint="Told of its bookings and faults">
          <Select v-model="room.responsible" input-id="room-responsible" :options="data?.staff ?? []" option-label="employee_name" option-value="name" filter show-clear fluid />
        </EcField>
      </div>
      <fieldset class="checks">
        <legend>Facilities</legend>
        <label><ToggleSwitch v-model="room.educore_projector" /> Projector</label>
        <label><ToggleSwitch v-model="room.educore_whiteboard" /> Whiteboard</label>
        <label><ToggleSwitch v-model="room.educore_air_conditioning" /> Air conditioning</label>
        <label><ToggleSwitch v-model="room.educore_accessible" /> Wheelchair access</label>
        <label class="computers">Computers <InputNumber v-model="room.educore_computers" :min="0" aria-label="Computers" input-class="small" /></label>
      </fieldset>
      <fieldset class="checks">
        <legend>Booking</legend>
        <label><ToggleSwitch v-model="room.needs_approval" /> Bookings wait for the Facilities Manager's approval</label>
        <label><ToggleSwitch v-model="room.for_hire" /> Hired out to outside organisations</label>
        <label v-if="room.for_hire" class="computers">Rate an hour <InputNumber v-model="room.hire_rate" :prefix="`${moneySymbol()} `" :min="0" :min-fraction-digits="2" aria-label="Rate an hour" /></label>
      </fieldset>
      <EcField label="Safety rules" for="room-safety" hint="For a laboratory or workshop: a booker confirms reading them">
        <Textarea id="room-safety" v-model="room.safety_rules" rows="3" auto-resize fluid />
      </EcField>
      <EcField v-if="room.name" label="Not in use" for="room-off" hint="Kept for the times already set; not offered for new ones">
        <ToggleSwitch v-model="room.disabled" input-id="room-off" />
      </EcField>
      <div v-if="room.closures?.length" class="closures">
        <strong>Out of service</strong>
        <div v-for="c in room.closures" :key="c.name" class="closure">
          <span>{{ formatDate(c.from_date) }} to {{ formatDate(c.to_date) }}: {{ c.reason }}</span>
          <EcButton label="End" variant="ghost" size="sm" :loading="busy" @click="reopen(c)" />
        </div>
      </div>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="room = null" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!room?.room_name.trim() || !room?.seats" @click="keep" />
    </template>
  </EcModal>

  <EcModal
    :open="closing !== null"
    :title="closing ? `Out of service: ${closing.room_name}` : ''"
    description="Not booked, timetabled or used for examinations while it is out of service."
    @update:open="(v: boolean) => !v && (closing = null)"
  >
    <div class="grid">
      <EcField label="From" for="close-from">
        <DatePicker v-model="closure.from" input-id="close-from" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="To" for="close-to">
        <DatePicker v-model="closure.to" input-id="close-to" date-format="dd-mm-yy" :min-date="closure.from ?? undefined" show-icon fluid />
      </EcField>
    </div>
    <EcField label="Why" for="close-reason">
      <InputText id="close-reason" v-model="closure.reason" placeholder="Painting, a burst pipe, new equipment" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="closing = null" />
      <EcButton label="Take out of service" variant="danger" :loading="busy" :disabled="!closure.from || !closure.to || !closure.reason.trim()" @click="close" />
    </template>
  </EcModal>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}

.bar {
  display: flex;
  gap: 0.75rem;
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

.sub.warn {
  color: var(--ec-danger, #b42318);
}

.off {
  opacity: 0.6;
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

.form {
  display: grid;
  gap: 0.75rem;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.grid.three {
  grid-template-columns: 2fr 1fr 1fr;
}

.checks {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem 1.25rem;
  margin: 0;
  padding: 0.75rem;
  border: 1px solid var(--ec-border);
  border-radius: 8px;
  font-size: 0.875rem;
}

.checks legend {
  padding: 0 0.25rem;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.checks label {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.computers :deep(input) {
  width: 7rem;
}

.closures {
  display: grid;
  gap: 0.35rem;
  font-size: 0.875rem;
}

.closure {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
