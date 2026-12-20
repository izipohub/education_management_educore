<script setup lang="ts">
import Message from "primevue/message";
import MultiSelect from "primevue/multiselect";
import Select from "primevue/select";
import SelectButton from "primevue/selectbutton";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type AccessOverview, type AccessRequest, confirmAccess, heldPositions, loadAccess, rejectAccess, requestAccess, withdrawAccess } from "./access";

/**
 * Staff access: HR (or the head of the unit) asks for a position and its campuses and units for a member of staff;
 * the Registrar confirms academic positions, the Bursar finance positions and the executive the rest. Confirming
 * applies it. Leavers' logins close by themselves on their relieving date.
 */
type Tab = "waiting" | "done";
const toast = useToast();
const data = ref<AccessOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("waiting");

async function load() {
  try {
    data.value = await loadAccess();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);

async function run(action: () => Promise<unknown>, done: string) {
  busy.value = true;
  try {
    await action();
    await load();
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
    return false;
  } finally {
    busy.value = false;
  }
}

const rows = computed(() => (data.value?.rows ?? []).filter((r) => (tab.value === "waiting" ? r.status === "Requested" : r.status !== "Requested")));
const tabs = computed(() => [
  { value: "waiting" as Tab, label: "Waiting", count: data.value?.rows.filter((r) => r.status === "Requested").length },
  { value: "done" as Tab, label: "Decided" },
]);
const lines = (v: string | null) => (v ?? "").split("\n").filter(Boolean);
const short = (unit: string) => unit.replace(/ - [^-]+$/, "");

// --- asking ---------------------------------------------------------------------------------------------
interface Draft {
  employee: string | null;
  action: "Give" | "Remove";
  position: string | null;
  campuses: string[];
  units: string[];
  reason: string;
}
const draft = ref<Draft | null>(null);
const held = ref<string[]>([]);
function openRequest() {
  draft.value = { employee: null, action: "Give", position: null, campuses: [], units: [], reason: "" };
  held.value = [];
}
watch(
  () => draft.value?.employee,
  async (employee) => {
    held.value = employee ? await heldPositions(employee).catch(() => []) : [];
  },
);
const positionOptions = computed(() => {
  const all = data.value?.positions ?? [];
  if (draft.value?.action === "Remove") return all.filter((p) => held.value.includes(p.position));
  return all.filter((p) => !held.value.includes(p.position));
});
const confirmer = computed(() => data.value?.positions.find((p) => p.position === draft.value?.position)?.label);
async function send() {
  const d = draft.value;
  if (!d?.employee || !d.position) return;
  const ok = await run(
    () => requestAccess({ employee: d.employee!, position: d.position!, action: d.action, campuses: d.campuses, units: d.units, reason: d.reason.trim() }),
    "Asked for confirmation",
  );
  if (ok) draft.value = null;
}

// --- deciding -------------------------------------------------------------------------------------------
const rejecting = ref<AccessRequest | null>(null);
const note = ref("");
const confirm = (r: AccessRequest) => run(() => confirmAccess(r.name), `${r.position} ${r.action === "Give" ? "given to" : "removed from"} ${r.employee_name}`);
async function reject() {
  const r = rejecting.value;
  if (r && (await run(() => rejectAccess(r.name, note.value.trim()), "Not confirmed"))) {
    rejecting.value = null;
    note.value = "";
  }
}
const withdraw = (r: AccessRequest) => run(() => withdrawAccess(r.name), "Request withdrawn");
</script>

<template>
  <section class="page">
    <PageHeader title="Staff access" subtitle="Positions asked for staff, confirmed by the side of the university they belong to">
      <template v-if="data?.can_request" #actions>
        <EcButton label="Ask for access" variant="primary" @click="openRequest" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-model="tab" :tabs="tabs" label="Requests" />
      <EcPanel :title="tab === 'waiting' ? 'Waiting for confirmation' : 'Decided'" note="A leaver's login closes on their relieving date, with every position removed." flush>
        <p v-if="!rows.length" class="empty ec-muted">{{ tab === "waiting" ? "No pending items." : "No decisions recorded yet." }}</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Member of staff</th><th>Position</th><th>Asked by</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.name">
              <td>{{ r.employee_name }}<span class="sub">{{ r.user ?? "No login yet" }}</span></td>
              <td>
                {{ r.action === "Give" ? "Give" : "Remove" }} {{ r.position }}
                <span v-if="lines(r.campuses).length" class="sub">{{ lines(r.campuses).join(", ") }}</span>
                <span v-if="lines(r.units).length" class="sub">{{ lines(r.units).map(short).join(", ") }}</span>
                <span class="sub">{{ r.reason }}</span>
              </td>
              <td>{{ r.requested_by_name }}<span class="sub">{{ formatDate(r.requested_on) }}</span></td>
              <td>{{ r.status }}<span v-if="r.note" class="sub warn">{{ r.note }}</span></td>
              <td class="act">
                <template v-if="r.can_decide">
                  <EcButton label="Don't confirm" variant="ghost" size="sm" @click="rejecting = r" />
                  <EcButton label="Confirm" variant="primary" size="sm" :loading="busy" @click="confirm(r)" />
                </template>
                <EcButton v-else-if="r.mine && r.status === 'Requested'" label="Withdraw" variant="ghost" size="sm" :loading="busy" @click="withdraw(r)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>
  </section>

  <EcModal :open="draft !== null" title="Ask for access" description="Nobody confirms their own request or their own access." size="lg" @update:open="(v: boolean) => !v && (draft = null)">
    <div v-if="draft && data" class="form">
      <div class="grid">
        <EcField label="Member of staff" for="sa-employee">
          <Select v-model="draft.employee" input-id="sa-employee" :options="data.employees" option-label="employee_name" option-value="name" filter fluid />
        </EcField>
        <EcField label="Action" for="sa-action">
          <SelectButton v-model="draft.action" input-id="sa-action" :options="['Give', 'Remove']" :allow-empty="false" />
        </EcField>
      </div>
      <p v-if="held.length" class="sub">Holds now: {{ held.join(", ") }}</p>
      <EcField label="Position" for="sa-position" :hint="confirmer ? `Confirmed by the holder of: ${confirmer}` : undefined">
        <Select v-model="draft.position" input-id="sa-position" :options="positionOptions" option-label="position" option-value="position" filter fluid />
      </EcField>
      <div v-if="draft.action === 'Give'" class="grid">
        <EcField label="Campuses" for="sa-campuses" hint="None for every campus">
          <MultiSelect v-model="draft.campuses" input-id="sa-campuses" :options="data.campuses" display="chip" fluid />
        </EcField>
        <EcField label="Faculties or departments" for="sa-units" :hint="data.hr ? 'Optional' : 'Your own'">
          <MultiSelect v-model="draft.units" input-id="sa-units" :options="data.units.map((u) => ({ value: u, label: short(u) }))" option-label="label" option-value="value" display="chip" filter fluid />
        </EcField>
      </div>
      <EcField label="Why" for="sa-reason"><Textarea id="sa-reason" v-model="draft.reason" rows="3" auto-resize fluid /></EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="draft = null" />
      <EcButton label="Ask" variant="primary" :loading="busy" :disabled="!draft?.employee || !draft?.position || !draft?.reason.trim()" @click="send" />
    </template>
  </EcModal>

  <EcModal :open="rejecting !== null" :title="rejecting ? `Don't confirm ${rejecting.position}` : ''" @update:open="(v: boolean) => !v && (rejecting = null)">
    <EcField label="Why" for="sa-note"><Textarea id="sa-note" v-model="note" rows="3" auto-resize fluid /></EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="rejecting = null" />
      <EcButton label="Don't confirm" variant="primary" :loading="busy" :disabled="!note.trim()" @click="reject" />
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
  margin: 0;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.sub.warn {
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

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}
</style>
