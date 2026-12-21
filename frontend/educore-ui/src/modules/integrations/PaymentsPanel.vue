<script setup lang="ts">
import { moneyCode } from "@/core/format";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Password from "primevue/password";
import Select from "primevue/select";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import { type PaymentSettings, getPayments, savePayments, testPayments } from "./api";

/** Paying online through DPO: the university's DPO account, and where Finance books the payments */
const toast = useToast();
const data = ref<PaymentSettings | null>(null);
const error = ref("");
const busy = ref(false);
const form = reactive({ enabled: false, test_mode: true, company_token: "", service_type: "", currency: moneyCode(), time_limit_hours: 5, bank_account: "" });

function take(d: PaymentSettings) {
  data.value = d;
  Object.assign(form, {
    enabled: Boolean(d.enabled),
    test_mode: Boolean(d.test_mode),
    company_token: "",
    service_type: d.service_type ?? "",
    currency: d.currency || moneyCode(),
    time_limit_hours: d.time_limit_hours || 5,
    bank_account: d.bank_account ?? "",
  });
}
onMounted(async () => {
  try {
    take(await getPayments());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

const changed = computed(() => {
  const d = data.value;
  if (!d) return false;
  return (
    form.company_token !== "" ||
    form.enabled !== Boolean(d.enabled) ||
    form.test_mode !== Boolean(d.test_mode) ||
    form.service_type !== (d.service_type ?? "") ||
    form.currency !== (d.currency || moneyCode()) ||
    form.time_limit_hours !== (d.time_limit_hours || 5) ||
    form.bank_account !== (d.bank_account ?? "")
  );
});

async function save() {
  busy.value = true;
  try {
    take(
      await savePayments({
        enabled: form.enabled ? 1 : 0,
        test_mode: form.test_mode ? 1 : 0,
        service_type: form.service_type.trim(),
        currency: form.currency.trim(),
        time_limit_hours: form.time_limit_hours,
        bank_account: form.bank_account || null,
        ...(form.company_token ? { company_token: form.company_token } : {}),
      }),
    );
    toast.add({ severity: "success", summary: "Saved", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}

async function test() {
  busy.value = true;
  try {
    const r = await testPayments(form.company_token || undefined, form.test_mode);
    if (r.ok) toast.add({ severity: "success", summary: "DPO answered", detail: `${r.code}: ${r.answer ?? ""}`, life: 8000 });
    else toast.add({ severity: "error", summary: "Could not reach DPO", detail: r.error, life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel title="Paying online (DPO)" :note="data?.enabled ? (data.test_mode ? 'On, test environment' : 'On') : 'Off'">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!data" shape="lines" :rows="4" label="Loading" />
    <template v-else>
      <p class="ec-muted lead">
        Students pay towards their fees and applicants their application fee by card or instant EFT on DPO's page. A
        payment is booked once DPO confirms it.
      </p>
      <SettingRow label="Paying online" help="Shown to students and applicants" for="dpo-on">
        <ToggleSwitch v-model="form.enabled" input-id="dpo-on" />
      </SettingRow>
      <SettingRow label="DPO test environment" help="No money moves; switch off once DPO approves the live account" for="dpo-test">
        <ToggleSwitch v-model="form.test_mode" input-id="dpo-test" />
      </SettingRow>
      <Message v-if="form.enabled && form.test_mode" severity="warn" :closable="false">
        Students and applicants can pay online, but in test mode no money moves: their payments are marked Test and never
        added to their accounts. Switch test mode off before telling people to pay online.
      </Message>
      <SettingRow label="Company token" :help="data.has_token ? 'Saved; type a new one to replace it' : 'From DPO, with the university\'s merchant account'" for="dpo-token">
        <Password v-model="form.company_token" input-id="dpo-token" :feedback="false" toggle-mask :placeholder="data.has_token ? '••••••••' : ''" fluid />
      </SettingRow>
      <SettingRow label="Service type" help="The number DPO set up for the university's payments" for="dpo-service">
        <InputText id="dpo-service" v-model="form.service_type" fluid />
      </SettingRow>
      <SettingRow label="Booked to" help="Finance's ERPNext bank account for DPO, until DPO settles into the university's bank" for="dpo-bank">
        <Select v-model="form.bank_account" input-id="dpo-bank" :options="data.bank_accounts" placeholder="Choose the account" fluid />
      </SettingRow>
      <SettingRow label="Currency and hours to pay" for="dpo-currency">
        <div class="pair">
          <InputText id="dpo-currency" v-model="form.currency" aria-label="Currency" fluid />
          <InputNumber v-model="form.time_limit_hours" :min="1" :max="72" aria-label="Hours to pay" suffix=" h" fluid />
        </div>
      </SettingRow>
    </template>
    <template #footer>
      <EcButton label="Test connection" variant="ghost" :loading="busy" :disabled="!data || (!data.has_token && !form.company_token)" @click="test" />
      <EcButton v-if="changed" label="Save" variant="primary" :loading="busy" @click="save" />
    </template>
  </EcPanel>
</template>

<style scoped>
.lead {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.5rem;
}
</style>
