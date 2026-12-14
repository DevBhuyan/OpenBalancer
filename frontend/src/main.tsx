import { createRoot } from "react-dom/client";
import { useState, useEffect, lazy, Suspense } from "react";
import {
  LayoutDashboard,
  Boxes,
  KeyRound,
  BookOpen,
  Settings,
  LogOut,
  ArrowUpRight,
  ChevronRight,
  PanelLeft,
  Plug,
  SquareTerminal,
  Rocket,
  Plus,
  Play,
  RotateCw,
  X,
  Check,
  ArrowRight,
  Sun,
  Moon,
  Menu,
  PanelLeftClose,
  Server,
  Code2,
} from "lucide-react";
import { Auth } from "./Auth";
import { Providers } from "./Providers";
import { Models, Playground } from "./Inference";
import { Brand, CopyButton, Masked, Modal, useTheme } from "./shared";
import { state, active, base, date } from "./data";
import { Button } from "./components/ui/button";
import "./style.css";
const Quickstart = lazy(() =>
  import("./Quickstart").then((m) => ({ default: m.Quickstart })),
);
const nav = [
  ["overview", "Overview", LayoutDashboard, "Your AI gateway at a glance."],
  [
    "providers",
    "Providers",
    Plug,
    "Manage provider credentials and test saved connections.",
  ],
  [
    "models",
    "Models",
    Boxes,
    "Explore models available through your configured providers.",
  ],
  [
    "playground",
    "Playground",
    SquareTerminal,
    "Test prompts and compare routing strategies.",
  ],
  [
    "keys",
    "API keys",
    KeyRound,
    "Manage the key your applications use to access OpenBalancer.",
  ],
  [
    "quickstart",
    "Quickstart",
    Rocket,
    "Make your first OpenAI-compatible request.",
  ],
  ["settings", "Settings", Settings, "Manage your account and appearance."],
] as const;
function Endpoint() {
  return (
    <div className="secret">
      <code>{base}</code>
      <CopyButton text={base} />
    </div>
  );
}
function Keys() {
  const [confirm, ask] = useState(false);
  return (
    <section className="panel pad settings">
      <h2>OpenBalancer API key</h2>
      <Masked />
      {state.key ? (
        <>
          <p>
            Created {date(state.key.created)} · Last used {date(state.key.used)}
          </p>
          <Button variant="outline" onClick={() => ask(true)}>
            <RotateCw />
            Regenerate key
          </Button>
        </>
      ) : (
        <Button asChild>
          <a href="#providers">Add provider</a>
        </Button>
      )}
      <hr />
      <h2>API base URL</h2>
      <Endpoint />
      {confirm && (
        <Modal
          close={() => ask(false)}
          title="Regenerate API key?"
          description="Update every client that uses this key. The current key will stop working after cache invalidation."
        >
          <form method="post" action="/dashboard/regenerate-key#keys">
            <div className="flex gap-2 justify-end">
              <Button type="button" variant="ghost" onClick={() => ask(false)}>
                Cancel
              </Button>
              <Button variant="danger">Regenerate key</Button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  );
}
function Wave() {
  return (
    <svg
      viewBox="0 0 740 240"
      preserveAspectRatio="none"
      className="wave"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="ribbon">
          <stop stopColor="#9886ff" stopOpacity="0" />
          <stop offset=".4" stopColor="#9480ff" />
          <stop offset=".72" stopColor="#7c70ff" />
          <stop offset="1" stopColor="#60e4ff" />
        </linearGradient>
      </defs>
      {Array.from({ length: 72 }, (_, n) => (
        <path
          key={n}
          d={`M0 ${120 + n * 2} C 275 ${270 - n * 3}, 290 ${-160 + n * 5}, 495 ${84 + n * 0.9} S 690 ${240 - n * 4}, 810 ${-5 + n * 0.8}`}
          stroke="url(#ribbon)"
          opacity={0.85 - n * 0.008}
          strokeWidth=".85"
          fill="none"
        />
      ))}
    </svg>
  );
}
function Overview() {
  return (
    <>
      <section className="panel banner">
        <Wave />
        <div>
          <span className="eyebrow">
            <Server /> Gateway endpoint
          </span>
          <Endpoint />
          <div className="flex gap-3">
            <Button asChild size="sm">
              <a href={active.length ? "#playground" : "#providers"}>
                {active.length ? <Play /> : <Plus />}
                {active.length ? "Open playground" : "Add provider"}
              </a>
            </Button>
            <Button asChild variant="outline" size="sm">
              <a href="#quickstart">
                <Code2 />
                Quickstart
              </a>
            </Button>
          </div>
        </div>
      </section>
      <div className="summary">
        <Providers compact />
        <aside className="stack">
          <section className="panel pad">
            <header>
              <h2>API key</h2>
              <a href="#keys" className="link">
                Manage <ArrowRight />
              </a>
            </header>
            <Masked />
            {state.key && <small>Last used {date(state.key.used)}</small>}
          </section>
          <section className="panel pad">
            <h2>Gateway setup</h2>
            <div className="counter">
              <strong>{active.length}</strong> / {state.providers.length}{" "}
              providers configured
            </div>
            <div className="meter">
              {state.providers.map((p, i) => (
                <div key={p.id} className={i < active.length ? "filled" : ""} />
              ))}
            </div>
            {(
              [
                ["Configure providers", "providers", !!active.length],
                ["Get your API key", "keys", !!state.key?.available],
                ["Try the playground", "playground", false],
              ] as const
            ).map(([label, id, done], i) => (
              <a key={id} className="step" href={"#" + id}>
                <i className={done ? "done" : ""}>{done ? <Check /> : i + 1}</i>
                {label}
                <ChevronRight />
              </a>
            ))}
          </section>
        </aside>
      </div>
    </>
  );
}
function Dashboard() {
  const theme = useTheme();
  const [hash, change] = useState(location.hash),
    [mobile, menu] = useState(false),
    [small, collapse] = useState(localStorage.getItem("ob-nav") === "small");
  const [notice, set] = useState(state.message || state.error);
  const [id, title, , description] =
    nav.find((n) => n[0] === hash.slice(1).split("?")[0]) || nav[0];
  useEffect(() => {
    const onHash = () => {
      change(location.hash);
      menu(false);
      window.scrollTo(0, 0);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") menu(false);
    };
    window.addEventListener("hashchange", onHash);
    window.addEventListener("keydown", esc);
    if (location.search)
      history.replaceState(null, "", location.pathname + location.hash);
    const timer = setTimeout(() => set(""), 5000);
    return () => {
      removeEventListener("hashchange", onHash);
      removeEventListener("keydown", esc);
      clearTimeout(timer);
    };
  }, []);
  useEffect(() => {
    document.title = title + " · OpenBalancer";
  }, [title]);
  const user = state.email.split("@")[0];
  return (
    <div
      className={"shell " + (small ? "small " : "") + (mobile ? "opened" : "")}
    >
      {mobile && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => menu(false)}
        />
      )}
      <aside className="sidebar">
        <div className="side-top">
          <Brand />
          <Button
            variant="ghost"
            size="icon"
            title="Close menu"
            className="mobile"
            onClick={() => menu(false)}
          >
            <X />
          </Button>
        </div>
        <nav>
          {nav.map(([key, label, Icon], i) => (
            <div key={key}>
              {[0, 3, 6].includes(i) && (
                <div className="section-title">
                  {i === 0 ? "Workspace" : i === 3 ? "Developer" : "Account"}
                </div>
              )}
              <a
                href={"#" + key}
                aria-current={id === key ? "page" : undefined}
                onClick={() => menu(false)}
                title={label}
              >
                <Icon />
                <span>{label}</span>
              </a>
            </div>
          ))}
        </nav>
        <form action="/logout" method="post" className="account">
          <div className="avatar">{user.slice(0, 2).toUpperCase()}</div>
          <div className="truncate">
            <strong>{user}</strong>
            <p className="truncate">{state.email}</p>
          </div>
          <Button variant="ghost" size="icon" title="Sign out">
            <LogOut />
          </Button>
        </form>
      </aside>
      <div className="workspace">
        <header className="top">
          <Button
            className="desktop"
            title="Toggle sidebar"
            variant="ghost"
            size="icon"
            onClick={() => {
              localStorage.setItem("ob-nav", small ? "full" : "small");
              collapse(!small);
            }}
          >
            {small ? <PanelLeft /> : <PanelLeftClose />}
          </Button>
          <Button
            className="mobile"
            title="Menu"
            variant="ghost"
            size="icon"
            onClick={() => menu(true)}
          >
            <Menu />
          </Button>
          <span className="crumb">
            Workspace <ChevronRight />
          </span>
          {title}
          <div className="grow" />
          <a className="link" href="/docs" target="_blank" rel="noreferrer">
            <BookOpen />
            API docs
            <ArrowUpRight />
          </a>
          {theme.button}
        </header>
        <main className="page">
          <div className="page-heading">
            <div>
              <h1>{title}</h1>
              <p>{description}</p>
            </div>
            {id === "overview" && (
              <Button asChild variant="outline">
                <a href="#providers">
                  <Plug />
                  Manage providers
                </a>
              </Button>
            )}
          </div>
          {notice && (
            <div className="toast" role="status">
              {notice}
              <Button
                onClick={() => set("")}
                variant="ghost"
                size="icon"
                title="Dismiss"
              >
                <X />
              </Button>
            </div>
          )}
          {id === "overview" ? (
            <Overview />
          ) : id === "providers" ? (
            <Providers />
          ) : id === "models" ? (
            <Models />
          ) : id === "keys" ? (
            <Keys />
          ) : id === "playground" ? (
            <Playground key={hash} />
          ) : id === "quickstart" ? (
            <Suspense fallback="Loading examples…">
              <Quickstart />
            </Suspense>
          ) : (
            <section className="panel pad settings">
              <h2>Account</h2>
              <p>{state.email}</p>
              <form action="/logout" method="post">
                <Button variant="outline">
                  <LogOut />
                  Sign out
                </Button>
              </form>
              <hr />
              <h2>Appearance</h2>
              <p>Choose a theme for this browser.</p>
              <div className="flex gap-3">
                {["Dark", "Light"].map((t) => (
                  <Button
                    key={t}
                    variant={
                      theme.dark === (t === "Dark") ? "default" : "outline"
                    }
                    aria-pressed={theme.dark === (t === "Dark")}
                    onClick={() => {
                      if (theme.dark !== (t === "Dark")) theme.toggle();
                    }}
                  >
                    {t === "Dark" ? <Moon /> : <Sun />}
                    {t}
                  </Button>
                ))}
              </div>
              <hr />
              <a className="link" href="/dashboard?legacy=1">
                Open classic dashboard <ArrowUpRight />
              </a>
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  state.mode ? <Auth /> : <Dashboard />,
);
