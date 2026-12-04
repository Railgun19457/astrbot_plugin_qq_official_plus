import { createVuetify } from "vuetify";
import { aliases as baseAliases, mdi } from "vuetify/iconsets/mdi-svg";
import {
  mdiAccountGroupOutline,
  mdiAccountMultipleCheckOutline,
  mdiAlertCircleOutline,
  mdiArrowDown,
  mdiArrowUp,
  mdiAutoFix,
  mdiCheck,
  mdiCheckAll,
  mdiCheckCircleOutline,
  mdiClose,
  mdiCodeJson,
  mdiCogOutline,
  mdiContentCopy,
  mdiContentSaveOutline,
  mdiDeleteOutline,
  mdiDownloadOutline,
  mdiEyeOutline,
  mdiMagnify,
  mdiMessageTextOutline,
  mdiPencilOutline,
  mdiPlayOutline,
  mdiPlus,
  mdiQrcodeScan,
  mdiRefresh,
  mdiRestore,
  mdiRobotOutline,
  mdiStethoscope,
  mdiSwapHorizontal,
  mdiSync,
  mdiUploadOutline,
  mdiViewListOutline,
  mdiWeb,
} from "@mdi/js";

// Synced with AstrBot dashboard light & dark themes.
const PurpleTheme = {
  dark: false,
  variables: {
    "border-color": "#1e88e5",
  },
  colors: {
    primary: "#3c96ca",
    secondary: "#2f86bd",
    info: "#03c9d7",
    success: "#00c853",
    warning: "#ffc107",
    error: "#f44336",
    background: "#f8f9fb",
    surface: "#ffffff",
    "on-surface": "#1b1c1d",
  },
};

const PurpleThemeDark = {
  dark: true,
  variables: {
    "border-color": "#3c96ca",
  },
  colors: {
    primary: "#5ba4d4",
    secondary: "#4a95c4",
    info: "#03c9d7",
    success: "#52c41a",
    warning: "#faad14",
    error: "#ff4d4f",
    background: "#1a1a1a",
    surface: "#242424",
    "on-surface": "#e8eaed",
  },
};

export const aliases = {
  ...baseAliases,
  refresh: mdiRefresh,
  close: mdiClose,
  search: mdiMagnify,
  mappings: mdiAccountMultipleCheckOutline,
  groups: mdiAccountGroupOutline,
  bot: mdiRobotOutline,
  diagnostics: mdiStethoscope,
  settings: mdiCogOutline,
  save: mdiContentSaveOutline,
  reset: mdiRestore,
  chat: mdiMessageTextOutline,
  eye: mdiEyeOutline,
  web: mdiWeb,
  up: mdiArrowUp,
  down: mdiArrowDown,
  swap: mdiSwapHorizontal,
  codeJson: mdiCodeJson,
  visual: mdiViewListOutline,
  qr: mdiQrcodeScan,
  sync: mdiSync,
  autofix: mdiAutoFix,
  plus: mdiPlus,
  edit: mdiPencilOutline,
  delete: mdiDeleteOutline,
  check: mdiCheck,
  checkAll: mdiCheckAll,
  copy: mdiContentCopy,
  upload: mdiUploadOutline,
  download: mdiDownloadOutline,
  play: mdiPlayOutline,
  success: mdiCheckCircleOutline,
  error: mdiAlertCircleOutline,
};

export const vuetify = createVuetify({
  theme: {
    defaultTheme: "PurpleTheme",
    themes: { PurpleTheme, PurpleThemeDark },
  },
  icons: {
    defaultSet: "mdi",
    aliases,
    sets: { mdi },
  },
  defaults: {
    VCard: { rounded: "xl" },
    VTextField: { rounded: "lg" },
    VTextarea: { rounded: "lg" },
    VSelect: { rounded: "lg", menuProps: { offset: 6, maxHeight: 320 } },
    VSnackbar: { elevation: 6, rounded: "lg" },
    VTooltip: { location: "top" },
  },
});

export const THEME_LIGHT = "PurpleTheme";
export const THEME_DARK = "PurpleThemeDark";
