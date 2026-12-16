<script setup lang="ts">
import Avatar from "primevue/avatar";
import Checkbox from "primevue/checkbox";
import Message from "primevue/message";
import Password from "primevue/password";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useSession } from "@/core/auth/session";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import NotificationSettings from "./NotificationSettings.vue";
import MyContactDetails from "@/modules/student/MyContactDetails.vue";
import MyGuardians from "@/modules/student/MyGuardians.vue";
import { type Profile, changePassword, getProfile, removePhoto, setPhoto } from "./api";

/**
 * My profile, for everyone signed in: who they are in EduCore (positions, campuses, staff or student record),
 * their photo, their password, and what reaches them by email and push. Contact details are kept on My HR (staff) or by the registry (students).
 */
const toast = useToast();
const session = useSession();
const profile = ref<Profile | null>(null);
const error = ref("");
const busy = ref(false);
const picker = ref<HTMLInputElement | null>(null);

onMounted(async () => {
  try {
    profile.value = await getProfile();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

const initials = computed(() =>
  (profile.value?.full_name ?? "")
    .split(/\s+/)
    .filter((p) => /^\p{L}/u.test(p))
    .slice(0, 2)
    .map((p) => p[0])
    .join("")
    .toUpperCase(),
);
const dateTime = (v: string | null) => (v ? `${formatDate(v)} ${v.split(" ")[1]?.slice(0, 5) ?? ""}`.trim() : "");

async function act(work: () => Promise<Profile>, done: string) {
  busy.value = true;
  try {
    profile.value = await work();
    await session.load(); // the top bar's photo
    toast.add({ severity: "success", summary: done, life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
function pick(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (file) act(() => setPhoto(file), "Photo changed");
  (event.target as HTMLInputElement).value = "";
}

// --- password ---------------------------------------------------------------------------------------------
const current = ref("");
const next = ref("");
const again = ref("");
const elsewhere = ref(true);
const mismatch = computed(() => Boolean(again.value) && next.value !== again.value);
const ready = computed(() => current.value && next.value.length >= 8 && next.value === again.value);
async function savePassword() {
  busy.value = true;
  try {
    await changePassword(current.value, next.value, elsewhere.value);
    current.value = next.value = again.value = "";
    toast.add({ severity: "success", summary: "Password changed", life: 3000 });
    profile.value = await getProfile();
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="My profile" subtitle="Your account, photo, password and notifications" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!profile" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcPanel title="Account">
        <div class="identity">
          <Avatar :label="initials" :image="profile.user_image || undefined" shape="circle" class="photo" />
          <div class="photo-actions">
            <p class="name">{{ profile.full_name }}</p>
            <p class="ec-muted">{{ profile.email }}</p>
            <div class="buttons">
              <EcButton :label="profile.user_image ? 'Change photo' : 'Add a photo'" variant="ghost" size="sm" :loading="busy" @click="picker?.click()" />
              <EcButton v-if="profile.user_image" label="Remove photo" variant="ghost" size="sm" :disabled="busy" @click="act(removePhoto, 'Photo removed')" />
              <input ref="picker" type="file" accept=".jpg,.jpeg,.png" class="hidden" aria-label="Photo" @change="pick" />
            </div>
            <p class="ec-muted hint">JPG or PNG, at most 2 MB. Shown beside your name in EduCore.</p>
          </div>
        </div>
        <dl class="facts">
          <div v-if="profile.positions.length"><dt>Positions</dt><dd>{{ profile.positions.join(", ") }}</dd></div>
          <div v-if="profile.employee"><dt>Staff number</dt><dd>{{ profile.employee.name }}<template v-if="profile.employee.designation"> · {{ profile.employee.designation }}</template></dd></div>
          <div v-if="profile.student"><dt>Student number</dt><dd>{{ profile.student.name }}</dd></div>
          <div v-if="!profile.student"><dt>Campuses</dt><dd>{{ profile.campuses.length ? profile.campuses.join(", ") : "The whole university" }}</dd></div>
          <div v-if="profile.units.length"><dt>Faculty or department</dt><dd>{{ profile.units.map((u) => u.replace(/ - [A-Z]+$/, "")).join(", ") }}</dd></div>
          <div v-if="profile.last_login"><dt>Last signed in</dt><dd>{{ dateTime(profile.last_login) }}</dd></div>
        </dl>
        <p class="ec-muted hint">
          <template v-if="profile.employee">Your contact and bank details are on <RouterLink to="/my-hr">My HR</RouterLink>.</template>
          <template v-else-if="profile.student">Your contact details and next of kin are below.</template>
        </p>
      </EcPanel>

      <MyContactDetails v-if="profile.student" />
      <MyGuardians v-if="profile.student" />

      <EcPanel title="Password" :note="profile.last_password_reset ? `Last changed ${formatDate(profile.last_password_reset)}` : undefined">
        <form class="password" @submit.prevent="ready && savePassword()">
          <EcField label="Current password" for="pw-current">
            <Password v-model="current" input-id="pw-current" :feedback="false" toggle-mask autocomplete="current-password" fluid />
          </EcField>
          <EcField label="New password" for="pw-new" hint="At least 8 characters; avoid names and common words">
            <Password v-model="next" input-id="pw-new" toggle-mask autocomplete="new-password" fluid />
          </EcField>
          <EcField label="New password again" for="pw-again" :error="mismatch ? 'The two new passwords differ' : undefined">
            <Password v-model="again" input-id="pw-again" :feedback="false" toggle-mask autocomplete="new-password" fluid />
          </EcField>
          <label class="check"><Checkbox v-model="elsewhere" binary input-id="pw-elsewhere" /> Sign out on my other devices</label>
          <div>
            <EcButton label="Change password" variant="primary" size="sm" type="submit" :disabled="!ready" :loading="busy" />
          </div>
        </form>
      </EcPanel>

      <NotificationSettings />
    </template>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
  max-width: 48rem;
}

.identity {
  display: flex;
  gap: 1.25rem;
  align-items: center;
  margin-bottom: 1rem;
}

.photo {
  width: 5.5rem;
  height: 5.5rem;
  flex: none;
  font-size: 1.75rem;
}

.photo-actions p {
  margin: 0;
}

.name {
  font-size: 1.125rem;
  font-weight: 600;
}

.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin: 0.5rem 0 0.25rem;
}

.hidden {
  display: none;
}

.hint {
  margin: 0.25rem 0 0;
  font-size: 0.8125rem;
}

.hint a {
  color: var(--ec-accent);
  text-decoration: underline;
}

.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
  gap: 0.75rem 1.5rem;
  margin: 0 0 0.75rem;
}

.facts dt {
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.facts dd {
  margin: 0.1rem 0 0;
}

.password {
  display: grid;
  gap: 0.85rem;
  max-width: 24rem;
}

.check {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  font-size: 0.875rem;
}
</style>
