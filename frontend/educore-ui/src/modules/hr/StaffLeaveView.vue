<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import InputNumber from "primevue/inputnumber";
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useSession } from "@/core/auth/session";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type CarriedLeave,
  type DetailChange,
  type Entitlements,
  FIELD_LABELS,
  HR_ROLES,
  type LeaveApplication,
  type TeamLeave,
  carryAgreementUrl,
  changeDocumentUrl,
  decideChange,
  decideLeave,
  extendCarry,
  getCarried,
  getChanges,
  getEntitlements,
  getTeamLeave,
  saveEntitlements,
} from "./api";

/**
 * Staff leave, for those who decide: a line manager the applications of the staff who report to them; HR those of
 * staff without a manager, every application of its campuses, the changes of staff details to verify and the
 * leave entitlements (at least the Labour Act's).
 */
type Tab = "decide" | "all" | "changes" | "carried" | "entitlements";
const toast = useToast();
const route = useRoute();
const session = useSession();
const isHr = computed(() => session.hasRole(...HR_ROLES));
const tab = ref<Tab>((route.query.tab as Tab) || "decide");
const team = ref<TeamLeave | null>(null);
const changes = ref<DetailChange[] | null>(null);
const entitlements = ref<Entitlements | null>(null);
const carried = ref<CarriedLeave[] | null>(null);
const error = ref("");
const busy = ref(false);

async function load() {
  try {
    team.value = await getTeamLeave();
    if (isHr.value) {
      changes.value = (await getChanges()).rows;
      carried.value = (await getCarried()).rows;
      entitlements.value = await getEntitlements();
      Object.assign(days, Object.fromEntries(entitlements.value.types.map((t) => [t.setting, t.days])));
      perConfinement.value = entitlements.value.per_event.maternity_per_confinement ?? true;
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);

const toDecide = computed(() => (team.value?.rows ?? []).filter((r) => r.can_decide));
const waitingChanges = computed(() => (changes.value ?? []).filter((c) => c.status === "Requested"));
const tabs = computed(() => [
  { value: "decide" as Tab, label: "To decide", count: toDecide.value.length },
  ...(isHr.value
    ? [
        { value: "all" as Tab, label: "All leave" },
        { value: "changes" as Tab, label: "Detail changes", count: waitingChanges.value.length },
        { value: "carried" as Tab, label: "Carried leave", count: (carried.value ?? []).filter((c) => c.left).length },
        { value: "entitlements" as Tab, label: "Entitlements" },
      ]
    : [{ value: "all" as Tab, label: "My staff's leave" }]),
]);
const rows = computed(() => (tab.value === "decide" ? toDecide.value : (team.value?.rows ?? [])));
const period = (a: LeaveApplication) => (a.from_date === a.to_date ? formatDate(a.from_date) : `${formatDate(a.from_date)} to ${formatDate(a.to_date)}`);
const unit = (d: string | null | undefined) => (d ?? "").replace(/ - [A-Z]+$/, "");
const describe = (values: Record<string, string | null>) =>
  Object.entries(values)
    .filter(([, v]) => v)
    .map(([k, v]) => `${FIELD_LABELS[k] ?? k}: ${v}`)
    .join(" · ");

// --- deciding -------------------------------------------------------------------------------------------
const deciding = ref<{ kind: "leave" | "change"; name: string; title: string; approve: boolean } | null>(null);
const note = ref("");
function decide(kind: "leave" | "change", name: string, title: string, approve: boolean) {
  deciding.value = { kind, name, title, approve };
  note.value = "";
}
async function confirm() {
  const d = deciding.value;
  if (!d) return;
  busy.value = true;
  try {
    if (d.kind === "leave") team.value = await decideLeave(d.name, d.approve, note.value);
    else {
      changes.value = (await decideChange(d.name, d.approve, note.value)).rows;
      team.value = await getTeamLeave();
    }
    toast.add({ severity: "success", summary: d.approve ? (d.kind === "leave" ? "Leave approved" : "Change made") : "Decision recorded", life: 3000 });
    deciding.value = null;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}

// --- carried annual leave: six months on the staff member's signed agreement ---------------------------
const extending = ref<CarriedLeave | null>(null);
const agreement = ref<File | null>(null);
function pick(event: Event) {
  agreement.value = (event.target as HTMLInputElement).files?.[0] ?? null;
}
async function extend() {
  if (!extending.value || !agreement.value) return;
  busy.value = true;
  try {
    carried.value = (await extendCarry(extending.value.name, agreement.value)).rows;
    toast.add({ severity: "success", summary: "Extended to six months", life: 3000 });
    extending.value = null;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}

// --- entitlements ---------------------------------------------------------------------------------------
const days = reactive<Record<string, number>>({});
const perConfinement = ref(true);
const changed = computed(
  () => (entitlements.value?.types ?? []).some((t) => days[t.setting] !== t.days) || perConfinement.value !== (entitlements.value?.per_event.maternity_per_confinement ?? true),
);
async function saveDays() {
  busy.value = true;
  try {
    entitlements.value = await saveEntitlements({ ...days, maternity_per_confinement: perConfinement.value });
    toast.add({ severity: "success", summary: "Entitlements saved", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Staff leave" :subtitle="isHr ? 'Leave, detail changes and entitlements' : 'Leave of the staff who report to you'" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!team" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-model="tab" :tabs="tabs" label="Staff leave" />

      <EcPanel v-if="tab === 'decide' || tab === 'all'" :title="tab === 'decide' ? 'Waiting for your decision' : 'Applications'" flush>
        <p v-if="!rows.length" class="empty ec-muted">{{ tab === "decide" ? "Nothing waiting for you." : "No leave applied for." }}</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th>Leave</th><th>Dates</th><th class="num">Days</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="a in rows" :key="a.name">
              <td>{{ a.employee_name }}<span class="sub">{{ unit(a.department) }}</span></td>
              <td>{{ a.leave_type }}<span v-if="a.description" class="sub">{{ a.description }}</span></td>
              <td>{{ period(a) }}</td>
              <td class="num">{{ a.total_leave_days }}</td>
              <td>
                <StatusTag kind="leave" :value="a.status" />
                <span class="sub">{{ a.status === "Open" ? `With ${a.approver_name}` : a.educore_decision_note }}</span>
              </td>
              <td class="act">
                <template v-if="a.can_decide">
                  <EcButton label="Not approved" variant="ghost" size="sm" @click="decide('leave', a.name, `${a.employee_name}: ${a.leave_type}`, false)" />
                  <EcButton label="Approve" variant="primary" size="sm" @click="decide('leave', a.name, `${a.employee_name}: ${a.leave_type}`, true)" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'changes'" title="Changes to staff details" note="Check each against its document; nobody verifies their own" flush>
        <p v-if="!changes?.length" class="empty ec-muted">No changes sent.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th>Change</th><th>Sent</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="c in changes" :key="c.name">
              <td>{{ c.employee_name }}</td>
              <td>
                {{ c.kind }}<span class="sub">{{ describe(c.changes) }}</span>
                <a v-if="c.document" class="doc" :href="changeDocumentUrl(c.name)" target="_blank" rel="noopener">Document</a>
              </td>
              <td>{{ formatDate(c.requested_on) }}</td>
              <td>
                <StatusTag kind="detail" :value="c.status" />
                <span v-if="c.decided_by_name" class="sub">{{ c.decided_by_name }}<template v-if="c.decision_note"> · {{ c.decision_note }}</template></span>
              </td>
              <td class="act">
                <template v-if="c.can_decide">
                  <EcButton label="Not made" variant="ghost" size="sm" @click="decide('change', c.name, `${c.employee_name}: ${c.kind}`, false)" />
                  <EcButton label="Verified" variant="primary" size="sm" @click="decide('change', c.name, `${c.employee_name}: ${c.kind}`, true)" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel
        v-else-if="tab === 'carried'"
        title="Annual leave carried over"
        note="To be taken within four months of the cycle's end, six with the staff member's written agreement; a month's written warning before it lapses"
        flush
      >
        <p v-if="!carried?.length" class="empty ec-muted">No carried leave to take.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th class="num">Carried</th><th class="num">Still to take</th><th>Take by</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="c in carried" :key="c.name">
              <td>{{ c.employee_name }}</td>
              <td class="num">{{ c.carried }}</td>
              <td class="num">{{ c.left }}</td>
              <td>
                {{ formatDate(c.until) }}
                <span class="sub">
                  <template v-if="c.extended">Extended by agreement · <a :href="carryAgreementUrl(c.name)" target="_blank" rel="noopener">Agreement</a></template>
                  <template v-if="c.extended && c.warned_on"> · </template>
                  <template v-if="c.warned_on">Warned {{ formatDate(c.warned_on) }}</template>
                </span>
              </td>
              <td class="act">
                <EcButton v-if="c.can_extend" label="Extend to six months" variant="ghost" size="sm" @click="(extending = c), (agreement = null)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="entitlements" title="Leave entitlements" note="At least the Labour Act's; a new number applies from each staff member's next leave year">
        <SettingRow
          v-for="t in entitlements.types"
          :key="t.setting"
          :label="t.leave_type"
          :help="`${t.calendar_days ? 'Calendar days' : 'Working days'} ${t.setting === 'maternity_days' && perConfinement ? 'for each confinement' : t.cycle_years === 1 ? 'a year' : `in each ${t.cycle_years}-year cycle`}; at least ${t.minimum}`"
          :for="`ent-${t.setting}`"
        >
          <InputNumber v-model="days[t.setting]" :input-id="`ent-${t.setting}`" :min="t.minimum" :disabled="!entitlements.can_edit" suffix=" days" fluid />
        </SettingRow>
        <SettingRow
          label="Maternity leave per confinement"
          help="The full leave for each confinement, taken within twelve months, and it may run into the next year. Off: by calendar year."
          for="ent-maternity-event"
        >
          <Checkbox v-model="perConfinement" binary input-id="ent-maternity-event" :disabled="!entitlements.can_edit" />
        </SettingRow>
        <template v-if="entitlements.can_edit" #footer>
          <EcButton label="Save" variant="primary" size="sm" :disabled="!changed" :loading="busy" @click="saveDays" />
        </template>
      </EcPanel>
    </template>
  </section>

  <EcModal
    :open="deciding !== null"
    :title="deciding?.title ?? ''"
    :description="deciding?.approve ? 'A note is optional.' : 'Say why: the staff member reads it.'"
    @update:open="(v: boolean) => !v && (deciding = null)"
  >
    <EcField :label="deciding?.approve ? 'Note' : 'Why'" for="decide-note">
      <Textarea id="decide-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
      <EcButton
        :label="deciding?.approve ? (deciding.kind === 'leave' ? 'Approve' : 'Verified') : deciding?.kind === 'leave' ? 'Not approved' : 'Not made'"
        :variant="deciding?.approve ? 'primary' : 'danger'"
        :disabled="!deciding?.approve && !note.trim()"
        :loading="busy"
        @click="confirm"
      />
    </template>
  </EcModal>

  <EcModal
    :open="extending !== null"
    :title="`Extend: ${extending?.employee_name ?? ''}`"
    description="Six months from the end of the cycle instead of four. Attach the staff member's signed agreement, given before the four months are up."
    @update:open="(v: boolean) => !v && (extending = null)"
  >
    <EcField label="Signed agreement" for="carry-file" hint="PDF, JPG or PNG">
      <input id="carry-file" type="file" accept=".pdf,.jpg,.jpeg,.png" @change="pick" />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="extending = null" />
      <EcButton label="Extend" variant="primary" :disabled="!agreement" :loading="busy" @click="extend" />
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

.doc {
  font-size: 0.8125rem;
}
</style>
