<script setup lang="ts">
import { MessageCircleQuestion, Send, X } from "@lucide/vue";
import Textarea from "primevue/textarea";
import { nextTick, ref, watch } from "vue";
import { type Turn, about, ask } from "./api";

/**
 * "Ask": the assistant for applicants and students, in a corner of every page. It answers from the university's
 * published information and the person's own record; the conversation is kept only while the page is open.
 */
const open = ref(false);
/** what the person is told about their data: whether their own record is used, and who runs the AI service */
const notice = ref<{ own_record: boolean; processor: string | null } | null>(null);
watch(open, async (v) => {
  if (v && !notice.value) notice.value = await about().catch(() => null);
});
const turns = ref<Turn[]>([]);
const question = ref("");
const busy = ref(false);
const error = ref("");
const list = ref<HTMLElement | null>(null);

async function send() {
  const text = question.value.trim();
  if (!text || busy.value) return;
  turns.value.push({ role: "user", content: text });
  question.value = "";
  error.value = "";
  busy.value = true;
  await scroll();
  try {
    const { answer } = await ask(turns.value);
    turns.value.push({ role: "assistant", content: answer || "I do not know. Please ask the office concerned." });
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    turns.value.pop();
    question.value = text;
  } finally {
    busy.value = false;
    await scroll();
  }
}
async function scroll() {
  await nextTick();
  list.value?.scrollTo({ top: list.value.scrollHeight });
}
function keydown(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    send();
  }
}
</script>

<template>
  <div class="assistant-chat">
    <section v-if="open" class="panel" role="dialog" aria-label="Ask EduCore">
      <header>
        <strong>Ask EduCore</strong>
        <button type="button" class="close" aria-label="Close" @click="open = false"><X :size="16" /></button>
      </header>
      <div ref="list" class="turns" aria-live="polite">
        <p v-if="!turns.length" class="hint">
          Ask about programmes, fees, dates, your application or your studies. Answers come from an AI and may be wrong;
          for a decision, ask the office concerned.
        </p>
        <p v-if="!turns.length && notice" class="hint">
          {{ notice.own_record ? "Your question and your own record (application or studies, fees and holds) are sent" : "Your question is sent, without your record," }}
          to {{ notice.processor || "the university's AI service" }}.
        </p>
        <p v-for="(t, i) in turns" :key="i" class="turn" :class="t.role">{{ t.content }}</p>
        <p v-if="busy" class="turn assistant thinking">Thinking…</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
      </div>
      <form class="ask" @submit.prevent="send">
        <Textarea v-model="question" rows="2" auto-resize placeholder="Your question" aria-label="Your question" fluid @keydown="keydown" />
        <button type="submit" class="send" :disabled="busy || !question.trim()" aria-label="Send"><Send :size="16" /></button>
      </form>
    </section>
    <button v-else type="button" class="opener" aria-label="Ask EduCore" @click="open = true">
      <MessageCircleQuestion :size="20" />
      <span>Ask</span>
    </button>
  </div>
</template>

<style scoped>
.assistant-chat {
  position: fixed;
  right: 1rem;
  bottom: 1rem;
  z-index: 40;
}

.opener {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.6rem 1rem;
  border: 0;
  border-radius: 999px;
  background: var(--ec-accent);
  color: #fff;
  font: inherit;
  font-weight: 600;
  box-shadow: 0 4px 14px rgb(0 0 0 / 18%);
  cursor: pointer;
}

.panel {
  display: grid;
  grid-template-rows: auto 1fr auto;
  width: min(24rem, calc(100vw - 2rem));
  height: min(32rem, calc(100vh - 6rem));
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius, 0.75rem);
  background: var(--ec-surface, #fff);
  box-shadow: 0 10px 30px rgb(0 0 0 / 18%);
  overflow: hidden;
}

header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.65rem 0.9rem;
  border-bottom: 1px solid var(--ec-border-soft);
}

.close {
  border: 0;
  background: none;
  cursor: pointer;
  color: var(--ec-muted);
}

.turns {
  display: grid;
  align-content: start;
  gap: 0.5rem;
  padding: 0.75rem;
  overflow-y: auto;
}

.hint {
  margin: 0;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.turn {
  margin: 0;
  padding: 0.5rem 0.7rem;
  border-radius: 0.6rem;
  font-size: 0.875rem;
  white-space: pre-wrap;
}

.turn.user {
  justify-self: end;
  background: var(--ec-accent);
  color: #fff;
}

.turn.assistant {
  justify-self: start;
  background: var(--ec-surface-muted, #f3f4f6);
}

.thinking {
  color: var(--ec-muted);
}

.error {
  margin: 0;
  color: var(--ec-danger, #b91c1c);
  font-size: 0.8125rem;
}

.ask {
  display: flex;
  gap: 0.4rem;
  align-items: flex-end;
  padding: 0.6rem;
  border-top: 1px solid var(--ec-border-soft);
}

.send {
  flex: none;
  padding: 0.5rem;
  border: 0;
  border-radius: 0.5rem;
  background: var(--ec-accent);
  color: #fff;
  cursor: pointer;
}

.send:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
