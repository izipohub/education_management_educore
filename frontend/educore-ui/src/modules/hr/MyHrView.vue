<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate, formatMoney, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatTile from "@/core/ui/StatTile.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type ChangeKind,
  type Contact,
  FIELD_LABELS,
  type MyHr,
  acknowledgeAsset,
  applyLeave,
  getMyHr,
  leaveDays,
  payslipUrl,
  requestChange,
  saveContact,
  withdrawChange,
  withdrawLeave,
} from "./api";

/**
 * My HR, for every member of staff: leave (balances, applying, withdrawing), payslips, their details (contact at
 * once; bank account and ID through HR) and their qualifications and appointment.
 */
type Tab = "leave" | "payslips" | "details" | "appointment" | "assets";
const toast = useToast();
const route = useRoute();
const data = ref<MyHr | null>(null);
const error = ref("");
const tab = ref<Tab>((route.query.tab as Tab) || "leave");
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);
const busy = ref(false);

async function load() {
  try {
    data.value = await getMyHr();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);

async function run(action: () => Promise<MyHr>, done: string) {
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

const tabs = computed(() => [
  { value: "leave" as Tab, label: "Leave" },
  { value: "payslips" as Tab, label: "Payslips" },
  { value: "details" as Tab, label: "My details" },
  { value: "appointment" as Tab, label: "Qualifications and appointment" },
  ...(data.value?.assets?.length ? [{ value: "assets" as Tab, label: "Assets", count: unacknowledged.value }] : []),
]);
// --- assets in their custody ----------------------------------------------------------------------------
const unacknowledged = computed(() => (data.value?.assets ?? []).filter((a) => !a.acknowledged_on).length);
const acknowledge = (asset: string) => run(() => acknowledgeAsset(asset), "Acknowledged");
const waiting = computed(() => (data.value?.changes ?? []).filter((c) => c.status === "Requested"));
const cycle = (b: { from: string | null; to: string | null; per_event?: boolean }) =>
  b.from && b.to ? `${formatDate(b.from)} to ${formatDate(b.to)}` : b.per_event ? "For each confinement" : "";
const days = (n: number | null | undefined) => (n == null ? "" : `${Number(n.toFixed(1))} ${n === 1 ? "day" : "days"}`);
const period = (from: string, to: string) => (from === to ? formatDate(from) : `${formatDate(from)} to ${formatDate(to)}`);

// --- applying for leave -------------------------------------------------------------------------------
const applying = ref(false);
const form = reactive<{ leave_type: string; from: Date | null; to: Date | null; half_day: boolean; reason: string }>({
  leave_type: "Annual Leave",
  from: null,
  to: null,
  half_day: false,
  reason: "",
});
const counted = ref<number | null>(null);
function openApply() {
  Object.assign(form, { leave_type: data.value?.leave_types?.[0] ?? "Annual Leave", from: null, to: null, half_day: false, reason: "" });
  counted.value = null;
  applying.value = true;
}
watch(
  () => [form.leave_type, form.from, form.to, form.half_day] as const,
  async ([type, from, to, half]) => {
    counted.value = null;
    if (!from) return;
    const end = half ? from : (to ?? from);
    if (end < from) return;
    try {
      counted.value = (await leaveDays(type, toIsoDate(from), toIsoDate(end), half)).days;
    } catch {
      counted.value = null;
    }
  },
);
watch(
  () => form.half_day,
  (half) => half && (form.to = form.from),
);
const canApply = computed(() => Boolean(form.from && (form.half_day || form.to) && counted.value));
async function submitLeave() {
  if (!form.from) return;
  const to = form.half_day ? form.from : (form.to ?? form.from);
  if (await run(() => applyLeave(form.leave_type, toIsoDate(form.from!), toIsoDate(to), form.reason, form.half_day), "Leave applied for")) applying.value = false;
}
const withdrawing = ref<string | null>(null);
async function confirmWithdraw() {
  const name = withdrawing.value;
  if (name && (await run(() => withdrawLeave(name), "Leave withdrawn"))) withdrawing.value = null;
}

// --- contact details ----------------------------------------------------------------------------------
const editingContact = ref(false);
const contact = reactive<Contact>({
  cell_number: null,
  personal_email: null,
  current_address: null,
  permanent_address: null,
  person_to_be_contacted: null,
  emergency_phone_number: null,
  relation: null,
});
function editContact() {
  Object.assign(contact, data.value?.contact ?? {});
  editingContact.value = true;
}
async function storeContact() {
  if (await run(() => saveContact({ ...contact }), "Contact details saved")) editingContact.value = false;
}

// --- changes through HR -------------------------------------------------------------------------------
const changing = ref<ChangeKind | null>(null);
const change = reactive<Record<string, string | number | null>>({});
const file = ref<File | null>(null);
const FIELDS: Record<ChangeKind, string[]> = {
  "Bank account": ["bank_name", "bank_ac_no"],
  Identity: ["educore_national_id", "passport_number"],
  Qualification: ["qualification", "school_univ", "level", "year_of_passing", "maj_opt_subj"],
};
const CHANGE_TITLES: Record<ChangeKind, string> = {
  "Bank account": "Change your bank account",
  Identity: "Change your ID or passport number",
  Qualification: "Add a qualification",
};
const CHANGE_HELP: Record<ChangeKind, string> = {
  "Bank account": "HR verifies the account against the bank's letter before your salary is paid into it.",
  Identity: "HR verifies the number against your ID or passport before it changes on your record.",
  Qualification: "HR verifies the certificate before the qualification is added to your record.",
};
function openChange(kind: ChangeKind) {
  for (const k of Object.keys(change)) delete change[k];
  for (const f of FIELDS[kind]) change[f] = null;
  file.value = null;
  changing.value = kind;
}
function pick(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null;
}
const needsFile = computed(() => changing.value === "Bank account" || changing.value === "Qualification");
async function submitChange() {
  const kind = changing.value;
  if (kind && (await run(() => requestChange(kind, { ...change }, file.value), "Sent to HR to verify"))) changing.value = null;
}
const describe = (values: Record<string, string | null>) =>
  Object.entries(values)
    .filter(([, v]) => v)
    .map(([k, v]) => `${FIELD_LABELS[k] ?? k}: ${v}`)
    .join(" · ");
</script>

<template>
  <section class="page">
    <PageHeader title="My HR" :subtitle="data?.name ? `${data.name}${data.appointment?.designation ? ' · ' + data.appointment.designation : ''}` : 'Leave, payslips and your details'" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <Message v-else-if="!data.employee" severity="info" :closable="false">
      HR has not set up your staff record yet. Once it has, your leave, payslips and details appear here.
    </Message>

    <template v-else>
      <EcTabs v-model="tab" :tabs="tabs" label="My HR" />

      <!-- leave -->
      <template v-if="tab === 'leave'">
        <div class="tiles">
          <StatTile
            v-for="b in data.balances?.filter((x) => !x.unpaid)"
            :key="b.leave_type"
            :label="b.leave_type"
            :value="days(b.left)"
            :hint="`left of ${days(b.allocated)} · ${b.pending ? days(b.pending) + ' waiting · ' : ''}${cycle(b)}`"
          />
        </div>
        <Message v-for="b in data.balances?.filter((x) => x.carried)" :key="`carried-${b.leave_type}`" severity="warn" :closable="false">
          {{ days(b.carried) }} of your annual leave are carried from your last leave cycle. Take them by {{ formatDate(b.carried_until) }}, or they lapse.
        </Message>
        <EcPanel title="Applications" flush>
          <template #note>
            <span class="head-note">
              <span class="ec-muted">Decided by {{ data.leave_approver }}</span>
              <EcButton label="Apply for leave" variant="primary" size="sm" @click="openApply" />
            </span>
          </template>
          <p v-if="!data.applications?.length" class="empty ec-muted">No leave applied for yet.</p>
          <table v-else class="ec-table">
            <thead>
              <tr><th>Leave</th><th>Dates</th><th class="num">Days</th><th>Status</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="a in data.applications" :key="a.name">
                <td>{{ a.leave_type }}<span v-if="a.description" class="sub">{{ a.description }}</span></td>
                <td>{{ period(a.from_date, a.to_date) }}</td>
                <td class="num">{{ a.total_leave_days }}</td>
                <td>
                  <StatusTag kind="leave" :value="a.status" />
                  <span v-if="a.educore_decision_note" class="sub">{{ a.educore_decision_note }}</span>
                </td>
                <td class="act"><EcButton v-if="a.can_withdraw" label="Withdraw" variant="ghost" size="sm" @click="withdrawing = a.name" /></td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
      </template>

      <!-- payslips -->
      <EcPanel v-else-if="tab === 'payslips'" title="Payslips" flush>
        <p v-if="!data.payslips?.length" class="empty ec-muted">Your payslips appear here once HR runs the payroll.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Month</th><th class="num">Gross</th><th class="num">Deductions</th><th class="num">Net pay</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="p in data.payslips" :key="p.name">
              <td>{{ period(p.start_date, p.end_date) }}</td>
              <td class="num">{{ formatMoney(p.gross_pay) }}</td>
              <td class="num">{{ formatMoney(p.total_deduction) }}</td>
              <td class="num strong">{{ formatMoney(p.net_pay) }}</td>
              <td class="act"><a class="pdf" :href="payslipUrl(p.name)" target="_blank" rel="noopener">PDF</a></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <!-- details -->
      <template v-else-if="tab === 'details'">
        <EcPanel title="Contact">
          <template #note><EcButton label="Edit" variant="ghost" size="sm" @click="editContact" /></template>
          <dl class="facts">
            <div><dt>Mobile</dt><dd>{{ data.contact?.cell_number || "Not given" }}</dd></div>
            <div><dt>Personal email</dt><dd>{{ data.contact?.personal_email || "Not given" }}</dd></div>
            <div><dt>Current address</dt><dd>{{ data.contact?.current_address || "Not given" }}</dd></div>
            <div><dt>Permanent address</dt><dd>{{ data.contact?.permanent_address || "Not given" }}</dd></div>
            <div>
              <dt>Emergency contact</dt>
              <dd>
                <template v-if="data.contact?.person_to_be_contacted">
                  {{ data.contact.person_to_be_contacted }}<template v-if="data.contact.relation"> ({{ data.contact.relation }})</template>
                  <template v-if="data.contact.emergency_phone_number"> · {{ data.contact.emergency_phone_number }}</template>
                </template>
                <template v-else>Not given</template>
              </dd>
            </div>
          </dl>
        </EcPanel>
        <EcPanel title="Bank account and identity" note="Changes are verified by HR">
          <dl class="facts">
            <div>
              <dt>Bank account</dt>
              <dd>{{ data.bank?.bank_name ? `${data.bank.bank_name} ${data.bank.bank_ac_no ?? ""}` : "Not given" }}</dd>
              <EcButton label="Change" variant="ghost" size="sm" :aria-label="'Change your bank account'" @click="openChange('Bank account')" />
            </div>
            <div>
              <dt>ID or passport</dt>
              <dd>{{ data.identity?.educore_national_id || data.identity?.passport_number || "Not given" }}</dd>
              <EcButton label="Change" variant="ghost" size="sm" :aria-label="'Change your ID or passport number'" @click="openChange('Identity')" />
            </div>
          </dl>
        </EcPanel>
        <EcPanel v-if="data.changes?.length" title="Changes sent to HR" flush>
          <table class="ec-table">
            <tbody>
              <tr v-for="c in data.changes" :key="c.name">
                <td>{{ c.kind }}<span class="sub">{{ describe(c.changes) }}</span></td>
                <td>{{ formatDate(c.requested_on) }}</td>
                <td><StatusTag kind="detail" :value="c.status" /><span v-if="c.decision_note" class="sub">{{ c.decision_note }}</span></td>
                <td class="act">
                  <EcButton v-if="c.status === 'Requested'" label="Withdraw" variant="ghost" size="sm" :loading="busy" @click="run(() => withdrawChange(c.name), 'Change withdrawn')" />
                </td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
      </template>

      <!-- assets -->
      <EcPanel v-else-if="tab === 'assets'" title="Assets in your custody" note="Check you have each one, then acknowledge it; hand them over before you leave" flush>
        <table class="ec-table">
          <thead>
            <tr><th>Asset</th><th>Where</th><th>Since</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="a in data.assets" :key="a.name">
              <td>{{ a.asset_name }}<span class="sub">{{ a.name }} · {{ a.category }}</span></td>
              <td>{{ a.campus }}<span v-if="a.room" class="sub">{{ a.room }}</span></td>
              <td>{{ a.since ? formatDate(a.since) : "" }}</td>
              <td class="act">
                <span v-if="a.acknowledged_on" class="ec-muted">Acknowledged {{ formatDate(a.acknowledged_on.slice(0, 10)) }}</span>
                <EcButton v-else label="Acknowledge" variant="primary" size="sm" :loading="busy" @click="acknowledge(a.name)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <!-- qualifications and appointment -->
      <template v-else>
        <EcPanel title="Appointment">
          <dl class="facts">
            <div><dt>Position</dt><dd>{{ data.appointment?.designation || "Not recorded" }}</dd></div>
            <div><dt>Department</dt><dd>{{ data.appointment?.department?.replace(/ - [A-Z]+$/, "") || "Not recorded" }}</dd></div>
            <div><dt>Campus</dt><dd>{{ data.appointment?.campus || "University-wide" }}</dd></div>
            <div><dt>Employment</dt><dd>{{ data.appointment?.employment_type || "Not recorded" }}</dd></div>
            <div><dt>Joined</dt><dd>{{ formatDate(data.appointment?.date_of_joining) || "Not recorded" }}</dd></div>
            <div v-if="data.appointment?.contract_end_date"><dt>Contract ends</dt><dd>{{ formatDate(data.appointment.contract_end_date) }}</dd></div>
            <div><dt>Reports to</dt><dd>{{ data.appointment?.reports_to || "Not recorded" }}</dd></div>
          </dl>
          <template v-if="data.appointment?.history.length">
            <h3 class="minor">Earlier positions</h3>
            <ul class="history">
              <li v-for="(h, i) in data.appointment.history" :key="i">
                {{ h.designation }}<template v-if="h.department">, {{ h.department.replace(/ - [A-Z]+$/, "") }}</template>
                <span class="ec-muted"> · {{ formatDate(h.from_date) }} to {{ h.to_date ? formatDate(h.to_date) : "now" }}</span>
              </li>
            </ul>
          </template>
        </EcPanel>
        <EcPanel title="Qualifications" flush>
          <template #note><EcButton label="Add a qualification" variant="ghost" size="sm" @click="openChange('Qualification')" /></template>
          <p v-if="!data.qualifications?.length" class="empty ec-muted">No qualifications recorded yet.</p>
          <table v-else class="ec-table">
            <thead>
              <tr><th>Qualification</th><th>Institution</th><th>Level</th><th class="num">Year</th></tr>
            </thead>
            <tbody>
              <tr v-for="(q, i) in data.qualifications" :key="i">
                <td>{{ q.qualification }}<span v-if="q.maj_opt_subj" class="sub">{{ q.maj_opt_subj }}</span></td>
                <td>{{ q.school_univ }}</td>
                <td>{{ q.level }}</td>
                <td class="num">{{ q.year_of_passing }}</td>
              </tr>
            </tbody>
          </table>
          <p v-if="waiting.some((c) => c.kind === 'Qualification')" class="empty ec-muted">A qualification is with HR to verify (My details).</p>
        </EcPanel>
      </template>
    </template>
  </section>

  <EcModal v-model:open="applying" title="Apply for leave" size="md">
    <div class="form">
      <EcField label="Leave" for="leave-type">
        <Select v-model="form.leave_type" input-id="leave-type" :options="data?.leave_types ?? []" fluid />
      </EcField>
      <div class="pair">
        <EcField label="First day" for="leave-from">
          <DatePicker v-model="form.from" input-id="leave-from" date-format="dd-mm-yy" show-icon fluid />
        </EcField>
        <EcField v-if="!form.half_day" label="Last day" for="leave-to">
          <DatePicker v-model="form.to" input-id="leave-to" date-format="dd-mm-yy" :min-date="form.from ?? undefined" show-icon fluid />
        </EcField>
      </div>
      <label class="check"><Checkbox v-model="form.half_day" binary input-id="leave-half" /> <span>Half a day</span></label>
      <EcField label="Reason" for="leave-reason" hint="Optional for annual leave">
        <Textarea id="leave-reason" v-model="form.reason" rows="2" auto-resize fluid />
      </EcField>
      <p v-if="counted !== null" class="count">
        {{ counted ? `${days(counted)} of leave` : "These are weekends or holidays: no leave is needed." }}
      </p>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="applying = false" />
      <EcButton label="Apply" variant="primary" :disabled="!canApply" :loading="busy" @click="submitLeave" />
    </template>
  </EcModal>

  <EcModal :open="withdrawing !== null" title="Withdraw the leave" description="Your line manager no longer sees it, and the days go back to your balance." @update:open="(v: boolean) => !v && (withdrawing = null)">
    <template #footer>
      <EcButton label="Keep it" variant="ghost" @click="withdrawing = null" />
      <EcButton label="Withdraw" variant="danger" :loading="busy" @click="confirmWithdraw" />
    </template>
  </EcModal>

  <EcModal v-model:open="editingContact" title="Contact details" size="md">
    <div class="form">
      <div class="pair">
        <EcField label="Mobile" for="c-cell"><InputText id="c-cell" v-model="contact.cell_number" fluid /></EcField>
        <EcField label="Personal email" for="c-email"><InputText id="c-email" v-model="contact.personal_email" type="email" fluid /></EcField>
      </div>
      <EcField label="Current address" for="c-current"><Textarea id="c-current" v-model="contact.current_address" rows="2" auto-resize fluid /></EcField>
      <EcField label="Permanent address" for="c-permanent"><Textarea id="c-permanent" v-model="contact.permanent_address" rows="2" auto-resize fluid /></EcField>
      <div class="pair">
        <EcField label="Emergency contact" for="c-person"><InputText id="c-person" v-model="contact.person_to_be_contacted" fluid /></EcField>
        <EcField label="Relationship" for="c-relation"><InputText id="c-relation" v-model="contact.relation" fluid /></EcField>
      </div>
      <EcField label="Emergency contact's phone" for="c-phone"><InputText id="c-phone" v-model="contact.emergency_phone_number" fluid /></EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingContact = false" />
      <EcButton label="Save" variant="primary" :loading="busy" @click="storeContact" />
    </template>
  </EcModal>

  <EcModal :open="changing !== null" :title="changing ? CHANGE_TITLES[changing] : ''" :description="changing ? CHANGE_HELP[changing] : ''" size="md" @update:open="(v: boolean) => !v && (changing = null)">
    <div v-if="changing" class="form">
      <template v-for="f in FIELDS[changing]" :key="f">
        <EcField v-if="f === 'level'" :label="FIELD_LABELS[f]!" :for="`ch-${f}`">
          <Select v-model="change[f]" :input-id="`ch-${f}`" :options="data?.levels ?? []" fluid />
        </EcField>
        <EcField v-else-if="f === 'year_of_passing'" :label="FIELD_LABELS[f]!" :for="`ch-${f}`">
          <InputNumber v-model="change[f] as number | null" :input-id="`ch-${f}`" :use-grouping="false" :min="1950" fluid />
        </EcField>
        <EcField v-else :label="FIELD_LABELS[f]!" :for="`ch-${f}`">
          <InputText :id="`ch-${f}`" v-model="change[f] as string" fluid />
        </EcField>
      </template>
      <EcField :label="needsFile ? 'Supporting document' : 'Supporting document (optional)'" for="ch-file" :hint="changing === 'Bank account' ? 'A letter or statement from the bank, PDF, JPG or PNG' : 'PDF, JPG or PNG'">
        <input id="ch-file" type="file" accept=".pdf,.jpg,.jpeg,.png" @change="pick" />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="changing = null" />
      <EcButton label="Send to HR" variant="primary" :disabled="needsFile && !file" :loading="busy" @click="submitChange" />
    </template>
  </EcModal>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}

.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(14rem, 1fr));
  gap: 0.75rem;
}

.head-note {
  display: inline-flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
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

.strong {
  font-weight: 600;
}

.act {
  text-align: right;
  white-space: nowrap;
}

.facts {
  display: grid;
  gap: 0.6rem;
  margin: 0;
}

.facts > div {
  display: grid;
  grid-template-columns: 12rem minmax(0, 1fr) auto;
  gap: 1rem;
  align-items: center;
  font-size: 0.875rem;
}

.facts dt {
  color: var(--ec-muted);
}

.facts dd {
  margin: 0;
  white-space: pre-line;
  overflow-wrap: anywhere;
}

.minor {
  margin: 1rem 0 0.4rem;
  font-size: 0.875rem;
}

.history {
  margin: 0;
  padding-left: 1.1rem;
  font-size: 0.875rem;
}

.form {
  display: grid;
  gap: 0.9rem;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.9rem;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.875rem;
}

.count {
  margin: 0;
  font-weight: 600;
  font-size: 0.875rem;
}

.pdf {
  font-size: 0.875rem;
}

@media (max-width: 640px) {
  .pair,
  .facts > div {
    grid-template-columns: 1fr;
    gap: 0.25rem;
  }
}
</style>
