<script setup lang="ts">
import EcButton from "@/core/ui/EcButton.vue";

/** A panel whose data did not load says so, with Retry, instead of disappearing (a failed call is not "nothing") */
defineProps<{ what: string }>();
defineEmits<{ retry: [] }>();
</script>

<template>
  <div class="load-error" role="alert">
    <span>Could not load {{ what }}.</span>
    <EcButton label="Retry" size="sm" variant="ghost" @click="$emit('retry')" />
  </div>
</template>

<style scoped>
.load-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin: 0.75rem 0;
  padding: 0.6rem 0.9rem;
  border: 1px solid var(--ec-border-soft);
  border-radius: var(--ec-radius-sm);
  color: var(--ec-muted);
  font-size: 0.9rem;
}
</style>
