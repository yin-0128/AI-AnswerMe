import type { ChatHead } from "./api";

const DAY = 86_400_000;

/** Chats under Today, Yesterday, Previous 7 days and Older, by the local calendar day. */
export function groupByDate(chats: ChatHead[], now = new Date()): [string, ChatHead[]][] {
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const names = ["Today", "Yesterday", "Previous 7 days", "Older"];
  const groups = names.map((name): [string, ChatHead[]] => [name, []]);
  for (const chat of chats) {
    const at = new Date(chat.updated);
    const day = new Date(at.getFullYear(), at.getMonth(), at.getDate());
    const age = Math.round((midnight.getTime() - day.getTime()) / DAY);
    const index = age <= 0 ? 0 : age === 1 ? 1 : age <= 7 ? 2 : 3;
    groups[index]![1].push(chat);
  }
  return groups.filter(([, items]) => items.length);
}
