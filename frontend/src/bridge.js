/**
 * Bridge layer for AstrBot Plugin View iframe sandbox.
 */

let cachedBridge = null;

function createDevFallbackBridge() {
  const apiBase = "/api/plug/astrbot_plugin_qq_official_plus/";

  const parse = async (response) => {
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try {
        const body = await response.json();
        if (body?.message) {
          message = body.message;
        }
      } catch {
        // Ignore non-JSON error payloads.
      }
      throw new Error(message);
    }
    return response.json();
  };

  return {
    ready: async () => ({}),
    getContext: () => ({}),
    onContext: () => () => {},
    t: (key, fallback) => fallback ?? key,
    apiGet: async (endpoint, params = {}) => {
      const url = new URL(`${apiBase}${endpoint}`, window.location.origin);
      Object.entries(params || {}).forEach(([key, value]) => {
        if (value !== undefined && value !== null && value !== "") {
          url.searchParams.set(key, value);
        }
      });
      return parse(await fetch(url, { credentials: "same-origin" }));
    },
    apiPost: async (endpoint, body = {}) =>
      parse(
        await fetch(`${apiBase}${endpoint}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify(body),
        }),
      ),
  };
}

export function getBridge() {
  if (window.AstrBotPluginView) {
    if (cachedBridge !== window.AstrBotPluginView) {
      cachedBridge = window.AstrBotPluginView;
    }
    return cachedBridge;
  }
  if (!cachedBridge) {
    cachedBridge = createDevFallbackBridge();
  }
  return cachedBridge;
}

export async function waitForBridge() {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (window.AstrBotPluginView) {
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  const bridge = getBridge();
  try {
    await bridge.ready();
  } catch {
    // Allow subsequent API requests even if ready() times out.
  }
  return bridge;
}
