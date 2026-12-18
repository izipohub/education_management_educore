import { type MaybeRefOrGetter, onBeforeUnmount, onMounted, toValue } from "vue";
import { onBeforeRouteLeave } from "vue-router";

export const UNSAVED_MESSAGE = "You have changes that are not saved. Leave this page and lose them?";

/** Whether to let the page go: always when nothing is unsaved, otherwise as the person answers */
export function mayLeave(unsaved: boolean, ask: (message: string) => boolean = (m) => window.confirm(m)): boolean {
  return !unsaved || ask(UNSAVED_MESSAGE);
}

/**
 * Warns before unsaved work is lost: on leaving the page in the app (another tab of a module, a menu item, Back)
 * and on closing or reloading the browser tab. Call it in the component that holds the unsaved work.
 */
export function useUnsavedGuard(unsaved: MaybeRefOrGetter<boolean>) {
  onBeforeRouteLeave(() => mayLeave(Boolean(toValue(unsaved))));
  const onUnload = (event: BeforeUnloadEvent) => {
    if (!toValue(unsaved)) return;
    event.preventDefault();
    // older browsers show their own words only when this is set
    event.returnValue = "";
  };
  onMounted(() => window.addEventListener("beforeunload", onUnload));
  onBeforeUnmount(() => window.removeEventListener("beforeunload", onUnload));
}
