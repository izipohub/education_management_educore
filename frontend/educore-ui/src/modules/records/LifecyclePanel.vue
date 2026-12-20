<script setup lang="ts">
import { Check, CircleAlert, Pause, X } from "@lucide/vue";
import { computed } from "vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import { formatDate } from "@/core/format";
import type { Lifecycle } from "./api";

/**
 * Where the student stands, from application to completion: the next step (or what blocks it) and the office that
 * acts, the stages done and to come, then anything else that needs action. Read from the server (lifecycle.build),
 * which sends only what this person may see.
 */
const props = defineProps<{ lifecycle: Lifecycle; alerts: string[] }>();

const step = computed(() => props.lifecycle.next_step);
const stepLabel = computed(() => ({ block: "Blocked", action: "Next step", info: "Status" })[step.value.tone]);
/** the blockers as a list when there are several; one goes in the step's own line */
const blockers = computed(() => (props.lifecycle.blockers.length > 1 ? props.lifecycle.blockers : []));
/** alerts the next step does not already say */
const others = computed(() => props.alerts.filter((a) => !(step.value.detail && a.includes(step.value.detail))));
const STATE_LABEL = { done: "Done", current: "Current", upcoming: "Not started", blocked: "Blocked", paused: "Interrupted", ended: "Ended" } as const;
</script>

<template>
  <EcPanel title="Student lifecycle" class="lifecycle">
    <template #note><span class="overall">{{ lifecycle.status }}</span></template>

    <div class="step" :class="`tone-${step.tone}`" role="status">
      <div class="step-text">
        <span class="step-label">{{ stepLabel }}</span>
        <strong>{{ step.title }}</strong>
        <span v-if="step.detail && !blockers.length" class="ec-muted">{{ step.detail }}</span>
        <ul v-if="blockers.length" class="blockers">
          <li v-for="b in blockers" :key="b">{{ b }}</li>
        </ul>
      </div>
      <span v-if="step.office" class="office"><span class="ec-muted">Office</span> {{ step.office }}</span>
    </div>

    <ol class="track" aria-label="Stages of study">
      <li v-for="s in lifecycle.stages" :key="s.key" :class="`s-${s.state}`">
        <span class="node" aria-hidden="true">
          <Check v-if="s.state === 'done'" :size="13" :stroke-width="3" />
          <CircleAlert v-else-if="s.state === 'blocked'" :size="14" :stroke-width="2.5" />
          <Pause v-else-if="s.state === 'paused'" :size="12" :stroke-width="3" />
          <X v-else-if="s.state === 'ended'" :size="13" :stroke-width="3" />
        </span>
        <span class="stage">
          <span class="stage-label">{{ s.label }} <span class="sr-only">({{ STATE_LABEL[s.state] }})</span></span>
          <span v-if="s.date" class="stage-date">{{ formatDate(s.date) }}</span>
          <span v-if="s.detail" class="stage-detail">{{ s.detail }}</span>
        </span>
      </li>
    </ol>

    <div v-if="others.length" class="others">
      <strong>Action required</strong>
      <ul>
        <li v-for="a in others" :key="a">{{ a }}</li>
      </ul>
    </div>
  </EcPanel>
</template>

<style scoped>
.overall {
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--ec-ink);
}

.step {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  padding: 0.75rem 0.9rem;
  border: 1px solid var(--ec-border);
  border-left: 3px solid var(--ec-accent);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface-muted);
}
.step.tone-block {
  border-left-color: var(--ec-danger);
  background: color-mix(in srgb, var(--ec-danger) 5%, var(--ec-surface));
}
.step.tone-action {
  border-left-color: var(--ec-warn);
  background: color-mix(in srgb, var(--ec-warn) 6%, var(--ec-surface));
}
.step-text {
  display: grid;
  gap: 0.15rem;
  min-width: 0;
  font-size: 0.875rem;
}
.step-label {
  color: var(--ec-muted);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.tone-block .step-label {
  color: var(--ec-danger);
}
.office {
  font-size: 0.8125rem;
  font-weight: 600;
  white-space: nowrap;
}
.blockers,
.others ul {
  margin: 0.2rem 0 0;
  padding-left: 1.1rem;
}

.track {
  display: grid;
  grid-auto-columns: minmax(7.5rem, 1fr);
  grid-auto-flow: column;
  margin: 1.1rem 0 0;
  padding: 0 0 0.25rem;
  overflow-x: auto;
  list-style: none;
}
.track li {
  position: relative;
  display: grid;
  gap: 0.5rem;
  padding-right: 0.75rem;
}
/* the line to the next stage, drawn from this stage's node */
.track li:not(:last-child)::after {
  content: "";
  position: absolute;
  top: 0.6875rem;
  left: 1.5rem;
  right: 0.25rem;
  height: 2px;
  background: var(--ec-border);
}
.track li.s-done:not(:last-child)::after {
  background: var(--ec-accent);
}
.node {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 1.375rem;
  height: 1.375rem;
  border: 2px solid var(--ec-border);
  border-radius: 50%;
  background: var(--ec-surface);
  color: var(--ec-on-loud, #fff);
}
.s-done .node {
  border-color: var(--ec-accent);
  background: var(--ec-accent);
}
.s-current .node {
  border-color: var(--ec-accent);
  box-shadow: inset 0 0 0 3px var(--ec-surface), inset 0 0 0 8px var(--ec-accent);
}
.s-blocked .node {
  border-color: var(--ec-danger);
  background: var(--ec-surface);
  color: var(--ec-danger);
}
.s-paused .node {
  border-color: var(--ec-warn);
  background: var(--ec-surface);
  color: var(--ec-warn);
}
.s-ended .node {
  border-color: var(--ec-muted);
  background: var(--ec-muted);
}
.stage {
  display: grid;
  gap: 0.1rem;
  font-size: 0.8125rem;
}
.stage-label {
  font-weight: 600;
  color: var(--ec-ink);
}
.s-upcoming .stage-label {
  color: var(--ec-muted);
  font-weight: 500;
}
.s-blocked .stage-label {
  color: var(--ec-danger);
}
.stage-date,
.stage-detail {
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.others {
  margin-top: 1rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--ec-border);
  font-size: 0.875rem;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
}

/* on a phone the stages run down the page */
@media (max-width: 640px) {
  .track {
    grid-auto-flow: row;
    gap: 0.75rem;
  }
  .track li {
    grid-template-columns: 1.375rem 1fr;
    gap: 0.6rem;
  }
  .track li:not(:last-child)::after {
    top: 1.5rem;
    bottom: -0.75rem;
    left: 0.6rem;
    right: auto;
    width: 2px;
    height: auto;
  }
}
</style>
