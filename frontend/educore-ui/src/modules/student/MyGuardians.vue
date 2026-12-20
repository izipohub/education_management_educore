<script setup lang="ts">
import LoadError from "@/core/ui/LoadError.vue";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcButton from "@/core/ui/EcButton.vue";
import { type MyGuardian, type MyGuardians, getMyGuardians, inviteGuardian, shareWithGuardian } from "./api";

/** An adult student decides which guardians see their results, attendance and fees; under 18 their guardians see them */
const toast = useToast();
const data = ref<MyGuardians | null>(null);
const saving = ref<string | null>(null);

const failed = ref(false);
async function load() {
  failed.value = false;
  data.value = await getMyGuardians().catch(() => {
    failed.value = true;
    return null;
  });
}
onMounted(load);

async function toggle(g: MyGuardian, share: boolean) {
  saving.value = g.guardian;
  try {
    data.value = await shareWithGuardian(g.guardian, share);
    toast.add({ severity: "success", summary: share ? `Shared with ${g.name}` : `No longer shared with ${g.name}`, life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not changed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = null;
  }
}

async function invite(g: MyGuardian) {
  saving.value = g.guardian;
  try {
    data.value = await inviteGuardian(g.guardian);
    toast.add({ severity: "success", summary: `${g.name} is invited`, detail: "They get an email to set their password.", life: 5000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not invited", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = null;
  }
}
</script>

<template>
  <LoadError v-if="failed" what="who sees your records" @retry="load" />
  <EcPanel v-if="data && data.guardians.length" title="Who sees your records">
    <p class="ec-muted intro">
      <template v-if="data.minor">You are under 18, so your guardians can see your results, attendance and fees. From 18 you choose.</template>
      <template v-else>Your results, attendance and fees are yours. Your guardians see them only if you share them. They stay your next of kin either way.</template>
    </p>
    <ul class="list">
      <li v-for="g in data.guardians" :key="g.guardian">
        <div>
          <span class="who">{{ g.name }}</span>
          <span class="sub">{{ g.relation === "Others" ? "Next of kin" : g.relation }}<template v-if="!g.has_login"> · no EduCore sign-in yet</template></span>
        </div>
        <EcButton v-if="g.sees && !g.has_login" variant="ghost" size="sm" :loading="saving === g.guardian" @click="invite(g)">Invite to sign in</EcButton>
        <label class="share">
          <span class="ec-muted">{{ g.sees ? "Can see" : "Cannot see" }}</span>
          <ToggleSwitch
            :model-value="g.shares"
            :disabled="data.minor || saving === g.guardian"
            :aria-label="`Share my records with ${g.name}`"
            @update:model-value="(v: boolean) => toggle(g, v)"
          />
        </label>
      </li>
    </ul>
  </EcPanel>
</template>

<style scoped>
.intro {
  margin: 0 0 0.75rem;
  font-size: 0.8125rem;
}
.list {
  display: grid;
  gap: 0.75rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
.list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
.who {
  display: block;
  font-weight: 600;
}
.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.75rem;
}
.share {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.8125rem;
}
</style>
