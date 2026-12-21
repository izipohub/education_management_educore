<script setup lang="ts">
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate, formatMoney, fromIsoDate, moneySymbol, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type Budget,
  type Disposal,
  type PurchaseRequest,
  type Purchasing,
  type RequestItem,
  decideDisposal,
  decideRequest,
  getBudget,
  getPurchasing,
  quotesFor,
  sendRequest,
  totalOf,
  withdrawRequest,
} from "./api";

/**
 * Purchase requests: each member of staff's own (sent to their budget holder, then Procurement buys), the requests
 * waiting for this person's decision as budget holder or Bursar, and the asset disposals the Bursar approves.
 */
type Tab = "mine" | "decide" | "disposals";
const toast = useToast();
const route = useRoute();
const data = ref<Purchasing | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>((route.query.tab as Tab) || "mine");

async function load() {
  try {
    data.value = await getPurchasing();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(
  () => route.query.tab,
  (t) => t && (tab.value = t as Tab),
);
async function run(action: () => Promise<Purchasing>, done: string) {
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
  { value: "mine" as Tab, label: "My requests" },
  ...(data.value?.decides ? [{ value: "decide" as Tab, label: "To approve", count: data.value.to_decide.length }] : []),
  ...(data.value?.decides_disposals ? [{ value: "disposals" as Tab, label: "Asset disposals", count: data.value.disposals.length }] : []),
]);
const unitName = (name: string) => data.value?.units.find((u) => u.name === name)?.department_name ?? name.replace(/ - [A-Z]+$/, "");
const lines = (r: PurchaseRequest) => r.items.map((i) => `${i.qty} × ${i.description}`).join("; ");
function step(r: PurchaseRequest): string {
  if (r.status === "With budget holder") return `With ${r.budget_holder_name ?? "the budget holder"}`;
  if (r.status === "Approved") return "With Procurement to buy";
  if (r.status === "Ordered") return r.orders.map((o) => `${o.supplier}, ${formatMoney(o.total)}`).join("; ");
  if (r.status === "Returned") return r.bursar_note ?? r.budget_holder_note ?? "";
  if (r.status === "Not approved") return r.bursar_note ?? r.budget_holder_note ?? "";
  if (r.status === "Closed") return r.closed_note ?? "";
  return "";
}

// --- a request: new, or a returned one changed --------------------------------------------------------
const editing = ref<{ name?: string } | null>(null);
const form = reactive<{ department: string | null; campus: string | null; purpose: string; needed_by: Date | null; items: RequestItem[] }>({
  department: null,
  campus: null,
  purpose: "",
  needed_by: null,
  items: [],
});
const budget = ref<Budget | null>(null);
const blank = (): RequestItem => ({ description: "", qty: 1, uom: "", rate: 0 });
function openNew() {
  Object.assign(form, { department: data.value?.my_unit ?? null, campus: data.value?.my_campus ?? null, purpose: "", needed_by: null, items: [blank()] });
  editing.value = {};
}
function openChange(r: PurchaseRequest) {
  Object.assign(form, {
    department: r.department,
    campus: r.campus,
    purpose: r.purpose,
    needed_by: r.needed_by ? fromIsoDate(r.needed_by) : null,
    items: r.items.map((i) => ({ ...i })),
  });
  editing.value = { name: r.name };
}
watch(
  () => form.department,
  async (unit) => {
    budget.value = null;
    if (unit) budget.value = await getBudget(unit).catch(() => null);
  },
);
const total = computed(() => totalOf(form.items));
const over = computed(() => Boolean(budget.value && (!budget.value.set || total.value > budget.value.left)));
const route_ = computed(() => {
  if (!data.value || !total.value) return "";
  const steps = ["your line manager (budget holder)"];
  if (over.value || total.value > data.value.limits.bursar_over) steps.push("the Bursar");
  return `Goes to ${steps.join(", then ")}; ${quotesFor(total.value, data.value.limits).toLowerCase()} needed to buy.`;
});
const canSend = computed(() => Boolean(form.department && form.purpose.trim() && form.items.some((i) => i.description.trim() && i.qty > 0) && total.value > 0));
async function send() {
  const name = editing.value?.name;
  const values = {
    department: form.department!,
    campus: form.campus,
    purpose: form.purpose.trim(),
    needed_by: form.needed_by ? toIsoDate(form.needed_by) : null,
    items: form.items.filter((i) => i.description.trim()),
  };
  if (await run(() => sendRequest(values, name), "Sent to your budget holder")) editing.value = null;
}

// --- viewing one ----------------------------------------------------------------------------------------
const viewing = ref<PurchaseRequest | null>(null);
async function withdraw(r: PurchaseRequest) {
  if (await run(() => withdrawRequest(r.name), "Request withdrawn")) viewing.value = null;
}

// --- deciding -------------------------------------------------------------------------------------------
type Action = "approve" | "return" | "reject";
const deciding = ref<{ request: PurchaseRequest; action: Action } | null>(null);
const note = ref("");
const ACTIONS: Record<Action, { label: string; help: (r: PurchaseRequest) => string }> = {
  approve: {
    label: "Approve",
    help: (r) =>
      r.over_budget && r.status === "With budget holder"
        ? "This is over the unit's budget: say why it should go ahead. The Bursar approves it too."
        : r.needs_bursar && r.status === "With budget holder"
          ? "Over the Bursar's limit: the Bursar approves it too. A note is optional."
          : "It goes to Procurement to buy. A note is optional.",
  },
  return: { label: "Return", help: () => "The requester changes it and sends it again. Say what to change." },
  reject: { label: "Not approved", help: () => "Say why: the requester reads it." },
};
function decide(request: PurchaseRequest, action: Action) {
  deciding.value = { request, action };
  note.value = "";
}
const noteNeeded = computed(() => {
  const d = deciding.value;
  return Boolean(d && (d.action !== "approve" || (d.request.over_budget && d.request.status === "With budget holder")));
});
async function confirm() {
  const d = deciding.value;
  if (d && (await run(() => decideRequest(d.request.name, d.action, note.value.trim()), "Decision recorded"))) deciding.value = null;
}

// --- asset disposals ------------------------------------------------------------------------------------
const disposing = ref<{ disposal: Disposal; approve: boolean } | null>(null);
async function confirmDisposal() {
  const d = disposing.value;
  if (d && (await run(() => decideDisposal(d.disposal.name, d.approve, note.value.trim()), "Decision recorded"))) disposing.value = null;
}
</script>

<template>
  <section class="page">
    <PageHeader title="Purchase requests" subtitle="Ask to buy for your unit; Procurement buys once it is approved">
      <template v-if="data?.can_request" #actions>
        <EcButton label="New request" variant="primary" @click="openNew" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Purchase requests" />

      <EcPanel v-if="tab === 'mine'" title="My requests" flush>
        <p v-if="!data.mine.length" class="empty ec-muted">
          {{ data.can_request ? "No requests yet. A new request goes to your line manager, who holds your unit's budget." : "Purchase requests are made by staff with a staff record." }}
        </p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Request</th><th>Unit</th><th class="num">Estimate</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in data.mine" :key="r.name">
              <td>{{ r.purpose }}<span class="sub">{{ lines(r) }}</span></td>
              <td>{{ unitName(r.department) }}</td>
              <td class="num">{{ formatMoney(r.total) }}</td>
              <td><StatusTag kind="purchase" :value="r.status" /><span class="sub">{{ step(r) }}</span></td>
              <td class="act">
                <EcButton v-if="r.can_change" label="Change and send" variant="primary" size="sm" @click="openChange(r)" />
                <EcButton label="Open" variant="ghost" size="sm" @click="viewing = r" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'decide'" title="For approval" note="As budget holder for your staff, or as Bursar over the limit or the budget" flush>
        <p v-if="!data.to_decide.length" class="empty ec-muted">No pending items.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Request</th><th>Unit</th><th class="num">Estimate</th><th>Budget</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="r in data.to_decide" :key="r.name">
              <td>
                <button type="button" class="linkish" @click="viewing = r">{{ r.purpose }}</button>
                <span class="sub">{{ r.employee_name }} · {{ lines(r) }}</span>
              </td>
              <td>{{ unitName(r.department) }}</td>
              <td class="num">{{ formatMoney(r.total) }}</td>
              <td>
                <StatusTag v-if="r.over_budget" kind="purchase" value="Over budget" />
                <span class="sub">{{ formatMoney(r.budget_left) }} left of {{ formatMoney(r.budget) }}</span>
                <span v-if="r.budget_holder_note && r.status === 'With Bursar'" class="sub">{{ r.budget_holder_name }}: {{ r.budget_holder_note }}</span>
              </td>
              <td class="act">
                <EcButton label="Not approved" variant="ghost" size="sm" @click="decide(r, 'reject')" />
                <EcButton label="Return" variant="ghost" size="sm" @click="decide(r, 'return')" />
                <EcButton label="Approve" variant="primary" size="sm" @click="decide(r, 'approve')" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'disposals'" title="Asset disposals" note="Write-off, sale or donation; Finance disposes of the asset once approved" flush>
        <p v-if="!data.disposals.length" class="empty ec-muted">No pending items.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Asset</th><th>Disposal</th><th>Reason</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="d in data.disposals" :key="d.name">
              <td>{{ d.asset_name }}<span class="sub">{{ d.asset }}</span></td>
              <td>
                {{ d.method }}
                <span v-if="d.recipient" class="sub">{{ d.recipient }}<template v-if="d.proceeds"> · {{ formatMoney(d.proceeds) }}</template></span>
              </td>
              <td>{{ d.reason }}<span class="sub">{{ d.requested_by_name }}, {{ formatDate(d.requested_on.slice(0, 10)) }}</span></td>
              <td class="act">
                <EcButton label="Not approved" variant="ghost" size="sm" @click="(disposing = { disposal: d, approve: false }), (note = '')" />
                <EcButton label="Approve" variant="primary" size="sm" @click="(disposing = { disposal: d, approve: true }), (note = '')" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>
  </section>

  <!-- a new request, or a returned one -->
  <EcModal
    :open="editing !== null"
    :title="editing?.name ? 'Change and send again' : 'New purchase request'"
    description="Your line manager approves it as budget holder; Procurement then gets the quotations and buys."
    size="lg"
    @update:open="(v: boolean) => !v && (editing = null)"
  >
    <div class="grid">
      <EcField label="Unit whose budget pays" for="pr-unit">
        <Select v-model="form.department" input-id="pr-unit" :options="data?.units ?? []" option-label="department_name" option-value="name" filter fluid />
      </EcField>
      <EcField label="Campus" for="pr-campus">
        <Select v-model="form.campus" input-id="pr-campus" :options="data?.campuses ?? []" show-clear fluid />
      </EcField>
    </div>
    <p v-if="budget" class="budget" :class="{ over }">
      <template v-if="budget.set">{{ unitName(form.department!) }}: {{ formatMoney(budget.left) }} left of {{ formatMoney(budget.amount) }} for {{ budget.label ?? budget.year }}.</template>
      <template v-else>{{ unitName(form.department!) }} has no budget for {{ budget.label ?? budget.year }}: the Bursar approves.</template>
    </p>
    <EcField label="What it is for" for="pr-purpose">
      <Textarea id="pr-purpose" v-model="form.purpose" rows="2" auto-resize fluid />
    </EcField>
    <EcField label="Needed by" for="pr-needed" hint="Optional">
      <DatePicker v-model="form.needed_by" input-id="pr-needed" date-format="dd-mm-yy" :min-date="new Date()" show-icon show-clear fluid />
    </EcField>
    <table class="ec-table lines">
      <thead>
        <tr><th>What</th><th class="qty">Quantity</th><th class="uom">Unit</th><th class="rate">Price each (estimate)</th><th></th></tr>
      </thead>
      <tbody>
        <tr v-for="(item, i) in form.items" :key="i">
          <td><InputText v-model="item.description" :aria-label="`Item ${i + 1}`" fluid /></td>
          <td><InputNumber v-model="item.qty" :min="0" :max-fraction-digits="2" :aria-label="`Item ${i + 1} quantity`" fluid /></td>
          <td><InputText v-model="item.uom" placeholder="Each" :aria-label="`Item ${i + 1} unit`" fluid /></td>
          <td><InputNumber v-model="item.rate" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" :aria-label="`Item ${i + 1} price`" fluid /></td>
          <td class="act"><EcButton v-if="form.items.length > 1" label="Remove" variant="ghost" size="sm" @click="form.items.splice(i, 1)" /></td>
        </tr>
      </tbody>
    </table>
    <div class="total">
      <EcButton label="Add an item" variant="ghost" size="sm" @click="form.items.push(blank())" />
      <strong>Estimated total {{ formatMoney(total) }}</strong>
    </div>
    <p v-if="route_" class="ec-muted hint">{{ route_ }}</p>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editing = null" />
      <EcButton label="Send" variant="primary" :disabled="!canSend" :loading="busy" @click="send" />
    </template>
  </EcModal>

  <!-- one request -->
  <EcModal :open="viewing !== null" :title="viewing?.purpose ?? ''" :description="viewing ? `${viewing.name} · ${unitName(viewing.department)}` : ''" size="lg" @update:open="(v: boolean) => !v && (viewing = null)">
    <template v-if="viewing">
      <p><StatusTag kind="purchase" :value="viewing.status" /> <span class="ec-muted">{{ step(viewing) }}</span></p>
      <table class="ec-table">
        <thead>
          <tr><th>What</th><th class="num">Quantity</th><th class="num">Each</th><th class="num">Amount</th></tr>
        </thead>
        <tbody>
          <tr v-for="(i, n) in viewing.items" :key="n">
            <td>{{ i.description }}</td>
            <td class="num">{{ i.qty }} {{ i.uom }}</td>
            <td class="num">{{ formatMoney(i.rate) }}</td>
            <td class="num">{{ formatMoney(i.amount) }}</td>
          </tr>
          <tr>
            <td colspan="3"><strong>Estimated total</strong></td>
            <td class="num"><strong>{{ formatMoney(viewing.total) }}</strong></td>
          </tr>
        </tbody>
      </table>
      <dl class="facts">
        <dt>Requested by</dt>
        <dd>{{ viewing.employee_name }}<template v-if="viewing.sent_on">, {{ formatDate(viewing.sent_on.slice(0, 10)) }}</template></dd>
        <template v-if="viewing.needed_by"><dt>Needed by</dt><dd>{{ formatDate(viewing.needed_by) }}</dd></template>
        <dt>Budget {{ viewing.budget_year }}</dt>
        <dd>{{ formatMoney(viewing.budget_left) }} left of {{ formatMoney(viewing.budget) }} when sent<template v-if="viewing.over_budget">, over budget</template></dd>
        <template v-if="viewing.quotes_needed"><dt>To buy</dt><dd>{{ viewing.quotes_needed }}</dd></template>
        <template v-if="viewing.budget_holder_on">
          <dt>Budget holder</dt>
          <dd>{{ viewing.budget_holder_name }}, {{ formatDate(viewing.budget_holder_on.slice(0, 10)) }}<template v-if="viewing.budget_holder_note">: {{ viewing.budget_holder_note }}</template></dd>
        </template>
        <template v-if="viewing.bursar_on">
          <dt>Bursar</dt>
          <dd>{{ viewing.bursar_name }}, {{ formatDate(viewing.bursar_on.slice(0, 10)) }}<template v-if="viewing.bursar_note">: {{ viewing.bursar_note }}</template></dd>
        </template>
        <template v-for="(o, n) in viewing.orders" :key="n">
          <dt>Ordered</dt>
          <dd>{{ o.supplier }}, {{ formatMoney(o.total) }}, {{ formatDate(o.date) }} · {{ Math.round(o.received) }}% received</dd>
        </template>
      </dl>
    </template>
    <template #footer>
      <EcButton v-if="viewing?.can_withdraw" label="Withdraw" variant="danger" :loading="busy" @click="withdraw(viewing!)" />
      <EcButton label="Close" variant="ghost" @click="viewing = null" />
    </template>
  </EcModal>

  <EcModal
    :open="deciding !== null"
    :title="deciding ? `${ACTIONS[deciding.action].label}: ${deciding.request.purpose}` : ''"
    :description="deciding ? ACTIONS[deciding.action].help(deciding.request) : ''"
    @update:open="(v: boolean) => !v && (deciding = null)"
  >
    <EcField :label="noteNeeded ? 'Why' : 'Note'" for="pr-note">
      <Textarea id="pr-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
      <EcButton
        :label="deciding ? ACTIONS[deciding.action].label : ''"
        :variant="deciding?.action === 'approve' ? 'primary' : 'danger'"
        :disabled="noteNeeded && !note.trim()"
        :loading="busy"
        @click="confirm"
      />
    </template>
  </EcModal>

  <EcModal
    :open="disposing !== null"
    :title="disposing ? `${disposing.approve ? 'Approve' : 'Do not approve'}: ${disposing.disposal.method.toLowerCase()} of ${disposing.disposal.asset_name}` : ''"
    :description="disposing?.approve ? 'Finance then disposes of it in the back office. A note is optional.' : 'Say why: the person who asked reads it.'"
    @update:open="(v: boolean) => !v && (disposing = null)"
  >
    <EcField :label="disposing?.approve ? 'Note' : 'Why'" for="ad-note">
      <Textarea id="ad-note" v-model="note" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="disposing = null" />
      <EcButton
        :label="disposing?.approve ? 'Approve' : 'Not approved'"
        :variant="disposing?.approve ? 'primary' : 'danger'"
        :disabled="!disposing?.approve && !note.trim()"
        :loading="busy"
        @click="confirmDisposal"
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

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.budget {
  margin: 0;
  font-size: 0.875rem;
  color: var(--ec-muted);
}

.budget.over {
  color: var(--ec-danger, #b42318);
}

.lines .qty {
  width: 7rem;
}

.lines .uom {
  width: 6rem;
}

.lines .rate {
  width: 11rem;
}

.total {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 0.5rem;
}

.hint {
  margin: 0.5rem 0 0;
  font-size: 0.8125rem;
}

.facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0.35rem 1rem;
  margin: 1rem 0 0;
  font-size: 0.875rem;
}

.facts dt {
  color: var(--ec-muted);
}

.facts dd {
  margin: 0;
}

.linkish {
  padding: 0;
  border: 0;
  background: none;
  color: var(--ec-primary, inherit);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
</style>
