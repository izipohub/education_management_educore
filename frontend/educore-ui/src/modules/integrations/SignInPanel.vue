<script setup lang="ts">
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import { type SignInProvider, type SignInSettings, getSignIn, saveSignInProvider, saveSignInRules } from "./api";

/**
 * Signing in with the university's own accounts (educore.access.sign_in): Microsoft, Google or Keycloak. Only people
 * who already have an EduCore account sign in this way, within the university's email domains where listed; passwords
 * can be switched off once a provider is on (System Managers keep theirs).
 */
const toast = useToast();
const data = ref<SignInSettings | null>(null);
const error = ref("");
const busy = ref(false);
const domains = ref("");
const passwordsOff = ref(false);
const editing = ref<SignInProvider | null>(null);
const draft = ref({ enabled: false, client_id: "", client_secret: "", tenant: "", base_url: "" });

function take(d: SignInSettings) {
  data.value = d;
  domains.value = d.domains;
  passwordsOff.value = Boolean(d.password_sign_in_off);
}
onMounted(async () => {
  try {
    take(await getSignIn());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});
const anyOn = computed(() => Boolean(data.value?.providers.some((p) => p.enabled)));
const rulesChanged = computed(() => Boolean(data.value) && (domains.value !== data.value!.domains || passwordsOff.value !== Boolean(data.value!.password_sign_in_off)));

function fail(summary: string, e: unknown) {
  toast.add({ severity: "error", summary, detail: e instanceof Error ? e.message : String(e), life: 8000 });
}

function edit(p: SignInProvider) {
  editing.value = p;
  draft.value = { enabled: p.enabled || !p.client_id, client_id: p.client_id ?? "", client_secret: "", tenant: p.tenant ?? "", base_url: p.base_url ?? "" };
}

async function saveProvider() {
  const p = editing.value;
  if (!p) return;
  busy.value = true;
  try {
    await saveSignInProvider(p.provider, {
      enabled: draft.value.enabled ? 1 : 0,
      client_id: draft.value.client_id.trim(),
      ...(draft.value.client_secret ? { client_secret: draft.value.client_secret } : {}),
      ...(p.provider === "microsoft" ? { tenant: draft.value.tenant.trim() } : {}),
      ...(p.provider === "keycloak" ? { base_url: draft.value.base_url.trim() } : {}),
    });
    take(await getSignIn());
    editing.value = null;
    toast.add({ severity: "success", summary: "Saved", life: 2500 });
  } catch (e) {
    fail("Not saved", e);
  } finally {
    busy.value = false;
  }
}

async function saveRules() {
  busy.value = true;
  try {
    take(await saveSignInRules(domains.value, passwordsOff.value ? 1 : 0));
    toast.add({ severity: "success", summary: "Saved", life: 2500 });
  } catch (e) {
    fail("Not saved", e);
  } finally {
    busy.value = false;
  }
}

async function copy(text: string) {
  await navigator.clipboard?.writeText(text);
  toast.add({ severity: "success", summary: "Copied", life: 1500 });
}
</script>

<template>
  <EcPanel title="University sign-in" :note="anyOn ? 'On' : 'Passwords only'">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!data" shape="lines" :rows="4" label="Loading" />
    <template v-else>
      <p class="ec-muted lead">
        Students and staff sign in with the university's own accounts. Only people who already have an EduCore account
        get in; Moodle and other connected systems follow the same account.
      </p>
      <table class="ec-table">
        <tbody>
          <tr v-for="p in data.providers" :key="p.provider">
            <td>{{ p.provider === "keycloak" ? "Keycloak" : p.label }}</td>
            <td class="ec-muted small">{{ p.enabled ? "On" : p.client_id ? "Off" : "Not set up" }}</td>
            <td class="actions"><EcButton :label="p.client_id ? 'Change' : 'Set up'" variant="ghost" size="sm" @click="edit(p)" /></td>
          </tr>
        </tbody>
      </table>
      <SettingRow label="Email domains admitted" help="One per line; empty admits any existing EduCore account" for="si-domains">
        <Textarea id="si-domains" v-model="domains" rows="2" placeholder="example.edu" fluid auto-resize />
      </SettingRow>
      <SettingRow label="Passwords switched off" help="Everyone uses the university's sign-in; System Managers keep their password" for="si-off">
        <ToggleSwitch v-model="passwordsOff" input-id="si-off" :disabled="!anyOn" />
      </SettingRow>
    </template>
    <template #footer>
      <EcButton v-if="rulesChanged" label="Save" variant="primary" :loading="busy" @click="saveRules" />
    </template>
  </EcPanel>

  <EcModal :open="editing !== null" :title="editing ? `Sign in with ${editing.provider === 'keycloak' ? 'Keycloak' : editing.label}` : ''" size="md" @update:open="(v: boolean) => !v && (editing = null)">
    <div v-if="editing" class="form">
      <EcField label="Redirect address" note="Register this with the provider as the redirect (reply) URL" for="si-redirect">
        <div class="copy"><InputText id="si-redirect" :model-value="editing.redirect_uri" readonly fluid /><EcButton label="Copy" variant="ghost" @click="copy(editing?.redirect_uri ?? '')" /></div>
      </EcField>
      <EcField v-if="editing.provider === 'microsoft'" label="Directory (tenant)" note="The university's tenant ID or domain; empty admits any Microsoft work or school account" for="si-tenant">
        <InputText id="si-tenant" v-model="draft.tenant" placeholder="example.edu" fluid />
      </EcField>
      <EcField v-if="editing.provider === 'keycloak'" label="Realm address" for="si-base">
        <InputText id="si-base" v-model="draft.base_url" placeholder="https://id.example.edu/realms/university" fluid />
      </EcField>
      <EcField label="Client ID" for="si-client">
        <InputText id="si-client" v-model="draft.client_id" fluid />
      </EcField>
      <EcField label="Client secret" :note="editing?.has_secret ? 'Saved; type a new one to replace it' : ''" for="si-secret">
        <InputText id="si-secret" v-model="draft.client_secret" type="password" autocomplete="off" fluid />
      </EcField>
      <div class="check"><ToggleSwitch v-model="draft.enabled" input-id="si-on" /><label for="si-on">On</label></div>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editing = null" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!draft.client_id.trim()" @click="saveProvider" />
    </template>
  </EcModal>
</template>

<style scoped>
.lead {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
}
.small {
  font-size: 0.8125rem;
}
.actions {
  text-align: right;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.check {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
.copy {
  display: flex;
  gap: 0.5rem;
}
</style>
