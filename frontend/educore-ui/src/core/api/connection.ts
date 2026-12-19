import { reactive } from "vue";

/**
 * How the app's connection to EduCore stands, for the shell to show (App.vue):
 * - unreachable: the server could not be reached, or failed, when the app started (a Retry screen, not a white page);
 * - sessionEnded: a call was refused because the person's session ended while they worked (a "Sign in again" dialog
 *   over the page, so what they typed is kept).
 */
export const connection = reactive({ unreachable: false, sessionEnded: false });

/** Whether the person was signed in when a call was refused: only then can a refusal mean the session ended */
let signedIn = false;
export function markSignedIn(value: boolean) {
  signedIn = value;
  if (value) connection.sessionEnded = false;
}

/** A call refused with 401 or 403 while signed in: ask Frappe who this is; a guest means the session ended */
export async function checkSession(status: number, whoAmI: () => Promise<string | null>) {
  if (!signedIn || (status !== 401 && status !== 403) || connection.sessionEnded) return;
  try {
    const user = await whoAmI();
    if (!user || user === "Guest") connection.sessionEnded = true;
  } catch {
    connection.sessionEnded = true;
  }
}

/** A page's code that failed to load after an update (an old tab): reload once to get the new version */
export function isChunkError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);
  return /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|Loading chunk/i.test(
    message,
  );
}
