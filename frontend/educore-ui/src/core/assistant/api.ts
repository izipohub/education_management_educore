import { post } from "@/core/api/client";

/** The AI assistant (educore.api.v1.assistant): it suggests, people decide */
const API = "educore.api.v1.assistant";

export interface Turn {
  role: "user" | "assistant";
  content: string;
}
export const ask = (conversation: Turn[]) => post<{ answer: string }>(`${API}.ask`, { conversation: JSON.stringify(conversation) });
export const draft = (on_screen: string, wanted?: string) => post<{ draft: string }>(`${API}.draft`, { on_screen, wanted });
