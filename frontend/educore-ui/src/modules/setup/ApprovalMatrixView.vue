<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import Message from "primevue/message";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type Approval, type ApprovalMatrix, getMatrix, resetApproval, saveApproval } from "./approvalMatrix";

/**
 * The approval matrix: which positions give each approval. The Registrar keeps the academic approvals and the
 * Bursar the finance and campus facilities ones; each sees the rest without changing them. The rules that keep approvals
 * honest are not set here: nobody approves their own request, and campus and faculty scope still apply.
 */
const toast = useToast();
const data = ref<ApprovalMatrix | null>(null);
const error = ref("");
const editing = ref<Approval | null>(null);
const chosen = ref<string[]>([]);
const saving = ref(false);

onMounted(async () => {
  try {
    data.value = await getMatrix();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

const areas = computed(() => {
  const out = new Map<string, Approval[]>();
  for (const a of data.value?.approvals ?? []) out.set(a.area, [...(out.get(a.area) ?? []), a]);
  return [...out.entries()];
});
const unheld = computed(() => (data.value?.unheld ?? []).map((key) => data.value?.approvals.find((a) => a.key === key)?.label ?? key));
const label = (role: string) => data.value?.positions.find((p) => p.role === role)?.label ?? role;
const choices = computed(() => (editing.value ? editing.value.eligible.map((role) => ({ role, label: label(role) })) : []));
const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

function edit(a: Approval) {
  editing.value = a;
  chosen.value = [...a.positions];
}

async function run(action: () => Promise<ApprovalMatrix>, done: string) {
  saving.value = true;
  try {
    data.value = await action();
    toast.add({ severity: "success", summary: done, life: 3000 });
    editing.value = null;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    saving.value = false;
  }
}
const save = () => editing.value && run(() => saveApproval(editing.value!.key, chosen.value), `${editing.value.label}: saved`);
const reset = () => editing.value && run(() => resetApproval(editing.value!.key), `${editing.value.label}: back to the default`);
</script>

<template>
  <div class="page">
    <PageHeader title="Approval matrix" subtitle="Which positions give each approval" />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="8" label="Loading" /></div>
    <template v-else>
      <Message v-if="unheld.length" severity="warn" :closable="false">
        No one holds {{ unheld.length === 1 ? "this approval" : "these approvals" }} any more, so only the system administrator could give
        {{ unheld.length === 1 ? "it" : "them" }}: {{ unheld.join(", ") }}. Choose who gives {{ unheld.length === 1 ? "it" : "them" }} below.
      </Message>
      <p class="ec-muted rules">
        Whoever holds an approval, nobody approves their own request, and campus and faculty scope still apply. ICT does not approve anything.
      </p>
      <EcPanel v-for="[area, rows] in areas" :key="area" :title="area" flush>
        <ul class="rows">
          <li v-for="a in rows" :key="a.key" class="row">
            <div class="what">
              <span class="name">{{ a.label }}</span>
              <span class="ec-muted">{{ a.description }}</span>
            </div>
            <div class="who">
              <span>{{ a.positions.map(label).join(", ") }}</span>
              <span v-if="!a.is_default" class="changed">Changed from the default</span>
            </div>
            <EcButton
              v-if="a.can_change"
              label="Change"
              variant="ghost"
              size="sm"
              :aria-label="`Change who gives ${a.label}`"
              @click="edit(a)"
            />
            <span v-else class="ec-muted keeper">Kept by the {{ a.kept_by.join(" or the ") }}</span>
          </li>
        </ul>
      </EcPanel>
    </template>
  </div>

  <EcModal
    :open="editing !== null"
    :title="editing?.label ?? ''"
    :description="editing?.description"
    size="md"
    @update:open="(v: boolean) => !v && (editing = null)"
  >
    <fieldset class="choices">
      <legend class="ec-muted">Positions that give this approval</legend>
      <label v-for="p in choices" :key="p.role" class="choice">
        <Checkbox v-model="chosen" :value="p.role" :input-id="`pos-${p.role}`" />
        <span>{{ p.label }}<span v-if="editing?.defaults.includes(p.role)" class="ec-muted"> · default</span></span>
      </label>
    </fieldset>
    <template #footer>
      <EcButton v-if="editing && !editing.is_default" label="Back to the default" variant="ghost" :loading="saving" @click="reset" />
      <EcButton label="Cancel" variant="ghost" @click="editing = null" />
      <EcButton label="Save" variant="primary" :loading="saving" :disabled="!chosen.length || (editing ? same(chosen, editing.positions) : true)" @click="save" />
    </template>
  </EcModal>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}

.rules {
  margin: 0;
  font-size: 0.875rem;
}

.rows {
  list-style: none;
  margin: 0;
  padding: 0;
}

.row {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr) auto;
  align-items: center;
  gap: 0.5rem 1.5rem;
  padding: 0.8rem 1rem;
  border-top: 1px solid var(--ec-border-soft);
}

.row:first-child {
  border-top: 0;
}

.what,
.who {
  display: grid;
  gap: 0.15rem;
  min-width: 0;
  font-size: 0.875rem;
}

.name {
  font-weight: 600;
}

.keeper {
  font-size: 0.75rem;
}

.changed {
  font-size: 0.75rem;
  color: var(--ec-warn);
}

.choices {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(14rem, 1fr));
  gap: 0.5rem 1rem;
  margin: 0;
  padding: 0;
  border: 0;
}

.choices legend {
  margin-bottom: 0.5rem;
  font-size: 0.875rem;
}

.choice {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.875rem;
}

@media (max-width: 720px) {
  .row {
    grid-template-columns: 1fr auto;
  }

  .who {
    grid-column: 1;
  }
}
</style>
