<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import { type RuleSection, getRules, saveRules } from "./rules";

/** The university's own rules, each section changed by the office that owns it; the Registrar keeps them all */
const toast = useToast();
const sections = ref<RuleSection[] | null>(null);
const error = ref("");
const saving = ref<string | null>(null);

onMounted(async () => {
  try {
    sections.value = (await getRules()).sections;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

async function save(section: RuleSection) {
  saving.value = section.section;
  try {
    const values = Object.fromEntries(section.fields.map((f) => [f.fieldname, f.value]));
    sections.value = (await saveRules(values)).sections;
    toast.add({ severity: "success", summary: `${section.label} saved`, life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = null;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Institutional rules" subtitle="How EduCore works at this university, each part set by the office it belongs to" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!sections" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcPanel v-for="s in sections" :key="s.section" :title="s.label" :note="`Set by ${s.owners.join(', ')}`">
        <SettingRow v-for="f in s.fields" :key="f.fieldname" :label="f.label" :help="f.description ?? undefined" :for="f.fieldname">
          <ToggleSwitch v-if="f.fieldtype === 'Check'" :input-id="f.fieldname" v-model="f.value as boolean" :disabled="!s.can_change" />
          <InputNumber v-else-if="['Int', 'Float', 'Currency', 'Percent'].includes(f.fieldtype)" :input-id="f.fieldname" v-model="f.value as number" :min="0" :disabled="!s.can_change" />
          <Select v-else-if="f.options" :input-id="f.fieldname" v-model="f.value as string" :options="f.options" :disabled="!s.can_change" />
          <InputText v-else :id="f.fieldname" v-model="f.value as string" :disabled="!s.can_change" />
        </SettingRow>
        <template v-if="s.can_change" #footer>
          <EcButton label="Save" variant="primary" size="sm" :loading="saving === s.section" @click="save(s)" />
        </template>
      </EcPanel>
    </template>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
</style>
