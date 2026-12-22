<script setup lang="ts">
import { nextTick, onMounted, watch } from "vue";

/** A form field: label above, the control, then a hint or the error (never both). The hint or the error is tied to
 * the control (aria-describedby), so a screen reader reads it when the field takes focus. */
const props = defineProps<{ label: string; for?: string; hint?: string; error?: string; labelId?: string }>();
const noteId = () => (props.for ? `${props.for}-note` : undefined);
function describe() {
  if (!props.for || typeof document === "undefined") return;
  const control = document.getElementById(props.for);
  if (!control) return;
  if (props.error || props.hint) control.setAttribute("aria-describedby", noteId()!);
  else if (control.getAttribute("aria-describedby") === noteId()) control.removeAttribute("aria-describedby");
  if (props.error) control.setAttribute("aria-invalid", "true");
  else control.removeAttribute("aria-invalid");
}
onMounted(describe);
watch(() => [props.hint, props.error, props.for], () => void nextTick(describe));
</script>

<template>
  <div class="ec-field" :class="{ invalid: error }">
    <label :id="labelId" :for="$props.for" class="label">{{ label }}</label>
    <slot />
    <small v-if="error" :id="noteId()" class="error" role="alert">{{ error }}</small>
    <small v-else-if="hint" :id="noteId()" class="hint">{{ hint }}</small>
  </div>
</template>

<style scoped>
.ec-field {
  display: grid;
  gap: 0.35rem;
  min-width: 0;
}

.label {
  font-size: 0.8125rem;
  font-weight: 500;
  color: var(--ec-text);
}

.hint {
  font-size: 0.75rem;
  color: var(--ec-muted);
}

.error {
  font-size: 0.75rem;
  color: var(--ec-danger);
}
</style>
