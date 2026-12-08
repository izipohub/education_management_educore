<script setup lang="ts">
import Message from "primevue/message";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { formatMoney } from "@/core/format";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type PaymentResult, RESULT, paymentResult } from "./api";

/**
 * Back from DPO's page. EduCore asks DPO what happened (the address DPO sends people back to proves nothing), and
 * asks again for a minute while DPO is still finishing.
 */
const route = useRoute();
const result = ref<PaymentResult | null>(null);
const error = ref("");
let timer = 0;
let tries = 0;

async function load() {
  const ref = String(route.query.ref || route.query.CompanyRef || "");
  if (!ref) {
    error.value = "This page needs a payment reference.";
    return;
  }
  try {
    result.value = await paymentResult(ref);
    if (result.value.status === "Started" && ++tries < 6) timer = window.setTimeout(load, 10000);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
onBeforeUnmount(() => window.clearTimeout(timer));
const said = computed(() => (result.value ? RESULT[result.value.status] : null));
</script>

<template>
  <section class="page">
    <PageHeader title="Payment" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!result || !said" class="card"><EcSkeleton shape="lines" :rows="3" label="Asking DPO" /></div>
    <EcPanel v-else :title="said.title">
      <Message :severity="said.severity" :closable="false">{{ said.text }}</Message>
      <dl class="facts">
        <div><dt>For</dt><dd>{{ result.purpose }}</dd></div>
        <div><dt>Amount</dt><dd>{{ formatMoney(result.amount) }}</dd></div>
        <div><dt>Reference</dt><dd>{{ result.name }}</dd></div>
      </dl>
      <RouterLink :to="result.back" class="back">{{ result.purpose === "Application fee" ? "Back to my application" : "Back to my fees" }}</RouterLink>
    </EcPanel>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
  max-width: 40rem;
}

.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.5rem 1rem;
  margin: 1rem 0;
}

.facts dt {
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.facts dd {
  margin: 0.1rem 0 0;
}

.back {
  color: var(--ec-accent);
  text-decoration: underline;
}
</style>
