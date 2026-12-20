<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import MultiSelect from "primevue/multiselect";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatMoney, toIsoDate } from "@/core/format";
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
  type Booking,
  type Bookings,
  type Facility,
  type FreeAsset,
  type FreeRoom,
  type Kind,
  type PoolAsset,
  TIMES,
  book,
  cancelBooking,
  decideBooking,
  findFree,
  getBookings,
  getPool,
  handOut,
  hireHours,
  hireOut,
  setBookable,
  takeBack,
  when,
} from "./api";

/**
 * Bookings: rooms, pool vehicles and equipment, booked by any member of staff (student societies through one).
 * Ordinary rooms are confirmed at once; halls and laboratories, and every vehicle, wait for the campus's
 * Facilities Manager, who also hands vehicles and equipment out, takes them back, and books outside hire.
 */
type Tab = "mine" | "decide" | "campus" | "pool";
const toast = useToast();
const route = useRoute();
const data = ref<Bookings | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>((route.query.tab as Tab) || "mine");

async function load() {
  try {
    data.value = await getBookings();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);
async function run(action: () => Promise<Bookings>, done: string) {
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
  { value: "mine" as Tab, label: "My bookings" },
  ...(data.value?.decides ? [{ value: "decide" as Tab, label: "To approve", count: data.value.to_decide.length }] : []),
  ...(manages.value ? [{ value: "campus" as Tab, label: "On campus" }, { value: "pool" as Tab, label: "Vehicles and equipment" }] : []),
]);
/** a link to a tab this person doesn't have (a manager's, sent on) opens their first */
watch(tabs, (list) => {
  if (data.value && !list.some((t) => t.value === tab.value)) tab.value = list[0]!.value;
});
const status = (b: Booking) => (b.overdue ? "Overdue" : b.status);
function detail(b: Booking): string {
  if (b.outside) return `${b.organisation} (${b.contact_name}${b.contact_phone ? `, ${b.contact_phone}` : ""})${b.fee ? ` · ${formatMoney(b.fee)}` : ""}`;
  if (b.kind === "Vehicle") return [b.destination, b.driver_name && `driven by ${b.driver_name}`, b.distance != null && b.status === "Returned" && `${b.distance} km`].filter(Boolean).join(" · ");
  if (b.status === "Returned" && b.returned_condition && b.returned_condition !== "Good") return `${b.returned_condition}: ${b.return_note}`;
  return b.attendees ? `${b.attendees} people` : "";
}
const campusRows = computed(() => (data.value?.campus ?? []).slice().sort((a, b) => Number(b.overdue) - Number(a.overdue) || a.starts_on.localeCompare(b.starts_on)));

// --- booking --------------------------------------------------------------------------------------------
const KINDS: { value: Kind; label: string }[] = [
  { value: "Room", label: "A room" },
  { value: "Vehicle", label: "A pool vehicle" },
  { value: "Equipment", label: "Equipment" },
];
const booking = ref(false);
const form = reactive({
  kind: "Room" as Kind,
  campus: null as string | null,
  day: null as Date | null,
  until: null as Date | null,
  from: "09:00",
  to: "10:00",
  seats: null as number | null,
  needs: [] as Facility[],
  chosen: null as string | null,
  title: "",
  attendees: null as number | null,
  destination: "",
  driver: null as string | null,
  safety: false,
});
const free = ref<(FreeRoom | FreeAsset)[] | null>(null);
function openBook() {
  Object.assign(form, { kind: "Room", campus: data.value?.my_campus ?? data.value?.campuses[0] ?? null, day: null, until: null, from: "09:00", to: "10:00", seats: null, needs: [], chosen: null, title: "", attendees: null, destination: "", driver: null, safety: false });
  free.value = null;
  booking.value = true;
}
const startsOn = computed(() => (form.day ? `${toIsoDate(form.day)} ${form.from}:00` : ""));
const endsOn = computed(() => (form.day ? `${toIsoDate(form.until ?? form.day)} ${form.to}:00` : ""));
watch(
  () => [form.kind, form.campus, form.day, form.until, form.from, form.to, form.seats, form.needs.length],
  () => {
    free.value = null;
    form.chosen = null;
  },
);
async function search() {
  if (!form.campus || !startsOn.value) return;
  busy.value = true;
  try {
    free.value = await findFree(form.kind, form.campus, startsOn.value, endsOn.value, form.seats ?? 0, form.needs);
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
const chosenRoom = computed(() => (form.kind === "Room" ? ((free.value ?? []) as FreeRoom[]).find((r) => r.name === form.chosen) : undefined));
const canBook = computed(
  () =>
    Boolean(form.chosen && form.title.trim()) &&
    (form.kind !== "Vehicle" || Boolean(form.destination.trim() && form.driver)) &&
    (!chosenRoom.value?.safety_rules || form.safety),
);
const outcome = computed(() => {
  if (form.kind === "Vehicle") return "Pool vehicles wait for the Facilities Manager's approval; collect the keys from Facilities.";
  if (form.kind === "Equipment") return "Confirmed at once; collect it from Facilities.";
  if (chosenRoom.value?.needs_approval) return `${chosenRoom.value.room_name} waits for the Facilities Manager's approval.`;
  return chosenRoom.value ? "Confirmed at once." : "";
});
async function confirmBook() {
  const values = {
    kind: form.kind,
    ...(form.kind === "Room" ? { room: form.chosen! } : { asset: form.chosen! }),
    title: form.title.trim(),
    starts_on: startsOn.value,
    ends_on: endsOn.value,
    attendees: form.attendees,
    safety_confirmed: (form.safety ? 1 : 0) as 0 | 1,
    ...(form.kind === "Vehicle" ? { destination: form.destination.trim(), driver: form.driver } : {}),
  };
  const waits = form.kind === "Vehicle" || Boolean(chosenRoom.value?.needs_approval);
  if (await run(() => book(values), waits ? "Booked: waiting for approval" : "Booked")) {
    booking.value = false;
    tab.value = "mine";
  }
}

// --- deciding, cancelling -------------------------------------------------------------------------------
const deciding = ref<{ booking: Booking; approve: boolean } | null>(null);
const cancelling = ref<Booking | null>(null);
const note = ref("");
async function confirmDecision() {
  const d = deciding.value;
  if (d && (await run(() => decideBooking(d.booking.name, d.approve, note.value.trim()), d.approve ? "Approved" : "Not approved"))) deciding.value = null;
}
async function confirmCancel() {
  const b = cancelling.value;
  if (b && (await run(() => cancelBooking(b.name, note.value.trim()), "Booking cancelled"))) cancelling.value = null;
}

// --- handing out, taking back ---------------------------------------------------------------------------
const handing = ref<{ booking: Booking; back: boolean } | null>(null);
const handover = reactive({ odometer: null as number | null, condition: "Good", note: "" });
function openHandover(b: Booking, back: boolean) {
  Object.assign(handover, { odometer: back ? null : b.odometer_out, condition: "Good", note: "" });
  handing.value = { booking: b, back };
}
const canHand = computed(() => {
  const h = handing.value;
  if (!h) return false;
  if (h.booking.kind === "Vehicle" && !handover.odometer) return false;
  return !h.back || handover.condition === "Good" || Boolean(handover.note.trim());
});
async function confirmHandover() {
  const h = handing.value;
  if (!h) return;
  const ok = h.back
    ? await run(() => takeBack(h.booking.name, handover.condition, handover.odometer, handover.note.trim()), handover.condition === "Good" ? "Returned" : "Returned; a fault is reported")
    : await run(() => handOut(h.booking.name, handover.odometer), "Handed out");
  if (ok) handing.value = null;
}

// --- outside hire ---------------------------------------------------------------------------------------
const hiring = ref(false);
const hire = reactive({ room: null as string | null, day: null as Date | null, from: "14:00", to: "18:00", title: "", attendees: null as number | null, organisation: "", contact_name: "", contact_email: "", contact_phone: "" });
function openHire() {
  Object.assign(hire, { room: data.value?.hire_rooms[0]?.name ?? null, day: null, from: "14:00", to: "18:00", title: "", attendees: null, organisation: "", contact_name: "", contact_email: "", contact_phone: "" });
  hiring.value = true;
}
const hireFee = computed(() => {
  const rate = data.value?.hire_rooms.find((r) => r.name === hire.room)?.rate ?? 0;
  if (!hire.day) return 0;
  const day = toIsoDate(hire.day);
  return rate * hireHours(`${day} ${hire.from}:00`, `${day} ${hire.to}:00`);
});
async function confirmHire() {
  const day = toIsoDate(hire.day!);
  const values = {
    room: hire.room!,
    title: hire.title.trim(),
    starts_on: `${day} ${hire.from}:00`,
    ends_on: `${day} ${hire.to}:00`,
    attendees: hire.attendees,
    organisation: hire.organisation.trim(),
    contact_name: hire.contact_name.trim(),
    contact_email: hire.contact_email.trim(),
    contact_phone: hire.contact_phone.trim(),
  };
  if (await run(() => hireOut(values), "Booked; the invoice is with Finance")) {
    hiring.value = false;
    tab.value = "campus";
  }
}

// --- the pool of vehicles and equipment -----------------------------------------------------------------
const poolCampus = ref<string | null>(null);
const pool = ref<PoolAsset[] | null>(null);
watch(
  () => [tab.value, data.value?.manages] as const,
  async ([t, managed]) => {
    if (t !== "pool" || !managed?.length) return;
    poolCampus.value ??= managed[0]!;
    pool.value = (await getPool(poolCampus.value)).assets;
  },
  { immediate: true },
);
async function changePool(campus: string) {
  poolCampus.value = campus;
  pool.value = (await getPool(campus)).assets;
}
async function mark(a: PoolAsset, flags: { vehicle?: boolean; lendable?: boolean }) {
  try {
    pool.value = (await setBookable(a.name, flags)).assets;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Facility bookings" subtitle="Book a room, a pool vehicle or equipment; student societies book through a member of staff">
      <template v-if="data" #actions>
        <EcButton v-if="manages && data.hire_rooms.length" label="Outside hire" variant="ghost" @click="openHire" />
        <EcButton label="Book" variant="primary" @click="openBook" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Bookings" />

      <EcPanel v-if="tab === 'mine'" title="My bookings" note="Upcoming, and those of the last 30 days" flush>
        <p v-if="!data.mine.length" class="empty ec-muted">No bookings. Book a room for a meeting or event, a pool vehicle for a trip, or equipment to borrow.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>What</th><th>When</th><th>For</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="b in data.mine" :key="b.name">
              <td>{{ b.resource_name }}<span class="sub">{{ b.kind === "Room" ? b.campus : b.kind }}</span></td>
              <td>{{ when(b.starts_on, b.ends_on) }}</td>
              <td>{{ b.title }}<span v-if="detail(b)" class="sub">{{ detail(b) }}</span></td>
              <td><StatusTag kind="booking" :value="status(b)" /><span v-if="b.decision_note" class="sub">{{ b.decision_note }}</span></td>
              <td class="act">
                <EcButton v-if="b.can_cancel" label="Cancel" variant="ghost" size="sm" @click="(cancelling = b), (note = '')" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'decide'" title="Pending your approval" note="Halls, laboratories and pool vehicles on your campus" flush>
        <p v-if="!data.to_decide.length" class="empty ec-muted">No items pending your action.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>What</th><th>When</th><th>For</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="b in data.to_decide" :key="b.name">
              <td>{{ b.resource_name }}<span class="sub">{{ b.campus }}</span></td>
              <td>{{ when(b.starts_on, b.ends_on) }}</td>
              <td>{{ b.title }}<span class="sub">{{ b.booker_name }}<template v-if="detail(b)"> · {{ detail(b) }}</template></span></td>
              <td class="act">
                <EcButton label="Not approved" variant="ghost" size="sm" @click="(deciding = { booking: b, approve: false }), (note = '')" />
                <EcButton label="Approve" variant="primary" size="sm" @click="(deciding = { booking: b, approve: true }), (note = '')" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'campus'" title="On campus" note="The next two weeks, and anything not returned" flush>
        <p v-if="!campusRows.length" class="empty ec-muted">Nothing booked in the next two weeks.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>What</th><th>When</th><th>For</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="b in campusRows" :key="b.name">
              <td>{{ b.resource_name }}<span class="sub">{{ b.kind }}<template v-if="b.outside"> · outside hire</template></span></td>
              <td>{{ when(b.starts_on, b.ends_on) }}</td>
              <td>{{ b.title }}<span class="sub">{{ b.outside ? detail(b) : b.booker_name }}<template v-if="!b.outside && detail(b)"> · {{ detail(b) }}</template></span></td>
              <td><StatusTag kind="booking" :value="status(b)" /></td>
              <td class="act">
                <EcButton v-if="b.can_cancel" label="Cancel" variant="ghost" size="sm" @click="(cancelling = b), (note = '')" />
                <EcButton v-if="b.can_hand_out" label="Hand out" variant="primary" size="sm" @click="openHandover(b, false)" />
                <EcButton v-if="b.can_take_back" label="Take back" variant="primary" size="sm" @click="openHandover(b, true)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'pool'" title="Vehicles and equipment staff book" note="Choose the campus's assets offered as pool vehicles or lent out" flush>
        <template v-if="data.manages.length > 1" #note>
          <Select :model-value="poolCampus" :options="data.manages" aria-label="Campus" size="small" @update:model-value="changePool" />
        </template>
        <div v-if="!pool" class="empty"><EcSkeleton shape="lines" :rows="4" label="Loading" /></div>
        <p v-else-if="!pool.length" class="empty ec-muted">No assets on this campus.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Asset</th><th>Category</th><th>Pool vehicle</th><th>Lent out</th></tr>
          </thead>
          <tbody>
            <tr v-for="a in pool" :key="a.name">
              <td>{{ a.asset_name }}<span class="sub">{{ a.name }}</span></td>
              <td>{{ a.asset_category }}</td>
              <td><ToggleSwitch :model-value="Boolean(a.vehicle)" :aria-label="`${a.asset_name} is a pool vehicle`" @update:model-value="(v: boolean) => mark(a, { vehicle: v })" /></td>
              <td><ToggleSwitch :model-value="Boolean(a.lendable)" :aria-label="`${a.asset_name} is lent out`" @update:model-value="(v: boolean) => mark(a, { lendable: v })" /></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>
  </section>

  <!-- a new booking: when and what, then the free ones -->
  <EcModal :open="booking" title="Book" description="Choose when, find what is free, then say what it is for." size="lg" @update:open="(v: boolean) => !v && (booking = false)">
    <EcSegmented v-model="form.kind" :options="KINDS" label="What to book" />
    <div class="grid four">
      <EcField label="Campus" for="bk-campus">
        <Select v-model="form.campus" input-id="bk-campus" aria-label="Campus" :options="data?.campuses ?? []" fluid />
      </EcField>
      <EcField label="Date" for="bk-day">
        <DatePicker v-model="form.day" input-id="bk-day" date-format="dd-mm-yy" :min-date="new Date()" show-icon fluid />
      </EcField>
      <EcField label="From" for="bk-from">
        <Select v-model="form.from" input-id="bk-from" aria-label="From" :options="TIMES" fluid />
      </EcField>
      <EcField label="To" for="bk-to">
        <Select v-model="form.to" input-id="bk-to" aria-label="To" :options="TIMES" fluid />
      </EcField>
    </div>
    <div class="grid">
      <EcField v-if="form.kind !== 'Room'" label="Back on" for="bk-until" hint="For more than a day">
        <DatePicker v-model="form.until" input-id="bk-until" date-format="dd-mm-yy" :min-date="form.day ?? new Date()" show-icon show-clear fluid />
      </EcField>
      <template v-else>
        <EcField label="People" for="bk-seats" hint="Optional">
          <InputNumber v-model="form.seats" input-id="bk-seats" :min="1" fluid />
        </EcField>
        <EcField label="Needs" for="bk-needs" hint="Optional">
          <MultiSelect v-model="form.needs" input-id="bk-needs" :options="data?.facilities ?? []" option-label="label" option-value="value" display="chip" fluid />
        </EcField>
      </template>
    </div>
    <div class="find">
      <EcButton label="Find what is free" :loading="busy" :disabled="!form.campus || !form.day" @click="search" />
    </div>

    <template v-if="free">
      <p v-if="!free.length" class="ec-muted">Nothing free then. Try another time{{ form.kind === "Room" ? ", fewer needs" : "" }} or another campus.</p>
      <div v-else class="choices" role="radiogroup" aria-label="Free">
        <label v-for="f in free" :key="f.name" class="choice" :class="{ on: form.chosen === f.name }">
          <input v-model="form.chosen" type="radio" name="bk-choice" :value="f.name" />
          <span v-if="'room_name' in f">
            <strong>{{ f.room_name }}</strong> · {{ f.seats }} seats<span class="sub">{{ [f.room_type, ...f.facilities].join(", ") }}{{ f.needs_approval ? " · needs approval" : "" }}</span>
          </span>
          <span v-else><strong>{{ f.asset_name }}</strong><span class="sub">{{ f.category }}</span></span>
        </label>
      </div>
    </template>

    <template v-if="form.chosen">
      <div class="grid">
        <EcField label="What it is for" for="bk-title">
          <InputText id="bk-title" v-model="form.title" placeholder="Department meeting, society event, workshop" fluid />
        </EcField>
        <EcField v-if="form.kind !== 'Equipment'" label="People" for="bk-people" hint="Optional">
          <InputNumber v-model="form.attendees" input-id="bk-people" :min="1" fluid />
        </EcField>
      </div>
      <div v-if="form.kind === 'Vehicle'" class="grid">
        <EcField label="Destination" for="bk-dest">
          <InputText id="bk-dest" v-model="form.destination" fluid />
        </EcField>
        <EcField label="Driver" for="bk-driver" hint="A member of staff with a licence">
          <Select v-model="form.driver" input-id="bk-driver" :options="data?.staff ?? []" option-label="employee_name" option-value="name" filter fluid />
        </EcField>
      </div>
      <div v-if="chosenRoom?.safety_rules" class="safety">
        <strong>Safety rules for {{ chosenRoom.room_name }}</strong>
        <p>{{ chosenRoom.safety_rules }}</p>
        <label><Checkbox v-model="form.safety" binary input-id="bk-safety" /> I have read the safety rules and will see that everyone keeps them</label>
      </div>
      <p class="ec-muted hint">{{ outcome }}</p>
    </template>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="booking = false" />
      <EcButton label="Book" variant="primary" :disabled="!canBook" :loading="busy" @click="confirmBook" />
    </template>
  </EcModal>

  <EcModal
    :open="deciding !== null"
    :title="deciding ? `${deciding.approve ? 'Approve' : 'Do not approve'}: ${deciding.booking.resource_name}` : ''"
    :description="deciding ? `${deciding.booking.title}, ${when(deciding.booking.starts_on, deciding.booking.ends_on)}. ${deciding.approve ? 'A note is optional.' : 'Say why: the booker reads it.'}` : ''"
    @update:open="(v: boolean) => !v && (deciding = null)"
  >
    <EcField :label="deciding?.approve ? 'Note' : 'Why'" for="bk-note">
      <Textarea id="bk-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
      <EcButton :label="deciding?.approve ? 'Approve' : 'Not approved'" :variant="deciding?.approve ? 'primary' : 'danger'" :disabled="!deciding?.approve && !note.trim()" :loading="busy" @click="confirmDecision" />
    </template>
  </EcModal>

  <EcModal
    :open="cancelling !== null"
    :title="cancelling ? `Cancel: ${cancelling.resource_name}` : ''"
    :description="cancelling ? `${cancelling.title}, ${when(cancelling.starts_on, cancelling.ends_on)}${cancelling.outside ? '. The draft invoice is deleted.' : ''}` : ''"
    @update:open="(v: boolean) => !v && (cancelling = null)"
  >
    <EcField label="Note" for="bk-cancel-note" hint="Optional; the booker is told when it is not theirs">
      <Textarea id="bk-cancel-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Keep it" variant="ghost" @click="cancelling = null" />
      <EcButton label="Cancel the booking" variant="danger" :loading="busy" @click="confirmCancel" />
    </template>
  </EcModal>

  <EcModal
    :open="handing !== null"
    :title="handing ? `${handing.back ? 'Take back' : 'Hand out'}: ${handing.booking.resource_name}` : ''"
    :description="handing ? `${handing.booking.booker_name} · ${handing.booking.title}` : ''"
    @update:open="(v: boolean) => !v && (handing = null)"
  >
    <template v-if="handing">
      <EcField v-if="handing.booking.kind === 'Vehicle'" label="Odometer (km)" for="ho-km" :hint="handing.back ? `Went out at ${handing.booking.odometer_out} km` : ''">
        <InputNumber v-model="handover.odometer" input-id="ho-km" :min="0" :use-grouping="false" fluid />
      </EcField>
      <template v-if="handing.back">
        <EcField label="Condition" for="ho-cond">
          <Select v-model="handover.condition" input-id="ho-cond" :options="['Good', 'Damaged', 'Parts missing']" fluid />
        </EcField>
        <EcField v-if="handover.condition !== 'Good'" label="What is wrong" for="ho-note" hint="Reported as a fault, high priority">
          <Textarea id="ho-note" v-model="handover.note" rows="2" auto-resize fluid />
        </EcField>
      </template>
    </template>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="handing = null" />
      <EcButton :label="handing?.back ? 'Take back' : 'Hand out'" variant="primary" :disabled="!canHand" :loading="busy" @click="confirmHandover" />
    </template>
  </EcModal>

  <EcModal :open="hiring" title="Outside hire" description="A hall hired out to an outside organisation; Finance gets a draft invoice at the room's rate." size="lg" @update:open="(v: boolean) => !v && (hiring = false)">
    <div class="grid four">
      <EcField label="Room" for="hr-room">
        <Select v-model="hire.room" input-id="hr-room" aria-label="Room" :options="data?.hire_rooms ?? []" option-label="room_name" option-value="name" fluid />
      </EcField>
      <EcField label="Date" for="hr-day">
        <DatePicker v-model="hire.day" input-id="hr-day" date-format="dd-mm-yy" :min-date="new Date()" show-icon fluid />
      </EcField>
      <EcField label="From" for="hr-from">
        <Select v-model="hire.from" input-id="hr-from" aria-label="From" :options="TIMES" fluid />
      </EcField>
      <EcField label="To" for="hr-to">
        <Select v-model="hire.to" input-id="hr-to" aria-label="To" :options="TIMES" fluid />
      </EcField>
    </div>
    <div class="grid">
      <EcField label="Event" for="hr-title">
        <InputText id="hr-title" v-model="hire.title" fluid />
      </EcField>
      <EcField label="People" for="hr-people" hint="Optional">
        <InputNumber v-model="hire.attendees" input-id="hr-people" :min="1" fluid />
      </EcField>
      <EcField label="Organisation" for="hr-org">
        <InputText id="hr-org" v-model="hire.organisation" fluid />
      </EcField>
      <EcField label="Contact person" for="hr-contact">
        <InputText id="hr-contact" v-model="hire.contact_name" fluid />
      </EcField>
      <EcField label="Email" for="hr-email" hint="Optional">
        <InputText id="hr-email" v-model="hire.contact_email" type="email" fluid />
      </EcField>
      <EcField label="Phone" for="hr-phone" hint="Optional">
        <InputText id="hr-phone" v-model="hire.contact_phone" fluid />
      </EcField>
    </div>
    <p v-if="hireFee" class="hint"><strong>Fee {{ formatMoney(hireFee) }}</strong> <span class="ec-muted">(to the half hour)</span></p>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="hiring = false" />
      <EcButton
        label="Book and invoice"
        variant="primary"
        :disabled="!hire.room || !hire.day || !hire.title.trim() || !hire.organisation.trim() || !hire.contact_name.trim()"
        :loading="busy"
        @click="confirmHire"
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
  margin-top: 0.75rem;
}

.grid.four {
  grid-template-columns: 1.4fr 1.4fr 1fr 1fr;
}

.find {
  margin: 0.75rem 0;
}

.choices {
  display: grid;
  gap: 0.4rem;
  max-height: 16rem;
  overflow-y: auto;
}

.choice {
  display: flex;
  align-items: flex-start;
  gap: 0.6rem;
  padding: 0.55rem 0.75rem;
  border: 1px solid var(--ec-border);
  border-radius: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.choice.on {
  border-color: var(--ec-primary, currentColor);
}

.choice input {
  margin-top: 0.2rem;
}

.safety {
  margin-top: 0.75rem;
  padding: 0.75rem;
  border: 1px solid var(--ec-border);
  border-radius: 8px;
  font-size: 0.875rem;
}

.safety p {
  margin: 0.35rem 0 0.6rem;
}

.safety label {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.hint {
  margin: 0.75rem 0 0;
  font-size: 0.875rem;
}
</style>
