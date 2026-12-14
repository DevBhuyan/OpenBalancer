import { useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  Plus,
  SlidersHorizontal,
  Search,
  PlugZap,
  ChevronRight,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { Logo, Modal } from "./shared";
import { active, state, configured, api, type Provider } from "./data";
export function SearchBox({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (q: string) => void;
  placeholder: string;
}) {
  return (
    <div className="field">
      <Search />
      <input
        type="search"
        aria-label={placeholder}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  );
}
function Configure({ p, close }: { p: Provider; close: () => void }) {
  const [busy, setBusy] = useState(false);
  const [status, set] = useState(""),
    [valid, changed] = useState(false);
  async function test() {
    setBusy(true);
    set("Testing saved credentials…");
    try {
      const start = performance.now();
      const r = await api("/chat/completions", {
        provider: p.id,
        model: "auto",
        messages: [{ role: "user", content: "Reply only with OK." }],
        max_completion_tokens: 24,
      });
      const result = await r.json();
      if (result.openbalancer?.provider !== p.id || !result.choices?.length)
        throw Error("No completion returned.");
      set(
        "Completion received in " +
          Math.round(performance.now() - start) +
          " ms",
      );
    } catch (e) {
      set((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      close={close}
      title={p.name}
      description={"Default model · " + p.model}
    >
      <form
        action="/dashboard/provider-keys#providers"
        method="post"
        onSubmit={() => setBusy(true)}
        onInput={(e) =>
          changed(
            [...new FormData(e.currentTarget).values()].some(
              (v) => String(v).trim().length > 0,
            ),
          )
        }
      >
        {p.fields.map((f) => (
          <div key={f.name}>
            <div className="mb-2 flex items-center justify-between">
              <label htmlFor={f.name}>{f.label}</label>
              {f.keyUrl && (
                <a
                  className="link"
                  href={f.keyUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={`Open ${p.name} in a new tab`}
                >
                  Get API key <ArrowUpRight />
                </a>
              )}
            </div>
            <input
              id={f.name}
              type="password"
              name={f.name}
              autoComplete="off"
              required={!f.masked}
              pattern={f.label === "Account ID" ? "[a-fA-F0-9]{32}" : "\\S+"}
              title={
                f.label === "Account ID"
                  ? "32 hexadecimal characters"
                  : "No spaces"
              }
              placeholder={f.masked || "Enter " + f.label.toLowerCase()}
            />
          </div>
        ))}
        {configured(p) && (
          <div className="inset">
            <div className="flex items-center gap-2">
              <PlugZap />
              Test saved connection
            </div>
            <p>
              Runs a short inference request with your saved key. Provider
              charges may apply.
            </p>
            <Button
              size="sm"
              variant="outline"
              type="button"
              disabled={busy || valid}
              onClick={test}
            >
              Test connection
            </Button>
            {status && <p role="status">{status}</p>}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button disabled={busy || !valid}>Save credentials</Button>
        </div>
      </form>
    </Modal>
  );
}
export function Providers({ compact = false }: { compact?: boolean }) {
  const [selected, choose] = useState<Provider>(),
    [q, search] = useState(""),
    [filter, set] = useState("All providers");
  const list = [
    ...active,
    ...state.providers.filter((p) => !configured(p)),
  ].filter(
    (p) =>
      p.name.toLowerCase().includes(q.trim().toLowerCase()) &&
      (filter === "All providers" ||
        configured(p) === (filter === "Configured")),
  );
  return (
    <section className="panel provider-panel">
      {compact ? (
        <header>
          <h2>Providers</h2>
          <a className="link" href="#providers">
            View all <ArrowRight />
          </a>
        </header>
      ) : (
        <div className="toolbar">
          <SearchBox
            value={q}
            onChange={search}
            placeholder="Search providers"
          />
          <select
            aria-label="Filter providers"
            value={filter}
            onChange={(e) => set(e.target.value)}
          >
            {["All providers", "Configured", "Not configured"].map((f) => (
              <option key={f}>{f}</option>
            ))}
          </select>
        </div>
      )}
      <div className="provider-row labels">
        <span>Provider</span>
        <span>Default model</span>
        <span>Credentials</span>
        <span />
      </div>
      {(compact ? list.slice(0, 6) : list).map((p) => (
        <button
          key={p.id}
          className="provider-row entry"
          onClick={() => choose(p)}
        >
          <span className="flex items-center gap-3 font-medium">
            <Logo id={p.id} />
            {p.name}
          </span>
          <code title={p.model}>{p.model}</code>
          <span>
            <span className={"badge " + (configured(p) ? "good" : "")}>
              <i />
              {configured(p) ? "Configured" : "Not set"}
            </span>
          </span>
          {compact ? (
            <ChevronRight />
          ) : (
            <span className="action">
              {configured(p) ? (
                <>
                  <SlidersHorizontal />
                  Manage
                </>
              ) : (
                <>
                  <Plus />
                  Add key
                </>
              )}
            </span>
          )}
        </button>
      ))}
      {!list.length && (
        <p className="empty">No providers match these filters.</p>
      )}
      {selected && <Configure p={selected} close={() => choose(undefined)} />}
    </section>
  );
}
