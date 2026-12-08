<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import EcButton from "./EcButton.vue";
import EcModal from "./EcModal.vue";

/**
 * Takes a photograph with the computer's or device's camera, framed as a passport photo (3:4), and hands it back
 * as a JPG file. Used at the student card desk.
 */
const props = defineProps<{ open: boolean; title?: string; saving?: boolean }>();
const emit = defineEmits<{ "update:open": [boolean]; capture: [File] }>();

const video = ref<HTMLVideoElement | null>(null);
const stream = ref<MediaStream | null>(null);
const shot = ref<string | null>(null);
const blob = ref<Blob | null>(null);
const error = ref("");

async function start() {
  error.value = "";
  shot.value = null;
  blob.value = null;
  if (!navigator.mediaDevices?.getUserMedia) {
    error.value = "This browser cannot use a camera here. Use a secure (https) address, or upload a file instead.";
    return;
  }
  try {
    stream.value = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 960 } }, audio: false });
    await nextTick();
    if (video.value) {
      video.value.srcObject = stream.value;
      await video.value.play().catch(() => undefined);
    }
  } catch (e) {
    error.value = e instanceof DOMException && e.name === "NotAllowedError" ? "Camera access was refused. Allow the camera in the browser and try again." : "No camera was found.";
  }
}

function stop() {
  stream.value?.getTracks().forEach((t) => t.stop());
  stream.value = null;
}

/** the centre of the picture, cut to passport proportions (3:4) */
function take() {
  const v = video.value;
  if (!v || !v.videoWidth) return;
  const height = v.videoHeight;
  const width = Math.round((height * 3) / 4);
  const canvas = document.createElement("canvas");
  canvas.width = 600;
  canvas.height = 800;
  canvas.getContext("2d")?.drawImage(v, Math.round((v.videoWidth - width) / 2), 0, width, height, 0, 0, 600, 800);
  shot.value = canvas.toDataURL("image/jpeg", 0.9);
  canvas.toBlob((b) => (blob.value = b), "image/jpeg", 0.9);
}

function use() {
  if (blob.value) emit("capture", new File([blob.value], "photograph.jpg", { type: "image/jpeg" }));
}

watch(
  () => props.open,
  (open) => (open ? void start() : stop()),
  { immediate: true },
);
onBeforeUnmount(stop);
</script>

<template>
  <EcModal :open="open" :title="title ?? 'Take photograph'" description="Face the camera against a plain background; the photograph is cut to passport size." @update:open="(v: boolean) => emit('update:open', v)">
    <p v-if="error" class="error">{{ error }}</p>
    <div v-else class="frame">
      <video v-show="!shot" ref="video" playsinline muted aria-label="Camera"></video>
      <div v-show="!shot" class="guide" aria-hidden="true"></div>
      <img v-if="shot" :src="shot" alt="The photograph taken" />
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="emit('update:open', false)" />
      <template v-if="!error">
        <EcButton v-if="!shot" label="Take" @click="take" />
        <template v-else>
          <EcButton label="Retake" variant="ghost" @click="shot = null" />
          <EcButton label="Use photograph" :loading="saving" :disabled="!blob" @click="use" />
        </template>
      </template>
    </template>
  </EcModal>
</template>

<style scoped>
.frame {
  position: relative;
  display: grid;
  place-items: center;
  background: #0b1020;
  border-radius: var(--ec-radius-sm);
  overflow: hidden;
  aspect-ratio: 4 / 3;
}
.frame video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transform: scaleX(-1);
}
.frame img {
  height: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
}
/* the part of the picture kept: passport proportions in the middle */
.guide {
  position: absolute;
  top: 0;
  bottom: 0;
  aspect-ratio: 3 / 4;
  border: 2px dashed rgba(255, 255, 255, 0.7);
  box-shadow: 0 0 0 999px rgba(0, 0, 0, 0.35);
}
.error {
  margin: 0;
  color: var(--ec-danger, #a12a1f);
}
</style>
