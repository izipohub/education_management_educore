<script setup lang="ts">
import { moneySymbol } from "@/core/format";
import InputNumber from "primevue/inputnumber";
import { useToast } from "primevue/usetoast";
import { ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import type { Started } from "./api";

/**
 * "Pay online": the amount (when the person may choose it), then off to DPO's page. A fixed amount (the
 * application fee) shows only the button.
 */
const props = defineProps<{ start: (amount: number) => Promise<Started>; amount: number; fixed?: boolean }>();
const toast = useToast();
const value = ref<number | null>(props.amount > 0 ? props.amount : null);
const busy = ref(false);

async function pay() {
  if (!value.value) return;
  busy.value = true;
  try {
    const started = await props.start(value.value);
    window.location.assign(started.url);
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 8000 });
    busy.value = false;
  }
}
</script>

<template>
  <form class="pay-online" @submit.prevent="pay">
    <label v-if="!fixed" class="amount">
      <span>Amount</span>
      <InputNumber v-model="value" :prefix="`${moneySymbol()} `" :min-fraction-digits="2" :max-fraction-digits="2" :min="0" input-id="pay-amount" aria-label="Amount to pay" />
    </label>
    <EcButton label="Pay online" variant="primary" size="sm" type="submit" :loading="busy" :disabled="!value" />
    <p class="sub">By card or instant EFT on DPO's secure page; you come back here after.</p>
  </form>
</template>

<style scoped>
.pay-online {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.5rem 0.75rem;
}

.amount {
  display: grid;
  gap: 0.2rem;
  font-size: 0.8125rem;
}

.amount :deep(input) {
  width: 10rem;
}

.sub {
  flex-basis: 100%;
  margin: 0;
  font-size: 0.8125rem;
  color: var(--ec-muted);
}
</style>
