<script setup lang="ts">
import Tag from "primevue/tag";
import { formatMoney } from "@/core/format";
import PayOnline from "@/core/payments/PayOnline.vue";
import { payApplicationFee } from "@/core/payments/api";
import type { Fee } from "./api";

const props = defineProps<{ fee: Fee }>();
const start = () => payApplicationFee(props.fee.reference);
</script>

<template>
  <div class="fee-panel">
    <div class="fee-head">
      <strong>Application fee {{ formatMoney(fee.amount) }}</strong>
      <Tag
        :severity="fee.status === 'Unpaid' ? 'warn' : 'success'"
        :value="fee.status"
      />
    </div>
    <template v-if="fee.status === 'Unpaid'">
      <PayOnline v-if="fee.card_payments && fee.amount" :start="start" :amount="fee.amount" fixed />
      <p class="sub">{{ fee.card_payments ? "Or pay" : "Pay" }} by EFT or deposit, with your application number as the reference:</p>
      <dl class="bank">
        <div><dt>Reference</dt><dd class="reference">{{ fee.reference }}</dd></div>
        <div v-if="fee.bank.bank_name"><dt>Bank</dt><dd>{{ fee.bank.bank_name }}</dd></div>
        <div v-if="fee.bank.account_name"><dt>Account name</dt><dd>{{ fee.bank.account_name }}</dd></div>
        <div v-if="fee.bank.account_number"><dt>Account number</dt><dd>{{ fee.bank.account_number }}</dd></div>
        <div v-if="fee.bank.branch_code"><dt>Branch code</dt><dd>{{ fee.bank.branch_code }}</dd></div>
      </dl>
      <p class="sub">No proof of payment is needed: payments are matched from the bank statement within a few working days.</p>
    </template>
  </div>
</template>

<style scoped>
.fee-panel {
  display: grid;
  gap: 0.5rem;
}

.fee-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.sub {
  margin: 0;
  font-size: 0.85rem;
  color: var(--ec-muted);
}

.bank {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr));
  gap: 0.4rem 1rem;
  margin: 0;
  padding: 0.75rem;
  background: var(--ec-surface-muted);
  border-radius: 0.5rem;
}

.bank dt {
  font-size: 0.75rem;
  color: var(--ec-muted);
}

.bank dd {
  margin: 0;
  font-weight: 600;
}

/* never broken across lines: applicants copy it into their banking app */
.reference {
  font-family: ui-monospace, monospace;
  color: var(--color-brand-navy);
  white-space: nowrap;
}
</style>
