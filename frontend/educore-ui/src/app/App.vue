<script setup lang="ts">
import InputText from "primevue/inputtext";
import Password from "primevue/password";
import Toast from "primevue/toast";
import { ref, watch } from "vue";
import { connection } from "@/core/api/connection";
import { useSession } from "@/core/auth/session";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";

/** The shell: the page, or a Retry screen when EduCore cannot be reached at start, and a "Sign in again" dialog over
 * the page when the session ended while the person worked (what they typed stays on the page). */
const session = useSession();
const email = ref("");
const password = ref("");
const error = ref("");
const busy = ref(false);
watch(
  () => connection.sessionEnded,
  (ended) => {
    if (ended) {
      email.value = session.me?.user ?? "";
      password.value = "";
      error.value = "";
    }
  },
);
async function signInAgain() {
  busy.value = true;
  error.value = "";
  try {
    await session.login(email.value.trim(), password.value);
    connection.sessionEnded = false;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}
const retry = () => window.location.reload();
</script>

<template>
  <Toast position="top-right" />
  <main v-if="connection.unreachable" class="unreachable" role="alert">
    <h1>EduCore cannot be reached</h1>
    <p>The server did not answer. Check your connection, then try again.</p>
    <EcButton label="Try again" variant="primary" @click="retry" />
  </main>
  <RouterView v-else />
  <EcModal :open="connection.sessionEnded" title="Sign in again" description="Your session has ended. Sign in again to carry on: what you typed is still on the page." :closable="false">
    <form class="again" @submit.prevent="signInAgain">
      <EcField label="Email" for="again-email">
        <InputText id="again-email" v-model="email" autocomplete="username" fluid />
      </EcField>
      <EcField label="Password" for="again-password">
        <Password v-model="password" input-id="again-password" :feedback="false" toggle-mask autocomplete="current-password" fluid />
      </EcField>
      <p v-if="error" class="error">{{ error }}</p>
    </form>
    <template #footer>
      <EcButton label="Sign in" variant="primary" :loading="busy" :disabled="!email.trim() || !password" @click="signInAgain" />
    </template>
  </EcModal>
</template>

<style scoped>
.unreachable {
  display: grid;
  justify-items: start;
  gap: 0.75rem;
  max-width: 28rem;
  margin: 15vh auto 0;
  padding: 0 1.5rem;
}
.unreachable h1 {
  margin: 0;
  font-size: 1.4rem;
}
.unreachable p {
  margin: 0;
  color: var(--ec-muted);
}
.again {
  display: grid;
  gap: 0.75rem;
}
.error {
  margin: 0;
  color: var(--ec-danger, #b42318);
  font-size: 0.9rem;
}
</style>
