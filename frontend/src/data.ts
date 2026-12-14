export type Provider = {
  id: string;
  name: string;
  model: string;
  stream: boolean;
  fields: {
    name: string;
    label: string;
    masked: string | null;
    keyUrl: string | null;
  }[];
};
type State = {
  mode?: string;
  email: string;
  providers: Provider[];
  key: null | { available: boolean; created: string; used: string | null };
  message?: string;
  error?: string;
};
const raw = document.getElementById("root")!.dataset.state!;
export const state: State =
  raw === "__OB_STATE__" ? { mode: "signin" } : JSON.parse(raw);
export const configured = (p: Provider) => p.fields.every((f) => f.masked);
export const active = state.providers?.filter(configured) ?? [];
export const base = location.origin + "/v1";
export const routing = [
  "fallback",
  "fastest",
  "cheapest",
  "balanced",
  "stable",
  "slow_and_stable",
];
export const profiles = ["auto", "auto:small", "auto:large"];
export const date = (value?: string | null) =>
  value
    ? new Date(value).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "Never";
export async function access() {
  const r = await fetch("/dashboard/access", {
    method: "POST",
    headers: { "X-OpenBalancer": "console" },
  });
  if (r.status === 401) location.assign("/login");
  if (!r.ok)
    throw Error(
      "Could not access your key. Reload the dashboard and try again.",
    );
  return (await r.json()).key as string;
}
export async function api(path: string, body?: object, signal?: AbortSignal) {
  const key = await access();
  const r = await fetch(base + path, {
    headers: {
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    },
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });
  if (!r.ok)
    throw Error(
      r.status === 401
        ? "Your API key has changed. Reload the dashboard."
        : "Request failed (" +
            r.status +
            "). Check the provider key, quota and model access.",
    );
  return r;
}
export type Model = {
  id: string;
  owned_by: string;
  openbalancer: { source: string };
};
// Keep discovery results only in this page. Signing out or saving a key reloads it.
let catalog: Promise<Model[]> | undefined;
export function discover(refresh = false): Promise<Model[]> {
  if (!catalog || refresh)
    catalog = fetchModels().catch((e) => {
      catalog = undefined;
      throw e;
    });
  return catalog;
}
async function fetchModels(): Promise<Model[]> {
  const r = await api("/models?max_per_provider=500");
  return (await r.json()).data.filter((m: Model) =>
    active.some((p) => p.id === m.owned_by),
  );
}
export async function streamText(
  response: Response,
  append: (text: string) => void,
) {
  const reader = response
    .body!.pipeThrough(new TextDecoderStream())
    .getReader();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += value ?? "";
      const lines = buffer.split(/\r?\n/);
      buffer = done ? "" : lines.pop()!;
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const data = line.slice(5).trim();
        if (data === "[DONE]") return;
        if (!data) continue;
        const chunk = JSON.parse(data);
        if (chunk.error)
          throw Error("The provider returned a streaming error.");
        const text = chunk.choices?.[0]?.delta?.content;
        if (text) append(text);
      }
      if (done) return;
    }
  } finally {
    await reader.cancel();
  }
}
