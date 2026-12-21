<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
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
import { type AssistantSettings, getAssistant, saveAssistant, testAssistant } from "./api";

/** The AI assistant through Ollama: the university's own server, or Ollama Cloud with an API key */
const toast = useToast();
const saved = ref<AssistantSettings | null>(null);
const error = ref("");
const busy = ref(false);
const form = reactive({ enabled: false, base_url: "", modelName: "", api_key: "", timeout_seconds: 90, for_students: true, for_staff: true, include_own_record: false, processor_name: "" });

function take(d: AssistantSettings) {
  saved.value = d;
  Object.assign(form, {
    enabled: Boolean(d.enabled),
    base_url: d.base_url ?? "",
    modelName: d.model ?? "",
    api_key: "",
    timeout_seconds: d.timeout_seconds || 90,
    for_students: Boolean(d.for_students),
    for_staff: Boolean(d.for_staff),
    include_own_record: Boolean(d.include_own_record),
    processor_name: d.processor_name ?? "",
  });
}
onMounted(async () => {
  try {
    take(await getAssistant());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});
const changed = computed(() => {
  const d = saved.value;
  if (!d) return false;
  return (
    form.api_key !== "" ||
    form.enabled !== Boolean(d.enabled) ||
    form.base_url !== (d.base_url ?? "") ||
    form.modelName !== (d.model ?? "") ||
    form.timeout_seconds !== (d.timeout_seconds || 90) ||
    form.for_students !== Boolean(d.for_students) ||
    form.for_staff !== Boolean(d.for_staff) ||
    form.include_own_record !== Boolean(d.include_own_record) ||
    form.processor_name !== (d.processor_name ?? "")
  );
});
const cloud = computed(() => form.base_url.includes("ollama.com"));
const keyHelp = computed(() => (saved.value?.has_key ? "Saved; type a new one to replace it" : "From ollama.com, for Ollama Cloud"));

async function save() {
  busy.value = true;
  try {
    take(
      await saveAssistant({
        enabled: form.enabled ? 1 : 0,
        base_url: form.base_url,
        model: form.modelName,
        timeout_seconds: form.timeout_seconds,
        for_students: form.for_students ? 1 : 0,
        for_staff: form.for_staff ? 1 : 0,
        include_own_record: form.include_own_record ? 1 : 0,
        processor_name: form.processor_name,
        ...(form.api_key ? { api_key: form.api_key } : {}),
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
    const r = await testAssistant();
    if (r.ok) toast.add({ severity: "success", summary: "The model answered", detail: r.answer, life: 6000 });
    else toast.add({ severity: "error", summary: "No answer", detail: r.error, life: 8000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "No answer", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel title="AI assistant (Ollama)" :note="saved?.enabled ? 'On' : 'Off'">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!saved" shape="lines" :rows="4" label="Loading" />
    <template v-else>
      <p class="ec-muted lead">
        Applicants and students ask questions, answered from the university's published information and their own
        record only. Staff get draft replies to edit and send themselves. It suggests; people decide.
      </p>
      <SettingRow label="Assistant" for="ai-on">
        <ToggleSwitch v-model="form.enabled" input-id="ai-on" />
      </SettingRow>
      <SettingRow label="Ollama address" help="The university's own Ollama server, or Ollama Cloud (ollama.com)" for="ai-url">
        <InputText id="ai-url" v-model="form.base_url" placeholder="https://ollama.example.edu.na" fluid />
      </SettingRow>
      <SettingRow label="Model" help="As Ollama names it: llama3.1 (8b) on a server, gpt-oss (120b) on Ollama Cloud" for="ai-model">
        <InputText id="ai-model" v-model="form.modelName" fluid />
      </SettingRow>
      <SettingRow v-if="cloud || saved?.has_key" label="API key" :help="keyHelp" for="ai-key">
        <Password v-model="form.api_key" input-id="ai-key" :feedback="false" toggle-mask :placeholder="saved?.has_key ? '••••••••' : ''" fluid />
      </SettingRow>
      <SettingRow label="Answers applicants and students" for="ai-students">
        <ToggleSwitch v-model="form.for_students" input-id="ai-students" />
      </SettingRow>
      <SettingRow label="Answers may use the person's own record" help="Their application or studies, fees and holds are sent to the AI service with the question: personal data leaving the university" for="ai-own">
        <ToggleSwitch v-model="form.include_own_record" input-id="ai-own" />
      </SettingRow>
      <SettingRow label="Who runs the AI service" help="For the data protection register, and shown in the chat" for="ai-processor">
        <InputText id="ai-processor" v-model="form.processor_name" fluid />
      </SettingRow>
      <SettingRow label="Drafts replies for staff" for="ai-staff">
        <ToggleSwitch v-model="form.for_staff" input-id="ai-staff" />
      </SettingRow>
      <SettingRow label="Wait for an answer" help="A model on a small server may need longer" for="ai-wait">
        <InputNumber v-model="form.timeout_seconds" input-id="ai-wait" :min="10" :max="600" suffix=" s" fluid />
      </SettingRow>
    </template>
    <template #footer>
      <EcButton label="Test" variant="ghost" :loading="busy" :disabled="!saved?.base_url || !saved?.model || changed" @click="test" />
      <EcButton v-if="changed" label="Save" variant="primary" :loading="busy" @click="save" />
    </template>
  </EcPanel>
</template>

<style scoped>
.lead {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
}
</style>
