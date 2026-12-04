import { ref } from "vue";
import { getBridge } from "./bridge";

export const locale = ref("zh-CN");
export const isDark = ref(false);
export const revision = ref(0);

export function syncContext(context) {
  if (!context || typeof context !== "object") {
    return;
  }
  if (typeof context.locale === "string" && context.locale) {
    locale.value = context.locale;
  }
  if (typeof context.isDark === "boolean") {
    isDark.value = context.isDark;
  }
  revision.value += 1;
}

export function t(key, fallback = "", vars = {}) {
  revision.value;
  let text = fallback;
  try {
    const bridge = getBridge();
    if (typeof bridge.t === "function") {
      text = bridge.t(`pages.dashboard.${key}`, fallback) || fallback;
    }
  } catch {
    text = fallback;
  }
  return String(text).replace(/\{(\w+)\}/g, (match, name) =>
    name in vars ? String(vars[name]) : match,
  );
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
