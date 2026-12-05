import axios from "axios";
import {
  getStoredLlmChoice,
  LLM_CHOICE_HEADER,
} from "@/lib/llmChoice";

const baseURL =
  typeof import.meta.env.VITE_API_URL === "string" &&
  import.meta.env.VITE_API_URL.length > 0
    ? import.meta.env.VITE_API_URL
    : "";

export function appLoginPath(): string {
  const base = String(import.meta.env.BASE_URL || "/");
  const trimmed = base.endsWith("/") ? base.slice(0, -1) : base;
  return `${trimmed}/login`;
}

export const apiClient = axios.create({
  baseURL,
  timeout: 180_000,
  withCredentials: true,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config) => {
  const choice = getStoredLlmChoice();
  if (choice) {
    config.headers = config.headers ?? {};
    config.headers[LLM_CHOICE_HEADER] = choice;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      const requestUrl = String(error.config?.url ?? "");
      // A Ferrum DRS/WES 401 is not a BRA session. Do not leave the app.
      if (requestUrl.includes("/ga4gh/")) {
        return Promise.reject(error);
      }
      const loginPath = appLoginPath();
      const path = window.location.pathname;
      if (path !== loginPath && path !== `${loginPath}/`) {
        window.location.href = loginPath;
      }
    }
    return Promise.reject(error);
  }
);
