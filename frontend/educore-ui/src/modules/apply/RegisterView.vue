<script setup lang="ts">
import EcButton from "@/core/ui/EcButton.vue";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Password from "primevue/password";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { useSession } from "@/core/auth/session";
import { useBranding } from "@/core/branding";
import { register, startRegistration } from "./api";

const router = useRouter();
const session = useSession();
const { branding } = useBranding();

const firstName = ref("");
const lastName = ref("");
const email = ref("");
const code = ref("");
const password = ref("");
const confirm = ref("");
const busy = ref(false);
const error = ref("");
// step one sends a code to the email address; step two takes the code and the password
const step = ref<"details" | "finish">("details");
const codeSent = ref(false);
const minutes = ref(30);

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const mismatch = computed(() => Boolean(confirm.value) && confirm.value !== password.value);
const detailsReady = computed(
  () => firstName.value.trim() && lastName.value.trim() && EMAIL.test(email.value.trim()) && !busy.value,
);
const ready = computed(
  () =>
    detailsReady.value &&
    (!codeSent.value || /^\d{6}$/.test(code.value.trim())) &&
    password.value.length >= 8 &&
    password.value === confirm.value,
);

async function sendCode() {
  if (!detailsReady.value) return;
  busy.value = true;
  error.value = "";
  try {
    const sent = await startRegistration({
      first_name: firstName.value.trim(),
      last_name: lastName.value.trim(),
      email: email.value.trim(),
    });
    codeSent.value = sent.code_sent;
    minutes.value = sent.minutes ?? 30;
    code.value = "";
    step.value = "finish";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}

function changeDetails() {
  step.value = "details";
  error.value = "";
}

async function createAccount() {
  if (!ready.value) return;
  busy.value = true;
  error.value = "";
  try {
    const { email: login } = await register({
      first_name: firstName.value.trim(),
      last_name: lastName.value.trim(),
      email: email.value.trim(),
      password: password.value,
      code: codeSent.value ? code.value.trim() : undefined,
    });
    await session.login(login, password.value);
    await router.replace({ name: "application" });
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <main class="register">
    <section class="card" aria-labelledby="register-title">
      <img :src="branding.logo" :alt="branding.institution_name" class="logo" />
      <h1 id="register-title">Create your applicant account</h1>
      <p class="sub">Use an email address you check: the university writes to you there.</p>

      <form v-if="step === 'details'" novalidate @submit.prevent="sendCode">
        <div class="row">
          <div class="field">
            <label for="first-name">First name</label>
            <InputText id="first-name" v-model="firstName" autocomplete="given-name" fluid />
          </div>
          <div class="field">
            <label for="last-name">Last name</label>
            <InputText id="last-name" v-model="lastName" autocomplete="family-name" fluid />
          </div>
        </div>
        <div class="field">
          <label for="email">Email</label>
          <InputText id="email" v-model="email" type="email" autocomplete="email" fluid />
          <small class="sub">We send a code to this address to confirm it is yours.</small>
        </div>

        <Message v-if="error" severity="error" :closable="false" role="alert">{{ error }}</Message>
        <Button type="submit" label="Continue" :loading="busy" :disabled="!detailsReady" fluid class="submit" />
      </form>

      <form v-else novalidate @submit.prevent="createAccount">
        <p v-if="codeSent" class="sent">
          We sent a 6-digit code to <strong>{{ email.trim() }}</strong>. It works for {{ minutes }} minutes.
          <Button label="Change details" link size="small" class="inline" @click="changeDetails" />
        </p>
        <div v-if="codeSent" class="field">
          <label for="code">Code from the email</label>
          <InputText id="code" v-model="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" fluid />
          <small class="sub">No email? Check your spam folder, or go back and send it again.</small>
        </div>
        <div class="field">
          <label for="password">Password</label>
          <Password v-model="password" input-id="password" toggle-mask fluid autocomplete="new-password" />
          <small class="sub">At least 8 characters; a longer passphrase is safer.</small>
        </div>
        <div class="field">
          <label for="confirm">Confirm password</label>
          <Password v-model="confirm" input-id="confirm" :feedback="false" toggle-mask fluid autocomplete="new-password" :invalid="mismatch" />
          <small v-if="mismatch" class="error-text">The passwords are not the same.</small>
        </div>

        <Message v-if="error" severity="error" :closable="false" role="alert">{{ error }}</Message>
        <EcButton variant="primary" type="submit" label="Create account" :loading="busy" :disabled="!ready" block class="submit" />
      </form>
      <p class="sub footer">Already have an account? <RouterLink to="/login">Sign in</RouterLink></p>
    </section>
  </main>
</template>

<style scoped>
.register {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2rem 16px;
}

.card {
  width: min(32rem, 100%);
  padding: 2rem;
  background: var(--ec-surface);
  border: 1px solid var(--ec-border);
  border-radius: 1rem;
}

.logo {
  height: 34px;
}

h1 {
  margin: 1.25rem 0 0.25rem;
  font-size: 1.4rem;
}

.sub {
  margin: 0;
  font-size: 0.85rem;
  color: var(--ec-muted);
}

form {
  display: grid;
  gap: 0.9rem;
  margin-top: 1.25rem;
}

.row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.9rem;
}

.field {
  display: grid;
  gap: 0.35rem;
}

label {
  font-size: 0.875rem;
}

.sent {
  margin: 0;
  font-size: 0.875rem;
}

.inline {
  padding: 0 0.25rem;
}

.error-text {
  color: var(--ec-danger);
}

.submit {
  margin-top: 0.5rem;
}

.footer {
  margin-top: 1.25rem;
}

@media (max-width: 480px) {
  .row {
    grid-template-columns: 1fr;
  }
}
</style>
