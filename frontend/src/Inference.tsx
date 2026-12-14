import { useState, useEffect, useRef } from "react";
import {
  Play,
  RefreshCw,
  Send,
  Square,
  Trash2,
  Boxes,
  Terminal,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { Logo, CopyButton } from "./shared";
import { SearchBox } from "./Providers";
import {
  active,
  api,
  discover,
  profiles,
  routing,
  state,
  streamText,
  type Model,
} from "./data";

function useModels() {
  const [models, set] = useState<Model[]>([]),
    [loading, load] = useState(false),
    [error, report] = useState("");
  async function refresh(force = false) {
    load(true);
    report("");
    try {
      set(await discover(force));
    } catch {
      report("Model discovery failed. Try refreshing or check your API key.");
    } finally {
      load(false);
    }
  }
  useEffect(() => {
    if (active.length && state.key?.available) void refresh();
  }, []);
  return { models, loading, error, refresh };
}
export function Connect() {
  const needsKey = active.length > 0 && state.key && !state.key.available;
  return (
    <section className="panel empty">
      <Boxes />
      <h2>{needsKey ? "Regenerate your key" : "Add your first provider"}</h2>
      <p>
        {needsKey
          ? "Your existing key cannot be retrieved. Regenerate it to use the console."
          : "Save a provider API key to generate your OpenBalancer key and start making requests."}
      </p>
      <Button asChild>
        <a href={needsKey ? "#keys" : "#providers"}>
          {needsKey ? "Manage API key" : "Browse providers"}
        </a>
      </Button>
    </section>
  );
}
export function Models() {
  const { models, loading, error, refresh } = useModels();
  const [q, search] = useState(""),
    [id, set] = useState(""),
    [offset, page] = useState(0);
  const filtered = models.filter(
    (m) =>
      (!id || id === m.owned_by) &&
      m.id.toLowerCase().includes(q.trim().toLowerCase()),
  );
  if (!active.length || !state.key?.available) return <Connect />;
  return (
    <section className="panel">
      <div className="toolbar">
        <SearchBox
          value={q}
          onChange={(v) => {
            search(v);
            page(0);
          }}
          placeholder="Search models"
        />
        <select
          aria-label="Provider"
          value={id}
          onChange={(e) => {
            set(e.target.value);
            page(0);
          }}
        >
          <option value="">All providers</option>
          {active.map((p) => (
            <option value={p.id} key={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <Button
          variant="outline"
          size="icon"
          title="Refresh models"
          disabled={loading}
          onClick={() => {
            page(0);
            refresh(true);
          }}
        >
          <RefreshCw className={loading ? "animate-spin" : ""} />
        </Button>
      </div>
      {error && <div role="alert">{error}</div>}
      {!filtered.length && (
        <p className="empty">
          {loading ? "Discovering models…" : "No matching models."}
        </p>
      )}
      {filtered.slice(offset, offset + 25).map((m) => (
        <div className="model-row" key={m.id}>
          <Logo id={m.owned_by} />
          <code>{m.id}</code>
          <span className="badge">
            {m.openbalancer.source === "live" ? "Live list" : "Fallback"}
          </span>
          <CopyButton text={m.id} />
          <Button asChild size="icon" variant="ghost">
            <a
              href={"#playground?model=" + encodeURIComponent(m.id)}
              title="Open in playground"
            >
              <Play />
            </a>
          </Button>
        </div>
      ))}
      <footer className="pager">
        <span>{filtered.length} models · Fallback names are unverified</span>
        <Button
          title="Previous"
          variant="outline"
          size="icon"
          disabled={!offset}
          onClick={() => page(offset - 25)}
        >
          <ChevronLeft />
        </Button>
        <Button
          title="Next"
          variant="outline"
          size="icon"
          disabled={offset + 25 >= filtered.length}
          onClick={() => page(offset + 25)}
        >
          <ChevronRight />
        </Button>
      </footer>
    </section>
  );
}

type Message = { role: "user" | "assistant"; content: string };
export function Playground() {
  const requested = new URLSearchParams(location.hash.split("?")[1]).get(
    "model",
  );
  const initial =
    requested && active.some((p) => requested.startsWith(p.id + "/"))
      ? requested
      : "auto";
  const { models, loading, error } = useModels();
  const [model, select] = useState(initial),
    [provider, pick] = useState(""),
    [policy, route] = useState("fallback"),
    [stream, toggle] = useState(false),
    [limit, cap] = useState("512"),
    [temp, adjust] = useState("0.7");
  const [messages, set] = useState<Message[]>([]),
    [draft, write] = useState(""),
    [busy, wait] = useState(false),
    [err, report] = useState(""),
    [note, info] = useState("");
  const control = useRef<AbortController | null>(null),
    end = useRef<HTMLDivElement>(null);
  const fixed = active.find((p) => model.startsWith(p.id + "/"));
  const selected = fixed || active.find((p) => p.id === provider);
  const supports = selected?.stream ?? active.some((p) => p.stream);
  const streaming = supports && stream;
  useEffect(() => () => control.current?.abort(), []);
  useEffect(() => {
    if (messages.length) end.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);
  if (!active.length || !state.key?.available) return <Connect />;
  async function send() {
    if (!draft.trim() || busy) return;
    const history: Message[] = [
      ...messages,
      { role: "user", content: draft.trim() },
    ];
    const abort = (control.current = new AbortController());
    const start = performance.now();
    let answer = "",
      who = selected?.name || "Auto";
    wait(true);
    report("");
    info("");
    set(history);
    write("");
    function append(t: string) {
      answer += t;
      set([...history, { role: "assistant", content: answer }]);
    }
    try {
      const r = await api(
        "/chat/completions",
        {
          model,
          provider: selected?.id,
          routing: policy,
          stream: streaming,
          messages: history,
          max_completion_tokens: Number(limit),
          temperature: Number(temp),
        },
        abort.signal,
      );
      if (streaming) await streamText(r, append);
      else {
        const data = await r.json();
        who = data.openbalancer?.provider || who;
        append(data.choices?.[0]?.message?.content || "");
      }
      if (!answer)
        throw Error(
          "No text returned. Try a higher token limit or a different model.",
        );
      info(
        who + " · " + ((performance.now() - start) / 1000).toFixed(2) + " s",
      );
    } catch (e) {
      report(
        abort.signal.aborted ? "Generation stopped." : (e as Error).message,
      );
      if (!answer) {
        set(messages);
        write(draft);
      }
    } finally {
      wait(false);
    }
  }
  return (
    <div className="play">
      <section className="panel chat">
        <header>
          <h2>Conversation</h2>
          <Button
            size="sm"
            variant="ghost"
            disabled={busy || !messages.length}
            onClick={() => {
              set([]);
              report("");
              info("");
            }}
          >
            <Trash2 />
            Clear
          </Button>
        </header>
        <div className="history">
          {!messages.length && (
            <div className="empty">
              <Terminal />
              <h2>Try a prompt</h2>
              <p>Responses use your provider credits.</p>
              <Button
                variant="outline"
                onClick={() =>
                  write("Explain load balancing in three sentences.")
                }
              >
                Explain load balancing
              </Button>
            </div>
          )}
          {messages.map((m, i) => (
            <div className="bubble" key={i}>
              <b>{m.role === "user" ? "You" : "Assistant"}</b>
              <div>{m.content}</div>
            </div>
          ))}
          {busy && <span className="muted">Generating…</span>}
          {note && <small>{note}</small>}
          <div ref={end} />
        </div>
        {err && <div role="alert">{err}</div>}
        <form
          id="submit"
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
          className="compose"
        >
          <textarea
            aria-label="Prompt"
            rows={2}
            value={draft}
            disabled={busy}
            onChange={(e) => write(e.target.value)}
            placeholder="Message a model…"
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          {busy ? (
            <Button
              key="stop"
              type="button"
              title="Stop"
              size="icon"
              onClick={() => control.current?.abort()}
            >
              <Square />
            </Button>
          ) : (
            <Button
              key="send"
              size="icon"
              title="Send"
              disabled={!draft.trim()}
            >
              <Send />
            </Button>
          )}
        </form>
      </section>
      <fieldset className="panel controls" disabled={busy}>
        <h2>Configuration</h2>
        <label>
          Model
          <select value={model} onChange={(e) => select(e.target.value)}>
            {[
              ...new Set([...profiles, initial, ...models.map((m) => m.id)]),
            ].map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
        {loading && <small>Discovering models…</small>}
        {error && <small>{error}</small>}
        <label>
          Provider
          <select
            disabled={!!fixed}
            value={fixed?.id || provider}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">Automatic</option>
            {active.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Routing policy
          <select
            disabled={!!selected}
            value={policy}
            onChange={(e) => route(e.target.value)}
          >
            {routing.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          Temperature · {temp}
          <input
            type="range"
            min="0"
            max="2"
            step=".1"
            value={temp}
            onChange={(e) => adjust(e.target.value)}
          />
        </label>
        <label>
          Max tokens
          <input
            form="submit"
            required
            type="number"
            min="1"
            max="32768"
            value={limit}
            onChange={(e) => cap(e.target.value)}
          />
        </label>
        <label className="inline">
          <input
            type="checkbox"
            checked={streaming}
            disabled={!supports}
            onChange={() => toggle(!stream)}
          />
          Stream responses
        </label>
        {!supports && <small>Streaming unavailable for this provider.</small>}
      </fieldset>
    </div>
  );
}
