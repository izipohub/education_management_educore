<script setup lang="ts">
import type { Component } from "vue";
import { type RouteLocationRaw, RouterLink } from "vue-router";

/**
 * A headline number: label, value, one line of context, and where to act on it.
 * `highlight`: the one figure that matters most on the page, on the university's dark colour.
 * `tone`: gives the card the colour edge and icon chip; every card takes the one university colour, kept quiet.
 */
withDefaults(
  defineProps<{
    label: string;
    value: string | number;
    hint?: string;
    to?: RouteLocationRaw;
    action?: string;
    icon?: Component;
    tone?: "blue" | "orange" | "green" | "gold";
    highlight?: boolean;
  }>(),
  { tone: undefined, icon: undefined },
);
</script>

<template>
  <article class="stat" :class="[highlight ? 'highlight' : 'ec-card', tone ? `toned tone-${tone}` : '']">
    <div class="head">
      <p class="label">{{ label }}</p>
      <span v-if="icon" class="icon" aria-hidden="true"><component :is="icon" :size="16" :stroke-width="2" /></span>
    </div>
    <p class="value" :class="{ words: typeof value === 'string' && value.length > 9 }">{{ value }}</p>
    <p v-if="hint" class="hint">{{ hint }}</p>
    <RouterLink v-if="to" :to="to" class="action">{{ action ?? "Open" }} →</RouterLink>
  </article>
</template>

<style scoped>
.stat {
  --tone: var(--ec-accent);
  position: relative;
  overflow: hidden;
  display: grid;
  align-content: start;
  gap: 0.25rem;
  padding: 1.05rem 1.15rem 1rem;
}

/* the colour edge along the top */
.stat.ec-card.toned::before {
  content: "";
  position: absolute;
  inset: 0 0 auto;
  height: 3px;
  background: var(--tone);
}

p {
  margin: 0;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.5rem;
}

.label {
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ec-muted);
}

.icon {
  display: grid;
  place-items: center;
  flex: none;
  width: 2rem;
  height: 2rem;
  margin: -0.2rem -0.2rem 0 0;
  border-radius: 0.6rem;
  background: color-mix(in srgb, var(--tone) 14%, white);
  color: color-mix(in srgb, var(--tone) 80%, black);
}

.value {
  font-size: 1.85rem;
  font-weight: 650;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
  color: var(--ec-ink);
}

.hint {
  font-size: 0.8125rem;
  color: var(--ec-muted);
}

.action {
  margin-top: 0.35rem;
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--ec-accent);
  text-decoration: none;
}

.action:hover {
  text-decoration: underline;
}

/* the page's lead figure: the university's night blue, its gold for the label */
.highlight {
  border-radius: var(--ec-radius);
  background:
    radial-gradient(circle at 120% 120%, color-mix(in srgb, var(--ec-loud) 16%, transparent) 0 6rem, transparent 6.05rem),
    var(--ec-second);
  box-shadow: 0 10px 28px -12px color-mix(in srgb, var(--ec-second) 70%, transparent);
  border: 1px solid var(--ec-second);
}

.highlight .label {
  color: var(--ec-loud);
}

/* a word or phrase rather than a figure: smaller, kept to one line */
.value.words {
  font-size: 1.3rem;
  line-height: 1.35;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.highlight .value {
  color: var(--ec-on-second);
}

.highlight .hint {
  color: var(--ec-on-second-muted);
}

.highlight .action {
  color: var(--ec-loud);
}

.highlight .icon {
  background: var(--ec-second-raised);
  color: var(--ec-loud);
}
</style>
