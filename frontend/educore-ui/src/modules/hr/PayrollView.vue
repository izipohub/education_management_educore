<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import MultiSelect from "primevue/multiselect";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { formatDate, formatMoney, formatMoneyCompact, fromIsoDate, moneySymbol, today, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import StatTile from "@/core/ui/StatTile.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type Adjustment,
  type Adjustments,
  type NewAdjustment,
  type PayrollOverview,
  type Run,
  type SalaryChange,
  type SalaryRow,
  type Salaries,
  type TaxTables,
  addAdjustment,
  cancelAdjustment,
  confirmLeavePayout,
  confirmTaxTables,
  decideRun,
  decideSalaryChange,
  getAdjustments,
  getPayroll,
  getRun,
  getSalaries,
  getTaxTables,
  paymentListUrl,
  prepareOffCycle,
  prepareRun,
  saveTaxTables,
  setSalary,
  submitRun,
  withdrawSalaryChange,
} from "./payroll";

/**
 * Payroll: the Payroll Officer prepares each month and keeps salaries; Finance confirms the tax tables; the payroll
 * approver (the Bursar) approves a month nobody approves their own; then the payslips are in My HR and Finance
 * downloads the bank payment list.
 */
type Tab = "months" | "adjustments" | "salaries" | "tables";
const toast = useToast();
const route = useRoute();
const router = useRouter();
const tab = ref<Tab>((route.query.tab as Tab) || "months");
const overview = ref<PayrollOverview | null>(null);
const run = ref<Run | null>(null);
const salaries = ref<Salaries | null>(null);
const tables = ref<TaxTables | null>(null);
const adjustments = ref<Adjustments | null>(null);
const error = ref("");
const busy = ref(false);

function fail(e: unknown) {
  toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
}
async function act<T>(work: () => Promise<T>, done?: string): Promise<T | undefined> {
  busy.value = true;
  try {
    const out = await work();
    if (done) toast.add({ severity: "success", summary: done, life: 3000 });
    return out;
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}

async function load() {
  try {
    overview.value = await getPayroll();
    if (route.query.run) run.value = await getRun(String(route.query.run));
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);
watch(tab, async (t) => {
  if (t === "salaries" && !salaries.value) salaries.value = (await act(getSalaries)) ?? null;
  if (t === "tables" && !tables.value) loadTables(await act(getTaxTables));
  if (t === "adjustments" && !adjustments.value) adjustments.value = (await act(() => getAdjustments())) ?? null;
}, { immediate: true });

const tabs = computed(() => [
  { value: "months" as Tab, label: "Months", count: overview.value?.to_decide || undefined },
  { value: "adjustments" as Tab, label: "Adjustments", count: overview.value?.pending_adjustments || undefined },
  { value: "salaries" as Tab, label: "Salaries", count: overview.value?.salary_changes_to_decide || undefined },
  { value: "tables" as Tab, label: "Tax tables", count: overview.value && !overview.value.settings.confirmed ? 1 : undefined },
]);

// --- months -------------------------------------------------------------------------------------------------
const monthName = (iso: string) => fromIsoDate(iso).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
/** months that can be prepared: the three before this one, this one and the next, not yet prepared */
const months = computed(() => {
  if (!overview.value) return [];
  const start = fromIsoDate(overview.value.this_month);
  const done = new Set(overview.value.runs.filter((r) => r.run_type !== "Off-cycle").map((r) => r.period));
  return [-3, -2, -1, 0, 1]
    .map((k) => toIsoDate(new Date(start.getFullYear(), start.getMonth() + k, 1)))
    .filter((m) => !done.has(m))
    .map((m) => ({ value: m, label: monthName(m) }));
});
const month = ref<string | null>(null);
watch(months, (m) => (month.value = m.find((x) => x.value === overview.value?.this_month)?.value ?? m[0]?.value ?? null), { immediate: true });

async function open(name: string | null) {
  run.value = name ? ((await act(() => getRun(name))) ?? null) : null;
  router.replace({ query: { ...route.query, run: name ?? undefined } });
}
async function refresh(next: Run | undefined, done?: string) {
  if (!next) return;
  run.value = next;
  overview.value = await getPayroll();
  router.replace({ query: { ...route.query, run: next.name } });
  if (done) toast.add({ severity: "success", summary: done, life: 3000 });
}
const prepare = async (period: string, name?: string) => refresh(await act(() => prepareRun(period, name)), "Payroll calculated");
const submit = async () => run.value && refresh(await act(() => submitRun(run.value!.name)), "Sent for approval");

const deciding = ref<boolean | null>(null);
const note = ref("");
async function decide() {
  if (!run.value || deciding.value === null) return;
  const approve = deciding.value;
  await refresh(await act(() => decideRun(run.value!.name, approve, note.value)), approve ? "Payroll approved" : "Payroll returned");
  deciding.value = null;
  note.value = "";
}
// --- extra (off-cycle) payroll -------------------------------------------------------------------------------
const extra = reactive({ open: false, employees: [] as string[], note: "" });
const staffChoices = ref<{ employee: string; employee_name: string }[]>([]);
async function openExtra() {
  Object.assign(extra, { open: true, employees: [], note: "" });
  if (!staffChoices.value.length) staffChoices.value = (await act(() => getAdjustments()))?.staff ?? [];
}
async function prepareExtra() {
  if (!run.value) return;
  const next = await act(() => prepareOffCycle(run.value!.period, extra.employees, extra.note));
  if (next) extra.open = false;
  await refresh(next, "Extra payroll calculated");
}

// --- adjustments --------------------------------------------------------------------------------------------
const KINDS: NewAdjustment["kind"][] = ["Arrears", "Final pay", "Correction", "Other"];
const adding = ref(false);
const adj = reactive<NewAdjustment>({ employee: "", amount: 0, basic_amount: 0, kind: "Correction", reason: "" });
function newAdjustment() {
  Object.assign(adj, { employee: "", amount: 0, basic_amount: 0, kind: "Correction", reason: "" });
  adding.value = true;
}
async function saveAdjustment() {
  const out = await act(() => addAdjustment({ ...adj }), "Adjustment added for the next payroll");
  if (out) {
    adjustments.value = out;
    adding.value = false;
    overview.value = await getPayroll();
  }
}
// the bank payment list again: Finance says why
const againWhy = ref("");
// a leaver's leave paid on leaving: HR confirms the days
const confirming = ref<Adjustment | null>(null);
const confirmDays = ref<number | null>(null);
function openConfirm(a: Adjustment) {
  confirming.value = a;
  confirmDays.value = a.leave_days;
}
async function saveConfirm() {
  if (!confirming.value || confirmDays.value === null) return;
  const out = await act(() => confirmLeavePayout(confirming.value!.name, confirmDays.value!), "Leave days confirmed");
  if (out) {
    adjustments.value = out;
    confirming.value = null;
    overview.value = await getPayroll();
  }
}
async function cancelAdj(name: string) {
  const out = await act(() => cancelAdjustment(name), "Adjustment cancelled");
  if (out) {
    adjustments.value = out;
    overview.value = await getPayroll();
  }
}

const allowances = (l: { housing_allowance: number; transport_allowance: number; other_allowance: number }) =>
  (l.housing_allowance || 0) + (l.transport_allowance || 0) + (l.other_allowance || 0);

// --- salaries -----------------------------------------------------------------------------------------------
const editing = ref<SalaryRow | null>(null);
const form = reactive({ from: null as Date | null, basic: 0, housing_allowance: 0, transport_allowance: 0, other_allowance: 0, pension_member: true, note: "" });
function edit(row: SalaryRow) {
  editing.value = row;
  const s = row.salary;
  const now = today();
  Object.assign(form, {
    from: new Date(now.getFullYear(), now.getMonth() + 1, 1),
    basic: s?.basic ?? 0,
    housing_allowance: s?.housing_allowance ?? 0,
    transport_allowance: s?.transport_allowance ?? 0,
    other_allowance: s?.other_allowance ?? 0,
    pension_member: s ? !!s.pension_member : true,
    note: "",
  });
}
async function saveSalary() {
  if (!editing.value || !form.from) return;
  const { from, pension_member, ...values } = form;
  const out = await act(
    () => setSalary(editing.value!.employee, toIsoDate(from!), { ...values, pension_member: pension_member ? 1 : 0 }),
    salaries.value?.needs_approval ? "Salary change sent for approval" : "Salary saved",
  );
  if (out) {
    salaries.value = out;
    editing.value = null;
  }
}
const waiting = computed(() => (salaries.value?.changes ?? []).filter((c) => c.status === "Pending"));
const decided = computed(() => (salaries.value?.changes ?? []).filter((c) => c.status !== "Pending").slice(0, 10));
const changeTotal = (c: SalaryChange) => c.basic + allowances(c);
const declining = ref<SalaryChange | null>(null);
const declineNote = ref("");
async function afterChange(out: Salaries | undefined) {
  if (!out) return;
  salaries.value = out;
  declining.value = null;
  overview.value = await getPayroll();
}
async function approveChange(c: SalaryChange) {
  await afterChange(await act(() => decideSalaryChange(c.name, true), "Salary change approved"));
}
async function declineChange() {
  if (!declining.value) return;
  const name = declining.value.name;
  await afterChange(await act(() => decideSalaryChange(name, false, declineNote.value), "Salary change declined"));
}
async function withdrawChange(c: SalaryChange) {
  await afterChange(await act(() => withdrawSalaryChange(c.name), "Salary change withdrawn"));
}
const KIND_LABELS = { salary: "Salary changed", new: "New", left: "Not paid", net: "Net pay moved" } as const;

// --- tax tables ---------------------------------------------------------------------------------------------
const t = reactive({
  tax_year: "",
  brackets: [] as { over: number; rate: number }[],
  ssc_rate: 0,
  ceilings: [] as { from: Date | null; ceiling: number }[],
  pension_fund: "",
  pension_employee_rate: 0,
  pension_employer_rate: 0,
  pension_tax_cap: 0,
});
function loadTables(data: TaxTables | undefined) {
  if (!data) return;
  tables.value = data;
  Object.assign(t, {
    tax_year: data.tax_year ?? "",
    brackets: data.brackets.map((b) => ({ ...b })),
    ssc_rate: data.ssc_rate,
    ceilings: data.ceilings.map((c) => ({ from: fromIsoDate(c.from_date), ceiling: c.ceiling })),
    pension_fund: data.pension_fund ?? "",
    pension_employee_rate: data.pension_employee_rate,
    pension_employer_rate: data.pension_employer_rate,
    pension_tax_cap: data.pension_tax_cap,
  });
}
async function saveTables() {
  const data = await act(
    () =>
      saveTaxTables({
        ...t,
        ceilings: t.ceilings.filter((c) => c.from).map((c) => ({ from_date: toIsoDate(c.from!), ceiling: c.ceiling })),
      }),
    "Tax tables saved",
  );
  loadTables(data);
  if (data && overview.value) overview.value.settings = data;
}
async function confirmTables() {
  const data = await act(confirmTaxTables, "Tax tables confirmed");
  loadTables(data);
  if (data && overview.value) overview.value.settings = data;
}
</script>

<template>
  <section class="page">
    <PageHeader title="Payroll" subtitle="Monthly pay, PAYE, Social Security and the pension fund" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!overview" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-model="tab" :tabs="tabs" label="Payroll" />

      <template v-if="tab === 'months'">
        <Message v-if="!overview.settings.confirmed" severity="warn" :closable="false">
          Finance has not confirmed the tax tables. Payroll can be calculated, but not sent for approval until they are confirmed.
        </Message>

        <template v-if="run">
          <EcPanel :title="`Payroll for ${run.month}`" :note="run.prepared_by_name ? `Prepared by ${run.prepared_by_name}` : undefined">
            <template #note>
              <StatusTag kind="payroll" :value="run.status" />
              <EcButton label="All months" variant="ghost" size="sm" @click="open(null)" />
            </template>
            <div class="tiles">
              <StatTile label="Staff paid" :value="run.staff_count" />
              <StatTile label="Gross pay" :value="formatMoneyCompact(run.total_gross)" :hint="formatMoney(run.total_gross)" />
              <StatTile label="PAYE" :value="formatMoneyCompact(run.total_paye)" :hint="formatMoney(run.total_paye)" />
              <StatTile label="Net pay" :value="formatMoneyCompact(run.total_net)" :hint="formatMoney(run.total_net)" />
            </div>
            <Message v-if="run.status === 'Returned' && run.decision_note" severity="error" :closable="false">
              Returned by {{ run.decided_by_name }}: {{ run.decision_note }}
            </Message>
            <Message v-if="run.without_salary.length" severity="warn" :closable="false">
              No salary set, so not paid: {{ run.without_salary.map((s) => s.employee_name).join(", ") }}
            </Message>
            <Message v-if="run.left_off?.length" severity="warn" :closable="false">
              Left off this payroll because of their status: {{ run.left_off.map((s) => `${s.employee_name} (${s.status.toLowerCase()})`).join(", ") }}
            </Message>
            <Message v-if="run.no_bank.length" severity="warn" :closable="false">
              No bank account on record: {{ run.no_bank.join(", ") }}
            </Message>
            <p v-if="run.status === 'Submitted' && run.own && overview.can_approve" class="ec-muted own">
              You prepared this payroll, so another approver must decide it.
            </p>
            <p v-if="run.run_type === 'Off-cycle' && run.note" class="ec-muted own">Why this extra payroll: {{ run.note }}</p>
            <div v-if="run.changes?.length" class="changes">
              <h3>Changes since the month before</h3>
              <table class="ec-table">
                <thead>
                  <tr><th>Staff member</th><th>Change</th><th class="num">Net before</th><th class="num">Net now</th></tr>
                </thead>
                <tbody>
                  <tr v-for="c in run.changes" :key="`${c.kind}-${c.employee}`">
                    <td>{{ c.employee_name }}<span class="sub">{{ KIND_LABELS[c.kind] }}</span></td>
                    <td>{{ c.detail }}</td>
                    <td class="num">{{ c.net_before === null ? "" : formatMoney(c.net_before) }}</td>
                    <td class="num">{{ c.net === null ? "" : formatMoney(c.net) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <template v-if="run.can_prepare || run.can_decide || run.can_off_cycle" #footer>
              <EcButton v-if="run.can_off_cycle" label="Extra payroll" variant="ghost" size="sm" @click="openExtra" />
              <template v-if="run.can_prepare">
                <EcButton label="Recalculate" variant="ghost" size="sm" :loading="busy" @click="prepare(run.period, run.name)" />
                <EcButton label="Send for approval" variant="primary" size="sm" :disabled="!run.settings.confirmed" :loading="busy" @click="submit" />
              </template>
              <template v-if="run.can_decide">
                <EcButton label="Return" variant="ghost" size="sm" @click="deciding = false" />
                <EcButton label="Approve" variant="primary" size="sm" @click="deciding = true" />
              </template>
            </template>
          </EcPanel>

          <EcPanel v-if="run.status === 'Approved'" title="Bank payments" note="Net pay for each bank, to load into the bank" flush>
            <table class="ec-table">
              <thead>
                <tr><th>Bank</th><th class="num">Staff</th><th class="num">Amount</th><th></th></tr>
              </thead>
              <tbody>
                <tr v-for="b in run.banks" :key="b.bank">
                  <td>{{ b.bank || "No bank account" }}</td>
                  <td class="num">{{ b.staff }}</td>
                  <td class="num">{{ formatMoney(b.amount) }}</td>
                  <td class="act">
                    <template v-if="b.bank && run.can_export && (!run.exports?.length || againWhy.trim())">
                      <a :href="paymentListUrl(run.name, 'csv', b.bank, againWhy.trim() || undefined)">CSV</a>
                      <a :href="paymentListUrl(run.name, 'xlsx', b.bank, againWhy.trim() || undefined)">Excel</a>
                    </template>
                  </td>
                </tr>
              </tbody>
            </table>
            <div v-if="run.exports?.length" class="exports">
              <p class="ec-muted">Downloaded already:</p>
              <p v-for="e in run.exports" :key="e" class="sub">{{ e }}</p>
              <InputText v-if="run.can_export" v-model="againWhy" placeholder="Why it is needed again" aria-label="Why the payment list is needed again" size="small" fluid />
            </div>
            <p v-if="!run.can_export" class="exports ec-muted">Finance downloads the bank payment list.</p>
            <template v-if="run.can_export && (!run.exports?.length || againWhy.trim())" #footer>
              <a class="all" :href="paymentListUrl(run.name, 'xlsx', undefined, againWhy.trim() || undefined)">All banks (Excel)</a>
              <a class="all" :href="paymentListUrl(run.name, 'csv', undefined, againWhy.trim() || undefined)">All banks (CSV)</a>
            </template>
          </EcPanel>

          <EcPanel title="Staff" flush>
            <table class="ec-table">
              <thead>
                <tr>
                  <th>Staff member</th><th class="num">Days</th><th class="num">Basic</th><th class="num">Allowances</th><th class="num">Pension</th>
                  <th class="num">Social Security</th><th class="num">PAYE</th><th class="num">Net</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="l in run.lines" :key="l.name">
                  <td>{{ l.employee_name }}<span class="sub">{{ l.designation }}</span></td>
                  <td class="num">
                    {{ l.paid_days }}<span v-if="l.paid_days !== l.working_days" class="sub">of {{ l.working_days }}</span>
                  </td>
                  <td class="num">{{ formatMoney(l.basic) }}</td>
                  <td class="num">
                    {{ formatMoney(allowances(l)) }}<span v-if="l.claims" class="sub">Claims {{ formatMoney(l.claims) }}</span>
                    <span v-if="l.adjustments" class="sub" :title="l.adjustments_note ?? undefined">Adjustments {{ formatMoney(l.adjustments) }}</span>
                  </td>
                  <td class="num">{{ formatMoney(l.pension_employee) }}</td>
                  <td class="num">{{ formatMoney(l.ssc_employee) }}</td>
                  <td class="num">{{ formatMoney(l.paye) }}</td>
                  <td class="num strong">{{ formatMoney(l.net) }}</td>
                </tr>
              </tbody>
            </table>
          </EcPanel>
        </template>

        <template v-else>
          <EcPanel v-if="overview.can_prepare && months.length" title="Prepare a month">
            <div class="prepare">
              <Select v-model="month" :options="months" option-label="label" option-value="value" aria-label="Month" />
              <EcButton label="Calculate" variant="primary" size="sm" :disabled="!month" :loading="busy" @click="month && prepare(month)" />
            </div>
          </EcPanel>
          <EcPanel title="Months" flush>
            <p v-if="!overview.runs.length" class="empty ec-muted">No payroll yet.</p>
            <table v-else class="ec-table">
              <thead>
                <tr><th>Month</th><th>Status</th><th class="num">Staff</th><th class="num">Gross</th><th class="num">Net</th><th></th></tr>
              </thead>
              <tbody>
                <tr v-for="r in overview.runs" :key="r.name">
                  <td>{{ r.month }}</td>
                  <td>
                    <StatusTag kind="payroll" :value="r.status" />
                    <span v-if="r.decided_by_name" class="sub">{{ r.decided_by_name }}, {{ formatDate(r.decided_on) }}</span>
                  </td>
                  <td class="num">{{ r.staff_count }}</td>
                  <td class="num">{{ formatMoney(r.total_gross) }}</td>
                  <td class="num">{{ formatMoney(r.total_net) }}</td>
                  <td class="act"><EcButton :label="r.can_decide ? 'Review' : 'Open'" :variant="r.can_decide ? 'primary' : 'ghost'" size="sm" @click="open(r.name)" /></td>
                </tr>
              </tbody>
            </table>
          </EcPanel>
        </template>
      </template>

      <EcPanel
        v-else-if="tab === 'adjustments'"
        title="Adjustments"
        note="Paid or deducted in the next payroll, and shown on the payslip. Months already paid are worked out again when a salary is backdated or unpaid leave changes."
        flush
      >
        <Message v-if="overview.corrects_paid_months === false" severity="info" :closable="false">
          Months already paid are not worked out again (Institution Settings, Payroll corrections): backdated salaries and late unpaid leave are refused.
        </Message>
        <EcSkeleton v-if="!adjustments" shape="lines" :rows="4" label="Loading" />
        <p v-else-if="!adjustments.rows.length" class="empty ec-muted">Nothing waiting for a payroll.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th>Why</th><th class="num">Amount</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="a in adjustments.rows" :key="a.name">
              <td>{{ a.employee_name }}<span class="sub">{{ a.kind }}{{ a.for_month ? `, ${a.for_month}` : "" }}</span></td>
              <td>
                {{ a.reason }}
                <span class="sub">{{
                  a.source === "Recalculation"
                    ? "Worked out by the payroll"
                    : a.source === "Leave payout"
                      ? a.confirmed_by_name
                        ? `Days confirmed by ${a.confirmed_by_name}`
                        : a.needs_confirmation
                          ? "Waiting for HR to confirm the days"
                          : "Worked out from the leave balance"
                      : a.added_by_name
                }}</span>
              </td>
              <td class="num">{{ formatMoney(a.amount) }}</td>
              <td><StatusTag kind="adjustment" :value="a.status" /><span v-if="a.payroll_run" class="sub">{{ a.payroll_run }}</span></td>
              <td class="act">
                <EcButton v-if="a.can_confirm" label="Confirm days" variant="ghost" size="sm" :loading="busy" @click="openConfirm(a)" />
                <EcButton v-if="a.can_cancel" label="Cancel" variant="ghost" size="sm" :loading="busy" @click="cancelAdj(a.name)" />
              </td>
            </tr>
          </tbody>
        </table>
        <template v-if="adjustments?.can_add" #footer>
          <EcButton label="Add adjustment" variant="primary" size="sm" @click="newAdjustment" />
        </template>
      </EcPanel>

      <template v-else-if="tab === 'salaries'">
      <EcPanel v-if="waiting.length" title="Salary changes waiting for approval" note="Made once someone other than the person who asked approves them" flush>
        <table class="ec-table">
          <thead>
            <tr><th>Staff member</th><th class="num">Before</th><th class="num">New a month</th><th>From</th><th>Asked for by</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="c in waiting" :key="c.name">
              <td>{{ c.employee_name }}<span v-if="c.note" class="sub">{{ c.note }}</span></td>
              <td class="num">{{ formatMoney(c.current_basic + c.current_allowances) }}</td>
              <td class="num strong">{{ formatMoney(changeTotal(c)) }}<span class="sub">Basic {{ formatMoney(c.basic) }}</span></td>
              <td>{{ formatDate(c.from_date) }}</td>
              <td>{{ c.requested_by_name }}<span class="sub">{{ formatDate(c.requested_on) }}</span></td>
              <td class="act">
                <template v-if="c.can_decide">
                  <EcButton label="Decline" variant="ghost" size="sm" @click="(declining = c), (declineNote = '')" />
                  <EcButton label="Approve" variant="primary" size="sm" :loading="busy" @click="approveChange(c)" />
                </template>
                <EcButton v-else-if="c.can_withdraw" label="Withdraw" variant="ghost" size="sm" @click="withdrawChange(c)" />
                <span v-else class="ec-muted">Another approver decides</span>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
      <EcPanel title="Salaries" :note="salaries?.needs_approval ? 'A change applies from the date given once someone else approves it; a date in a month already paid is settled in the next payroll' : 'A change applies from the date given; a date in a month already paid is settled in the next payroll'" flush>
        <EcSkeleton v-if="!salaries" shape="lines" :rows="6" label="Loading" />
        <table v-else class="ec-table">
          <thead>
            <tr><th>Staff member</th><th class="num">Basic a month</th><th class="num">Allowances</th><th>From</th><th>Pension</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="s in salaries.rows" :key="s.employee">
              <td>{{ s.employee_name }}<span class="sub">{{ s.designation }}</span></td>
              <template v-if="s.salary">
                <td class="num">{{ formatMoney(s.salary.basic) }}</td>
                <td class="num">{{ formatMoney(allowances(s.salary)) }}</td>
                <td>{{ formatDate(s.salary.from_date) }}</td>
                <td>{{ s.salary.pension_member ? "Member" : "Not a member" }}</td>
              </template>
              <td v-else colspan="4" class="ec-muted">No salary set</td>
              <td class="act">
                <span v-if="s.waiting" class="ec-muted">Change waiting for approval</span>
                <span v-else-if="s.own && salaries.can_edit" class="ec-muted">Your own salary</span>
                <EcButton v-else-if="salaries.can_edit" :label="s.salary ? 'Change' : 'Set'" variant="ghost" size="sm" @click="edit(s)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
      <EcPanel v-if="decided.length" title="Recently decided salary changes" flush>
        <table class="ec-table">
          <thead>
            <tr><th>Staff member</th><th class="num">New a month</th><th>From</th><th>Decision</th></tr>
          </thead>
          <tbody>
            <tr v-for="c in decided" :key="c.name">
              <td>{{ c.employee_name }}<span class="sub">Asked for by {{ c.requested_by_name }}</span></td>
              <td class="num">{{ formatMoney(changeTotal(c)) }}</td>
              <td>{{ formatDate(c.from_date) }}</td>
              <td>
                <StatusTag kind="salaryChange" :value="c.status" />
                <span class="sub">{{ [c.decided_by_name, c.decision_note].filter(Boolean).join(": ") }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
      </template>

      <template v-else-if="tab === 'tables'">
        <EcSkeleton v-if="!tables" shape="lines" :rows="6" label="Loading" />
        <template v-else>
          <Message :severity="tables.confirmed ? 'success' : 'warn'" :closable="false">
            <template v-if="tables.confirmed">Confirmed by {{ tables.confirmed_by }} on {{ formatDate(tables.confirmed_on) }}.</template>
            <template v-else>
              Not yet confirmed by Finance. Check these figures against NamRA and the Social Security Commission; a change by anyone but Finance needs confirming again.
            </template>
            <EcButton v-if="tables.can_confirm && !tables.confirmed" class="confirm" label="Confirm" variant="primary" size="sm" :loading="busy" @click="confirmTables" />
          </Message>

          <EcPanel title="PAYE" note="Annual taxable income; the rate applies to the part above each amount">
            <SettingRow label="Tax year" help="March to February" for="tax-year">
              <InputText id="tax-year" v-model="t.tax_year" :disabled="!tables.can_edit" fluid />
            </SettingRow>
            <table class="ec-table brackets">
              <thead>
                <tr><th>Income over ({{ moneySymbol() }})</th><th>Rate</th><th></th></tr>
              </thead>
              <tbody>
                <tr v-for="(b, i) in t.brackets" :key="i">
                  <td><InputNumber v-model="b.over" :min="0" :disabled="!tables.can_edit" :aria-label="`Bracket ${i + 1} from`" fluid /></td>
                  <td><InputNumber v-model="b.rate" :min="0" :max="100" suffix="%" :disabled="!tables.can_edit" :aria-label="`Bracket ${i + 1} rate`" fluid /></td>
                  <td class="act"><EcButton v-if="tables.can_edit && i > 0" label="Remove" variant="ghost" size="sm" @click="t.brackets.splice(i, 1)" /></td>
                </tr>
              </tbody>
            </table>
            <EcButton v-if="tables.can_edit" label="Add bracket" variant="ghost" size="sm" @click="t.brackets.push({ over: 0, rate: 0 })" />
          </EcPanel>

          <EcPanel title="Social Security" note="On basic salary up to the ceiling, from the employee and again from the university">
            <SettingRow label="Rate, each side" for="ssc-rate">
              <InputNumber v-model="t.ssc_rate" input-id="ssc-rate" :min="0" :max="100" :max-fraction-digits="2" suffix="%" :disabled="!tables.can_edit" fluid />
            </SettingRow>
            <table class="ec-table brackets">
              <thead>
                <tr><th>From</th><th>Monthly ceiling ({{ moneySymbol() }})</th><th></th></tr>
              </thead>
              <tbody>
                <tr v-for="(c, i) in t.ceilings" :key="i">
                  <td><DatePicker v-model="c.from" date-format="dd-mm-yy" :disabled="!tables.can_edit" :aria-label="`Ceiling ${i + 1} from`" fluid /></td>
                  <td><InputNumber v-model="c.ceiling" :min="0" :disabled="!tables.can_edit" :aria-label="`Ceiling ${i + 1}`" fluid /></td>
                  <td class="act"><EcButton v-if="tables.can_edit && t.ceilings.length > 1" label="Remove" variant="ghost" size="sm" @click="t.ceilings.splice(i, 1)" /></td>
                </tr>
              </tbody>
            </table>
            <EcButton v-if="tables.can_edit" label="Add ceiling" variant="ghost" size="sm" @click="t.ceilings.push({ from: null, ceiling: 0 })" />
          </EcPanel>

          <EcPanel title="Pension fund" note="Percentages of basic salary; the employee's part is deducted before PAYE, up to the yearly limit">
            <SettingRow label="Fund" for="pension-fund">
              <InputText id="pension-fund" v-model="t.pension_fund" :disabled="!tables.can_edit" fluid />
            </SettingRow>
            <SettingRow label="Employee" for="pension-employee">
              <InputNumber v-model="t.pension_employee_rate" input-id="pension-employee" :min="0" :max="100" :max-fraction-digits="2" suffix="%" :disabled="!tables.can_edit" fluid />
            </SettingRow>
            <SettingRow label="University" for="pension-employer">
              <InputNumber v-model="t.pension_employer_rate" input-id="pension-employer" :min="0" :max="100" :max-fraction-digits="2" suffix="%" :disabled="!tables.can_edit" fluid />
            </SettingRow>
            <SettingRow label="Deductible for PAYE, at most a year" for="pension-cap">
              <InputNumber v-model="t.pension_tax_cap" input-id="pension-cap" :min="0" :prefix="`${moneySymbol()} `" :disabled="!tables.can_edit" fluid />
            </SettingRow>
            <template v-if="tables.can_edit" #footer>
              <EcButton label="Save tax tables" variant="primary" size="sm" :loading="busy" @click="saveTables" />
            </template>
          </EcPanel>
        </template>
      </template>
    </template>
  </section>

  <EcModal
    :open="deciding !== null"
    :title="deciding ? `Approve the payroll for ${run?.month}` : `Return the payroll for ${run?.month}`"
    :description="deciding ? 'The payslips are released to staff and the bank payment list is made.' : 'Say what needs correcting: the Payroll Officer reads it.'"
    @update:open="(v: boolean) => !v && (deciding = null)"
  >
    <EcField :label="deciding ? 'Note' : 'What needs correcting'" for="payroll-note">
      <Textarea id="payroll-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
      <EcButton :label="deciding ? 'Approve' : 'Return'" :variant="deciding ? 'primary' : 'danger'" :disabled="!deciding && !note.trim()" :loading="busy" @click="decide" />
    </template>
  </EcModal>

  <EcModal
    :open="extra.open"
    :title="`Extra payroll for ${run?.month ?? ''}`"
    description="For staff the month's payroll left out, or adjustments that cannot wait for next month. It needs approval like any payroll."
    @update:open="(v: boolean) => !v && (extra.open = false)"
  >
    <div class="form">
      <EcField label="Staff" for="extra-staff">
        <MultiSelect
          v-model="extra.employees"
          input-id="extra-staff"
          :options="staffChoices"
          option-label="employee_name"
          option-value="employee"
          display="chip"
          filter
          fluid
        />
      </EcField>
      <EcField label="Why" for="extra-note">
        <Textarea id="extra-note" v-model="extra.note" rows="2" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="extra.open = false" />
      <EcButton label="Calculate" variant="primary" :disabled="!extra.employees.length || !extra.note.trim()" :loading="busy" @click="prepareExtra" />
    </template>
  </EcModal>

  <EcModal
    :open="adding"
    title="Add an adjustment"
    description="Paid in the next payroll; a negative amount is deducted. The payroll approver sees it, and the staff member reads the reason on their payslip."
    @update:open="(v: boolean) => !v && (adding = false)"
  >
    <div class="form">
      <EcField label="Staff member" for="adj-staff">
        <Select v-model="adj.employee" input-id="adj-staff" :options="adjustments?.staff ?? []" option-label="employee_name" option-value="employee" filter fluid />
      </EcField>
      <EcField label="Kind" for="adj-kind">
        <Select v-model="adj.kind" input-id="adj-kind" :options="KINDS" fluid />
      </EcField>
      <EcField label="Amount" for="adj-amount" hint="Negative to deduct">
        <InputNumber v-model="adj.amount" input-id="adj-amount" :prefix="`${moneySymbol()} `" :max-fraction-digits="2" fluid />
      </EcField>
      <EcField label="Of which basic salary" for="adj-basic" hint="Pension and Social Security are worked out on this part">
        <InputNumber v-model="adj.basic_amount" input-id="adj-basic" :prefix="`${moneySymbol()} `" :max-fraction-digits="2" fluid />
      </EcField>
      <EcField label="Reason" for="adj-reason">
        <Textarea id="adj-reason" v-model="adj.reason" rows="2" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="adding = false" />
      <EcButton label="Add" variant="primary" :disabled="!adj.employee || !adj.amount || !adj.reason.trim()" :loading="busy" @click="saveAdjustment" />
    </template>
  </EcModal>

  <EcModal
    :open="declining !== null"
    :title="`Decline the salary change: ${declining?.employee_name ?? ''}`"
    description="The person who asked for it is told why."
    @update:open="(v: boolean) => !v && (declining = null)"
  >
    <EcField label="Why" for="decline-note">
      <Textarea id="decline-note" v-model="declineNote" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="declining = null" />
      <EcButton label="Decline" variant="danger" :disabled="!declineNote.trim()" :loading="busy" @click="declineChange" />
    </template>
  </EcModal>

  <EcModal
    :open="editing !== null"
    :title="`Salary: ${editing?.employee_name ?? ''}`"
    description="Amounts a month. If the date is in a month already paid, the difference is paid or deducted in the next payroll."
    @update:open="(v: boolean) => !v && (editing = null)"
  >
    <div class="form">
      <EcField label="From" for="salary-from">
        <DatePicker v-model="form.from" input-id="salary-from" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="Basic salary" for="salary-basic">
        <InputNumber v-model="form.basic" input-id="salary-basic" :min="0" :prefix="`${moneySymbol()} `" :max-fraction-digits="2" fluid />
      </EcField>
      <EcField label="Housing allowance" for="salary-housing">
        <InputNumber v-model="form.housing_allowance" input-id="salary-housing" :min="0" :prefix="`${moneySymbol()} `" :max-fraction-digits="2" fluid />
      </EcField>
      <EcField label="Transport allowance" for="salary-transport">
        <InputNumber v-model="form.transport_allowance" input-id="salary-transport" :min="0" :prefix="`${moneySymbol()} `" :max-fraction-digits="2" fluid />
      </EcField>
      <EcField label="Other allowance" for="salary-other">
        <InputNumber v-model="form.other_allowance" input-id="salary-other" :min="0" :prefix="`${moneySymbol()} `" :max-fraction-digits="2" fluid />
      </EcField>
      <label class="check"><Checkbox v-model="form.pension_member" binary input-id="salary-pension" /> Member of the pension fund</label>
      <EcField label="Note" for="salary-note">
        <InputText id="salary-note" v-model="form.note" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editing = null" />
      <EcButton label="Save" variant="primary" :disabled="!form.from || !form.basic" :loading="busy" @click="saveSalary" />
    </template>
  </EcModal>

  <EcModal
    :open="confirming !== null"
    :title="`Leave owed: ${confirming?.employee_name ?? ''}`"
    description="Annual leave not taken by the last day, paid with the last payroll. Correct the days if the balance is wrong."
    @update:open="(v: boolean) => !v && (confirming = null)"
  >
    <div class="form">
      <EcField label="Leave days owed" for="leave-owed" :hint="confirming?.daily_rate ? `${formatMoney(confirming.daily_rate)} a day` : undefined">
        <InputNumber v-model="confirmDays" input-id="leave-owed" :min="0" :max-fraction-digits="1" fluid />
      </EcField>
      <p v-if="confirming?.daily_rate && confirmDays !== null" class="ec-muted">Paid: {{ formatMoney(confirmDays * confirming.daily_rate) }}</p>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="confirming = null" />
      <EcButton label="Confirm days" variant="primary" :disabled="confirmDays === null" :loading="busy" @click="saveConfirm" />
    </template>
  </EcModal>
</template>

<style scoped>
.changes {
  margin-top: 1rem;
}

.changes h3 {
  margin: 0 0 0.5rem;
  font-size: 0.9375rem;
  font-weight: 600;
}

.page {
  display: grid;
  gap: 1rem;
}

.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.75rem;
  margin-bottom: 0.75rem;
}

.prepare {
  display: flex;
  gap: 0.6rem;
  align-items: center;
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
  white-space: nowrap;
}

.strong {
  font-weight: 600;
}

.act {
  text-align: right;
  white-space: nowrap;
}

.act :deep(button + button),
.act a + a {
  margin-left: 0.6rem;
}

.all + .all {
  margin-left: 1rem;
}

.own {
  margin: 0.5rem 0 0;
  font-size: 0.875rem;
}

.brackets {
  margin: 0.5rem 0;
}

.confirm {
  margin-left: 0.75rem;
}

.form {
  display: grid;
  gap: 0.75rem;
}

.check {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
.exports {
  padding: 0.75rem 1.25rem;
}
</style>
