<script setup lang="ts">
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Password from "primevue/password";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, reactive, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import { type TextSettings, getTexts, saveTexts, testText } from "./api";

/** Formal notices also by text, through the university's Twilio account */
const toast = useToast();
const data = ref<TextSettings | null>(null);
const error = ref("");
const busy = ref(false);
const form = reactive({ enabled: false, account_sid: "", auth_token: "", sender: "", country_code: "264" });
const testNumber = ref("");

function take(d: TextSettings) {
  data.value = d;
  Object.assign(form, { enabled: Boolean(d.enabled), account_sid: d.account_sid ?? "", auth_token: "", sender: d.sender ?? "", country_code: d.country_code || "264" });
}
onMounted(async () => {
  try {
    take(await getTexts());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});
const changed = computed(() => {
  const d = data.value;
  if (!d) return false;
  return (
    form.auth_token !== "" ||
    form.enabled !== Boolean(d.enabled) ||
    form.account_sid !== (d.account_sid ?? "") ||
    form.sender !== (d.sender ?? "") ||
    form.country_code !== (d.country_code || "264")
  );
});

async function save() {
  busy.value = true;
  try {
    take(
      await saveTexts({
        enabled: form.enabled ? 1 : 0,
        account_sid: form.account_sid,
        sender: form.sender,
        country_code: form.country_code,
        ...(form.auth_token ? { auth_token: form.auth_token } : {}),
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
    const r = await testText(testNumber.value);
    toast.add({ severity: "success", summary: `Sent to ${r.to}`, detail: "It should arrive within a minute", life: 6000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not sent", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel title="Texts (Twilio)" :note="data?.enabled ? 'On' : 'Off'">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!data" shape="lines" :rows="4" label="Loading" />
    <template v-else>
      <p class="ec-muted lead">
        Formal notices (offers, results, leave decisions, discipline, leave about to lapse) also go by text to the
        person's mobile: a short line saying what it is about and where to read it in EduCore. Each text is charged by
        Twilio.
      </p>
      <SettingRow label="Texts" for="sms-on">
        <ToggleSwitch v-model="form.enabled" input-id="sms-on" />
      </SettingRow>
      <SettingRow label="Account SID" help="From the Twilio console" for="sms-sid">
        <InputText id="sms-sid" v-model="form.account_sid" placeholder="AC…" fluid />
      </SettingRow>
      <SettingRow label="Auth token" :help="data.has_token ? 'Saved; type a new one to replace it' : 'From the Twilio console'" for="sms-token">
        <Password v-model="form.auth_token" input-id="sms-token" :feedback="false" toggle-mask :placeholder="data.has_token ? '••••••••' : ''" fluid />
      </SettingRow>
      <SettingRow label="Sent from" help="The Twilio number (+264…) or a Messaging Service SID (MG…)" for="sms-from">
        <InputText id="sms-from" v-model="form.sender" fluid />
      </SettingRow>
      <SettingRow label="Country code" help="Added to numbers written without it, such as 081 123 4567" for="sms-country">
        <InputText id="sms-country" v-model="form.country_code" fluid />
      </SettingRow>
      <SettingRow v-if="data.has_token && !changed" label="Send a test" for="sms-test">
        <div class="test">
          <InputText id="sms-test" v-model="testNumber" placeholder="081 123 4567" aria-label="Test number" fluid />
          <EcButton label="Send" variant="ghost" size="sm" :loading="busy" :disabled="!testNumber" @click="test" />
        </div>
      </SettingRow>
    </template>
    <template #footer>
      <EcButton v-if="changed" label="Save" variant="primary" :loading="busy" @click="save" />
    </template>
  </EcPanel>
</template>

<style scoped>
.lead {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
}

.test {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
</style>
