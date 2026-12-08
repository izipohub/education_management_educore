<script setup lang="ts">
/**
 * The top of a home page: the day, the greeting, who and where the person is, and their main actions.
 * A tinted card in the university's colours; the actions and any picker go in the #actions slot.
 */
defineProps<{ eyebrow?: string; title: string; chips?: string[]; note?: string }>();
</script>

<template>
  <header class="welcome">
    <div class="text">
      <p v-if="eyebrow" class="eyebrow">{{ eyebrow }}</p>
      <h1 class="title">{{ title }}</h1>
      <p v-if="chips?.length || note" class="meta">
        <span v-for="c in chips" :key="c" class="chip">{{ c }}</span>
        <span v-if="note" class="note">{{ note }}</span>
      </p>
    </div>
    <div v-if="$slots.actions" class="actions"><slot name="actions" /></div>
  </header>
</template>

<style scoped>
.welcome {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 1rem 1.5rem;
  padding: 1.6rem 1.75rem;
  border-radius: calc(var(--ec-radius) * 1.6);
  background:
    radial-gradient(circle at 100% 0%, color-mix(in srgb, var(--ec-loud) 26%, transparent) 0 7rem, transparent 7.05rem),
    linear-gradient(120deg, color-mix(in srgb, var(--ec-accent) 9%, white), color-mix(in srgb, var(--ec-loud) 12%, white));
  border: 1px solid color-mix(in srgb, var(--ec-accent) 10%, var(--ec-border));
}

/* a quiet ring in the corner, the university's gold */
.welcome::after {
  content: "";
  position: absolute;
  top: -5.5rem;
  right: -3.5rem;
  width: 14rem;
  height: 14rem;
  border-radius: 50%;
  border: 1.75rem solid color-mix(in srgb, var(--ec-accent) 7%, transparent);
  pointer-events: none;
}

.text,
.actions {
  position: relative;
  z-index: 1;
}

.eyebrow {
  margin: 0 0 0.4rem;
  font-size: 0.75rem;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--ec-accent);
}

.title {
  margin: 0;
  font-size: clamp(1.6rem, 2.4vw, 2.1rem);
  line-height: 1.15;
  color: var(--ec-ink);
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
  margin: 0.7rem 0 0;
}

.chip {
  padding: 0.15rem 0.6rem;
  border-radius: 999px;
  background: var(--ec-surface);
  border: 1px solid var(--ec-border);
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--ec-ink);
}

.note {
  font-size: 0.8125rem;
  color: var(--ec-muted);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
}
</style>
