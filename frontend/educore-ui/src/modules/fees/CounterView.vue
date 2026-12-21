<script setup lang="ts">
import AutoComplete from "primevue/autocomplete";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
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
  type CashUp,
  type CounterOverview,
  type FoundStudent,
  type Method,
  findCounterStudents,
  getCounter,
  receiptUrl,
  returnCashUp,
  signOffCashUp,
  submitCashUp,
  takePayment,
} from "./api";

/**
 * The fees counter (educore.finance.counter): the cashier takes a payment and prints its numbered receipt, and cashes
 * up at the end of the day; the holder of the "Cash-ups" approval signs each cash-up off or returns it.
 */
type Tab = "today" | "cash-ups";
const route = useRoute();
const toast = useToast();
const data = ref<CounterOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("today");

async function load(next?: CounterOverview) {
  try {
    data.value = next ?? (await getCounter());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(async () => {
  await load();
  if (route.query.tab === "cash-ups" || (data.value && !data.value.is_cashier)) tab.value = "cash-ups";
});

const tabs = computed(() => {
  const d = data.value;
  const out: { value: Tab; label: string; count?: number }[] = [];
  if (d?.is_cashier) out.push({ value: "today", label: "Today" });
  if (d?.can_sign) out.push({ value: "cash-ups", label: "Cash-ups", count: d.cash_ups.filter((c) => c.can_sign).length });
  return out;
});
const today = computed(() => data.value?.today ?? null);
const cashedUp = computed(() => !!today.value?.cash_up && today.value.cash_up.status !== "Returned");

async function run<T>(action: () => Promise<T>, done: string): Promise<T | null> {
  busy.value = true;
  try {
    const out = await action();
    toast.add({ severity: "success", summary: done, life: 3000 });
    return out;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return null;
  } finally {
    busy.value = false;
  }
}

// --- taking a payment ---------------------------------------------------------------------------------------------
const paying = ref(false);
const chosen = ref<(FoundStudent & { label: string }) | null>(null);
const suggestions = ref<(FoundStudent & { label: string })[]>([]);
const method = ref<Method>("Cash");
const amount = ref<number | null>(null);
const reference = ref("");
const lastReceipt = ref<string | null>(null);
async function search(event: { query: string }) {
  const found = await findCounterStudents(event.query).catch(() => []);
  suggestions.value = found.map((s) => ({ ...s, label: `${s.student_name} · ${s.name}` }));
}
function startPayment() {
  chosen.value = null;
  method.value = "Cash";
  amount.value = null;
  reference.value = "";
  paying.value = true;
}
const payReady = computed(() => !!chosen.value && (amount.value ?? 0) > 0 && (method.value === "Cash" || reference.value.trim().length > 0));
async function pay() {
  if (!payReady.value || !chosen.value) return;
  const who = chosen.value.student_name;
  const out = await run(
    () => takePayment({ student: chosen.value!.name, method: method.value, amount: amount.value ?? 0, reference: reference.value || null }),
    `${formatMoney(amount.value)} received from ${who}`,
  );
  if (out) {
    lastReceipt.value = out.receipt;
    await load(out);
    paying.value = false;
  }
}

// --- cashing up ---------------------------------------------------------------------------------------------------
const counting = ref(false);
const counted = ref({ cash: 0 as number | null, card: 0 as number | null, cheque: 0 as number | null, note: "" });
function startCount() {
  counted.value = { cash: null, card: null, cheque: null, note: today.value?.cash_up?.note ?? "" };
  counting.value = true;
}
const expectedTotal = computed(() => Object.values(today.value?.expected ?? {}).reduce((a, b) => a + b, 0));
const countedTotal = computed(() => (counted.value.cash ?? 0) + (counted.value.card ?? 0) + (counted.value.cheque ?? 0));
async function countUp() {
  const out = await run(
    () =>
      submitCashUp({
        counted_cash: counted.value.cash ?? 0,
        counted_card: counted.value.card ?? 0,
        counted_cheque: counted.value.cheque ?? 0,
        note: counted.value.note || null,
      }),
    "Cash-up submitted",
  );
  if (out) {
    await load(out);
    counting.value = false;
  }
}

// --- signing off --------------------------------------------------------------------------------------------------
const deciding = ref<{ cashUp: CashUp; act: "sign" | "return" } | null>(null);
const note = ref("");
function open(cashUp: CashUp, act: "sign" | "return") {
  note.value = "";
  deciding.value = { cashUp, act };
}
async function decide() {
  if (!deciding.value) return;
  const { cashUp, act } = deciding.value;
  if (act === "return" && !note.value.trim()) return;
  const out = await run(
    () => (act === "sign" ? signOffCashUp(cashUp.name, note.value || undefined) : returnCashUp(cashUp.name, note.value)),
    act === "sign" ? "Cash-up signed off" : "Cash-up returned to the cashier",
  );
  if (out) {
    await load(out);
    deciding.value = null;
  }
}
const time = (value: string) => value.slice(11, 16);
const methodLabel = (m: Method) => ({ Cash: "Cash", Card: "Card", Cheque: "Cheque" })[m];
</script>

<template>
  <section class="page">
    <PageHeader title="Cashier" subtitle="Payments taken in person, each with a numbered receipt, and the day's cash-up">
      <template v-if="data?.is_cashier" #actions>
        <EcButton label="Take a payment" size="sm" :disabled="cashedUp" @click="startPayment" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Counter" />

      <template v-if="tab === 'today' && today">
        <Message v-if="lastReceipt" severity="success" :closable="true" @close="lastReceipt = null">
          Receipt {{ lastReceipt }} issued.
          <a class="pdf" :href="receiptUrl(lastReceipt)" target="_blank" rel="noopener">Print the receipt</a>
        </Message>
        <Message v-if="today.cash_up?.status === 'Returned'" severity="warn" :closable="false">
          Finance returned today's cash-up: {{ today.cash_up.decision_note }}. Count again and submit it.
        </Message>

        <EcPanel title="Today's receipts" :note="`${today.receipts.length} receipts, ${formatMoney(expectedTotal)}`" flush>
          <p v-if="!today.receipts.length" class="empty">No payments taken today yet.</p>
          <table v-else class="ec-table">
            <thead>
              <tr><th>Receipt</th><th>Student</th><th>Paid by</th><th class="num">Amount</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="r in today.receipts" :key="r.name" :class="{ void: r.status === 'Reversed' }">
                <td>{{ r.name }}<span class="sub">{{ time(r.received_on) }}</span></td>
                <td>{{ r.student_name }}<span class="sub">{{ r.student }}</span></td>
                <td>{{ methodLabel(r.method) }}<span v-if="r.reference" class="sub">{{ r.reference }}</span></td>
                <td class="num">{{ formatMoney(r.amount) }}<span v-if="r.status === 'Reversed'" class="sub">reversed</span></td>
                <td class="act"><a class="pdf" :href="receiptUrl(r.name)" target="_blank" rel="noopener">Receipt</a></td>
              </tr>
            </tbody>
          </table>
          <template #footer>
            <div class="foot">
              <span v-if="today.cash_up && today.cash_up.status !== 'Returned'">
                Cashed up: {{ today.cash_up.status === "Signed off" ? "signed off by Finance" : "waiting for Finance to sign it off" }}{{
                  today.cash_up.variance ? `, ${formatMoney(today.cash_up.variance)} out` : ", no difference"
                }}
              </span>
              <span v-else>When the day is done, count the cash, the card machine's total and any cheques.</span>
              <EcButton v-if="!cashedUp && today.receipts.length" label="Cash up" size="sm" variant="secondary" @click="startCount" />
            </div>
          </template>
        </EcPanel>
      </template>

      <EcPanel v-if="tab === 'cash-ups'" title="Cash-ups" note="Signed off by Finance; nobody signs off their own" flush>
        <p v-if="!data.cash_ups.length" class="empty">No cash-ups yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Cashier</th><th>Day</th><th class="num">Receipted</th><th class="num">Counted</th><th class="num">Difference</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="c in data.cash_ups" :key="c.name">
              <td>{{ c.cashier_name }}<span class="sub">{{ c.receipts }} receipts</span></td>
              <td>{{ formatDate(c.date) }}</td>
              <td class="num">{{ formatMoney(c.expected_cash + c.expected_card + c.expected_cheque) }}</td>
              <td class="num">{{ formatMoney(c.counted_cash + c.counted_card + c.counted_cheque) }}</td>
              <td class="num" :class="{ out: c.variance }">{{ formatMoney(c.variance) }}<span v-if="c.note" class="sub">{{ c.note }}</span></td>
              <td>{{ c.status }}<span v-if="c.decision_note" class="sub">{{ c.decision_note }}</span></td>
              <td class="act">
                <template v-if="c.can_sign">
                  <EcButton label="Return" size="sm" variant="quiet-danger" @click="open(c, 'return')" />
                  <EcButton label="Sign off" size="sm" variant="primary" @click="open(c, 'sign')" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal :open="paying" title="Take a payment" description="Booked to the student's fees at once, against what they owe longest" size="md" @update:open="(v: boolean) => (paying = v)">
      <div class="form">
        <EcField label="Student" for="pay-student">
          <AutoComplete v-model="chosen" input-id="pay-student" :suggestions="suggestions" option-label="label" fluid @complete="search" />
        </EcField>
        <p v-if="chosen" class="say">{{ chosen.owing > 0 ? `Owes ${formatMoney(chosen.owing)}` : "Owes nothing: the payment is kept as credit" }}</p>
        <div class="two">
          <EcField label="Paid by" for="pay-method">
            <Select v-model="method" input-id="pay-method" :options="data?.methods ?? ['Cash']" fluid />
          </EcField>
          <EcField label="Amount" for="pay-amount">
            <InputNumber v-model="amount" input-id="pay-amount" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
          </EcField>
        </div>
        <EcField v-if="method !== 'Cash'" :label="method === 'Card' ? 'Card slip number' : 'Cheque number'" for="pay-ref">
          <InputText id="pay-ref" v-model="reference" fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="paying = false" />
        <EcButton label="Receipt the payment" :loading="busy" :disabled="!payReady" @click="pay" />
      </template>
    </EcModal>

    <EcModal :open="counting" title="Cash up" :description="`Receipted today: ${formatMoney(expectedTotal)}. Enter what you counted.`" size="md" @update:open="(v: boolean) => (counting = v)">
      <div class="form">
        <EcField label="Cash counted" for="cu-cash" :hint="`Receipted ${formatMoney(today?.expected.Cash)}`">
          <InputNumber v-model="counted.cash" input-id="cu-cash" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
        </EcField>
        <EcField v-if="data?.methods.includes('Card')" label="Card machine total" for="cu-card" :hint="`Receipted ${formatMoney(today?.expected.Card)}`">
          <InputNumber v-model="counted.card" input-id="cu-card" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
        </EcField>
        <EcField v-if="data?.methods.includes('Cheque')" label="Cheques counted" for="cu-cheque" :hint="`Receipted ${formatMoney(today?.expected.Cheque)}`">
          <InputNumber v-model="counted.cheque" input-id="cu-cheque" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" fluid />
        </EcField>
        <p class="say" :class="{ out: countedTotal !== expectedTotal }">
          {{ countedTotal === expectedTotal ? "The count matches." : `The count is ${formatMoney(countedTotal - expectedTotal)} out.` }}
        </p>
        <EcField label="Explanation" for="cu-note" hint="Needed when the count is out by more than the university allows">
          <Textarea id="cu-note" v-model="counted.note" rows="2" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="counting = false" />
        <EcButton label="Submit the cash-up" :loading="busy" @click="countUp" />
      </template>
    </EcModal>

    <EcModal
      :open="!!deciding"
      :title="deciding ? `${deciding.act === 'sign' ? 'Sign off' : 'Return'}: ${deciding.cashUp.cashier_name}, ${formatDate(deciding.cashUp.date)}` : ''"
      :description="deciding ? (deciding.cashUp.variance ? `${formatMoney(deciding.cashUp.variance)} out. ${deciding.cashUp.note ?? ''}` : 'No difference') : undefined"
      size="md"
      @update:open="(v: boolean) => !v && (deciding = null)"
    >
      <EcField :label="deciding?.act === 'return' ? 'Why it goes back' : 'Note (optional)'" for="cu-decision">
        <Textarea id="cu-decision" v-model="note" rows="2" auto-resize fluid />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
        <EcButton
          :label="deciding?.act === 'sign' ? 'Sign off' : 'Return'"
          :variant="deciding?.act === 'sign' ? 'primary' : 'danger'"
          :loading="busy"
          :disabled="deciding?.act === 'return' && !note.trim()"
          @click="decide"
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
.void td {
  color: var(--ec-muted);
  text-decoration: line-through;
}
.out {
  color: var(--ec-danger, #b91c1c);
}
.act {
  text-align: right;
  white-space: nowrap;
}
.act :deep(button + button) {
  margin-left: 0.4rem;
}
.pdf {
  font-size: 0.8125rem;
}
.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  font-size: 0.875rem;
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
.say {
  margin: 0;
  font-size: 0.875rem;
}
</style>
