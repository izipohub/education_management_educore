<script setup lang="ts">
import AutoComplete from "primevue/autocomplete";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate, formatMoney, moneySymbol, today, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { findStudents } from "@/modules/finance/api";
import {
  type Adjustment,
  type Arrangement,
  type CorrectionType,
  type CorrectionsOverview,
  type Reversal,
  type StudentAccount,
  approveCorrection,
  declineCorrection,
  endArrangement,
  getCorrections,
  getStudentAccount,
  requestAdjustment,
  requestArrangement,
  requestReversal,
  withdrawCorrection,
} from "./api";

/**
 * Fee corrections (educore.finance.corrections): the fees office asks for a payment to be reversed, a credit or a
 * charge on a student's fees, or a payment arrangement; the holder of the "Fee adjustments" approval decides, never
 * on what they asked for themselves.
 */
type Tab = "decide" | "reversals" | "adjustments" | "arrangements";
type Row = Reversal | Adjustment | Arrangement;
const route = useRoute();
const toast = useToast();
const data = ref<CorrectionsOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("reversals");

async function load(next?: CorrectionsOverview) {
  try {
    data.value = next ?? (await getCorrections());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
const waiting = computed<Row[]>(() => (data.value ? [...data.value.reversals, ...data.value.adjustments, ...data.value.arrangements].filter((r) => r.can_decide) : []));
onMounted(async () => {
  await load();
  const wanted = route.query.tab as Tab | undefined;
  if (wanted && ["reversals", "adjustments", "arrangements"].includes(wanted)) tab.value = wanted;
  else if (waiting.value.length) tab.value = "decide";
});
const tabs = computed(() => {
  const d = data.value;
  const out: { value: Tab; label: string; count?: number }[] = [];
  if (d?.can_decide) out.push({ value: "decide", label: "To approve", count: waiting.value.length });
  out.push({ value: "reversals", label: "Payment reversals" }, { value: "adjustments", label: "Fee adjustments" }, { value: "arrangements", label: "Payment arrangements" });
  return out;
});
const rows = computed<Row[]>(() => {
  if (!data.value) return [];
  if (tab.value === "decide") return waiting.value;
  return data.value[tab.value];
});

async function run(action: () => Promise<CorrectionsOverview>, done: string) {
  busy.value = true;
  try {
    await load(await action());
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}

function what(r: Row): string {
  if (r.kind_of === "Payment Reversal") {
    const v = r as Reversal;
    return `Reverse ${formatMoney(v.amount)} (${v.source.toLowerCase()}, ${v.payment_entry})${v.reassign_to ? `, to be recorded for ${v.reassign_to}` : ""}`;
  }
  if (r.kind_of === "Fee Adjustment") {
    const a = r as Adjustment;
    return a.kind === "Credit" ? `Credit ${formatMoney(a.amount)} against ${a.invoice}` : `Charge ${formatMoney(a.amount)}: ${a.item}`;
  }
  const g = r as Arrangement;
  const last = g.instalments[g.instalments.length - 1];
  return `${formatMoney(g.total)} in ${g.instalments.length} instalments${last ? `, the last on ${formatDate(last.due_date)}` : ""}`;
}
function state(r: Row): string {
  if (r.kind_of === "Payment Arrangement" && r.status === "Approved") {
    const s = (r as Arrangement).standing;
    if (s) return s.state === "Behind" ? `Behind: ${formatMoney(s.paid)} paid of ${formatMoney(s.due)} due` : `Kept: ${formatMoney(s.paid)} paid${s.next_due ? `, next due ${formatDate(s.next_due)}` : ""}`;
  }
  return r.status;
}

// --- deciding -----------------------------------------------------------------------------------------------------
type Act = "approve" | "decline" | "withdraw" | "end";
const acting = ref<{ row: Row; act: Act } | null>(null);
const note = ref("");
const TITLE: Record<Act, string> = { approve: "Approve", decline: "Decline", withdraw: "Withdraw", end: "End the arrangement" };
function open(row: Row, act: Act) {
  note.value = "";
  acting.value = { row, act };
}
const noteNeeded = computed(() => acting.value?.act === "decline" || acting.value?.act === "end");
async function act() {
  if (!acting.value || (noteNeeded.value && !note.value.trim())) return;
  const { row, act: a } = acting.value;
  const t = row.kind_of as CorrectionType;
  const call = {
    approve: () => approveCorrection(t, row.name, note.value || undefined),
    decline: () => declineCorrection(t, row.name, note.value),
    withdraw: () => withdrawCorrection(t, row.name),
    end: () => endArrangement(row.name, note.value),
  }[a];
  if (await run(call, { approve: "Approved", decline: "Declined", withdraw: "Withdrawn", end: "Arrangement ended" }[a])) acting.value = null;
}

// --- asking -------------------------------------------------------------------------------------------------------
type Ask = "reversal" | "credit" | "charge" | "arrangement";
const asking = ref(false);
const kind = ref<Ask>("reversal");
const student = ref<{ name: string; label: string } | null>(null);
const suggestions = ref<{ name: string; label: string }[]>([]);
const account = ref<StudentAccount | null>(null);
const payment = ref<string | null>(null);
const reassign = ref<{ name: string; label: string } | null>(null);
const invoice = ref<string | null>(null);
const item = ref<string | null>(null);
const amount = ref<number | null>(null);
const reason = ref("");
const instalments = ref<{ date: Date | null; amount: number | null }[]>([]);

async function search(event: { query: string }) {
  const found = await findStudents(event.query).catch(() => []);
  suggestions.value = found.map((s) => ({ name: s.name, label: `${s.student_name} · ${s.name}` }));
}
watch(student, async (s) => {
  account.value = null;
  payment.value = null;
  invoice.value = null;
  if (s && typeof s === "object") account.value = await getStudentAccount(s.name).catch(() => null);
});
const askOptions = computed(() => [
  { value: "reversal", label: "Reverse a payment" },
  { value: "credit", label: "Credit against an invoice" },
  { value: "charge", label: "Charge a fee" },
  ...(data.value?.arrangements_allowed ? [{ value: "arrangement", label: "Payment arrangement" }] : []),
]);
const paymentOptions = computed(() =>
  (account.value?.payments ?? []).map((p) => ({ value: p.name, label: `${formatDate(p.posting_date)}: ${formatMoney(p.paid_amount)}, ${p.source.toLowerCase()}${p.reference_no ? ` (${p.reference_no})` : ""}` })),
);
const chosenPayment = computed(() => account.value?.payments.find((p) => p.name === payment.value) ?? null);
const reassignNeeded = computed(() => !!chosenPayment.value && (["Online", "Other"].includes(chosenPayment.value.source) || (chosenPayment.value.source === "Counter" && !!chosenPayment.value.cashed_up)));
const invoiceOptions = computed(() =>
  (account.value?.invoices ?? []).filter((i) => i.creditable > 0).map((i) => ({ value: i.name, label: `${i.name}, ${formatDate(i.posting_date)}: ${formatMoney(i.grand_total)} (up to ${formatMoney(i.creditable)} creditable)` })),
);
const arranged = computed(() => instalments.value.reduce((s, i) => s + (i.amount ?? 0), 0));
function startAsk() {
  kind.value = "reversal";
  student.value = null;
  reassign.value = null;
  item.value = null;
  amount.value = null;
  reason.value = "";
  instalments.value = [{ date: null, amount: null }];
  asking.value = true;
}
const askReady = computed(() => {
  if (!account.value || !reason.value.trim()) return false;
  if (kind.value === "reversal") return !!payment.value && (!reassignNeeded.value || !!reassign.value);
  if (kind.value === "credit") return !!invoice.value && (amount.value ?? 0) > 0;
  if (kind.value === "charge") return !!item.value && (amount.value ?? 0) > 0;
  return instalments.value.length > 0 && instalments.value.every((i) => i.date && (i.amount ?? 0) > 0);
});
async function ask() {
  if (!askReady.value || !account.value) return;
  const who = account.value.student;
  const call =
    kind.value === "reversal"
      ? () => requestReversal({ payment_entry: payment.value!, reason: reason.value, reassign_to: reassign.value?.name ?? null })
      : kind.value === "arrangement"
        ? () => requestArrangement({ student: who, reason: reason.value, instalments: instalments.value.map((i) => ({ due_date: toIsoDate(i.date as Date), amount: i.amount ?? 0 })) })
        : () =>
            requestAdjustment({
              student: who,
              kind: kind.value === "credit" ? "Credit" : "Charge",
              amount: amount.value ?? 0,
              reason: reason.value,
              invoice: kind.value === "credit" ? invoice.value : null,
              item: kind.value === "charge" ? item.value : null,
            });
  if (await run(call, "Sent to Finance to approve")) asking.value = false;
}
</script>

<template>
  <section class="page">
    <PageHeader title="Fee adjustments" subtitle="Payment reversals, credits and charges, and payment arrangements, approved by Finance">
      <template v-if="data?.can_request" #actions>
        <EcButton label="Ask for a correction" size="sm" @click="startAsk" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-model="tab" :tabs="tabs" label="Fee adjustments" />
      <EcPanel :title="tabs.find((t) => t.value === tab)?.label ?? ''" flush>
        <p v-if="!rows.length" class="empty">{{ tab === "decide" ? "No pending approvals." : "No records yet." }}</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Student</th><th>Correction</th><th>Asked</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.name">
              <td>{{ r.student_name }}<span class="sub">{{ r.student }}</span></td>
              <td class="what">{{ what(r) }}<span class="sub">{{ r.reason }}</span></td>
              <td>{{ r.requested_by_name }}<span v-if="r.requested_on" class="sub">{{ formatDate(r.requested_on) }}</span></td>
              <td>
                {{ state(r) }}
                <span v-if="r.decided_by_name" class="sub">by {{ r.decided_by_name }}</span>
                <span v-if="r.decision_note" class="sub">{{ r.decision_note }}</span>
              </td>
              <td class="act">
                <EcButton v-if="r.can_withdraw" label="Withdraw" size="sm" variant="ghost" @click="open(r, 'withdraw')" />
                <template v-if="r.can_decide">
                  <EcButton label="Decline" size="sm" variant="quiet-danger" @click="open(r, 'decline')" />
                  <EcButton label="Approve" size="sm" variant="primary" @click="open(r, 'approve')" />
                </template>
                <EcButton v-if="data.can_decide && r.kind_of === 'Payment Arrangement' && r.status === 'Approved'" label="End" size="sm" variant="ghost" @click="open(r, 'end')" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal :open="asking" title="Ask for a correction" description="Finance approves it; nothing changes until then" size="lg" @update:open="(v: boolean) => (asking = v)">
      <div class="form">
        <div class="two">
          <EcField label="Student" for="fix-student">
            <AutoComplete v-model="student" input-id="fix-student" :suggestions="suggestions" option-label="label" fluid @complete="search" />
          </EcField>
          <EcField label="Correction" for="fix-kind">
            <Select v-model="kind" input-id="fix-kind" :options="askOptions" option-label="label" option-value="value" fluid />
          </EcField>
        </div>
        <p v-if="account" class="say">{{ account.student_name }} owes {{ formatMoney(account.owing) }}.</p>

        <template v-if="account && kind === 'reversal'">
          <EcField label="Payment" for="fix-payment">
            <Select v-model="payment" input-id="fix-payment" :options="paymentOptions" option-label="label" option-value="value" fluid />
          </EcField>
          <EcField label="Belongs to" for="fix-reassign" :hint="reassignNeeded ? 'Needed: the money was received and stays recorded for someone' : 'Empty: a bank deposit goes back to the deposits to assign'">
            <AutoComplete v-model="reassign" input-id="fix-reassign" :suggestions="suggestions" option-label="label" fluid @complete="search" />
          </EcField>
        </template>

        <template v-if="account && kind === 'credit'">
          <EcField label="Invoice" for="fix-invoice">
            <Select v-model="invoice" input-id="fix-invoice" :options="invoiceOptions" option-label="label" option-value="value" fluid />
          </EcField>
          <EcField label="Amount to credit" for="fix-amount">
            <InputNumber v-model="amount" input-id="fix-amount" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
          </EcField>
        </template>

        <template v-if="account && kind === 'charge'">
          <div class="two">
            <EcField label="Fee" for="fix-item">
              <Select v-model="item" input-id="fix-item" :options="data?.fee_items ?? []" fluid />
            </EcField>
            <EcField label="Amount" for="fix-amount2">
              <InputNumber v-model="amount" input-id="fix-amount2" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
            </EcField>
          </div>
        </template>

        <template v-if="account && kind === 'arrangement'">
          <p class="say">Up to {{ data?.max_months }} months, adding up to no more than is owed. Arranged so far: {{ formatMoney(arranged) }}.</p>
          <div v-for="(i, n) in instalments" :key="n" class="line">
            <EcField label="Due" :for="`arr-date-${n}`">
              <DatePicker v-model="i.date" :input-id="`arr-date-${n}`" :min-date="today()" date-format="d M yy" fluid />
            </EcField>
            <EcField label="Amount" :for="`arr-amount-${n}`">
              <InputNumber v-model="i.amount" :input-id="`arr-amount-${n}`" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
            </EcField>
            <EcButton label="Remove" size="sm" variant="ghost" :disabled="instalments.length === 1" @click="instalments.splice(n, 1)" />
          </div>
          <div><EcButton label="Add an instalment" size="sm" variant="secondary" @click="instalments.push({ date: null, amount: null })" /></div>
        </template>

        <EcField label="Reason" for="fix-reason" hint="Finance and the auditor read this">
          <Textarea id="fix-reason" v-model="reason" rows="2" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="asking = false" />
        <EcButton label="Send to Finance" :loading="busy" :disabled="!askReady" @click="ask" />
      </template>
    </EcModal>

    <EcModal
      :open="!!acting"
      :title="acting ? `${TITLE[acting.act]}: ${acting.row.student_name}` : ''"
      :description="acting ? what(acting.row) : undefined"
      size="md"
      @update:open="(v: boolean) => !v && (acting = null)"
    >
      <p v-if="acting?.act === 'approve'" class="say">
        {{
          acting.row.kind_of === "Payment Reversal"
            ? "The payment is cancelled and, where named, recorded for the student it belongs to."
            : acting.row.kind_of === "Fee Adjustment"
              ? "The credit note or the charge is made on the student's fees at once."
              : "While the student keeps to it, registration and clearance allow for the debt it covers."
        }}
      </p>
      <EcField v-if="acting?.act !== 'withdraw'" :label="noteNeeded ? 'Reason' : 'Note (optional)'" for="fix-note">
        <Textarea id="fix-note" v-model="note" rows="2" auto-resize fluid />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="acting = null" />
        <EcButton
          :label="acting ? TITLE[acting.act] : 'Done'"
          :variant="acting?.act === 'approve' ? 'primary' : 'danger'"
          :loading="busy"
          :disabled="noteNeeded && !note.trim()"
          @click="act"
        />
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
.what {
  max-width: 26rem;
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
.two {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}
.line {
  display: grid;
  grid-template-columns: 12rem 1fr auto;
  gap: 0.5rem;
  align-items: end;
}
.say {
  margin: 0;
  font-size: 0.875rem;
}
</style>
