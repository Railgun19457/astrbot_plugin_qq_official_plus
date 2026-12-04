import { ref } from "vue";

export const isDark = ref(false);

export function syncContext(context) {
  if (!context || typeof context !== "object") {
    return;
  }
  if (typeof context.isDark === "boolean") {
    isDark.value = context.isDark;
  }
}

export function formatTime(ts) {
  if (!ts) {
    return "—";
  }
  const date = new Date(Number(ts) * 1000);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
