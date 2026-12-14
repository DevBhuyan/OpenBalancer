import { useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Eye,
  EyeOff,
  Mail,
  LockKeyhole,
  ArrowUpRight,
} from "lucide-react";
import { Brand, useTheme, logos } from "./shared";
import { Button } from "./components/ui/button";
import { state } from "./data";

// Bundles of optical paths converge on the router. All geometry scales together.
export function Flow() {
  const nodes: [string, number, number, string][] = [
    ["gemini", 169, 53, "#47a8ff"],
    ["mistral", 66, 133, "#9c7dff"],
    ["anthropic", 126, 217, "#bc74ff"],
    ["huggingface", 63, 303, "#697aff"],
    ["nvidia", 179, 381, "#3acaec"],
  ];
  return (
    <svg className="flow" viewBox="0 0 700 430" aria-hidden="true">
      <defs>
        <radialGradient id="halo">
          <stop stopColor="#9278ff" stopOpacity=".6" />
          <stop offset="1" stopColor="#6247f5" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="tile" x2="0" y2="1">
          <stop stopColor="#242641" />
          <stop offset="1" stopColor="#101226" />
        </linearGradient>
        <filter id="glow" x="-50%" y="-70%" width="200%" height="240%">
          <feGaussianBlur stdDeviation="5" />
        </filter>
      </defs>
      <circle cx="443" cy="217" r="180" fill="url(#halo)" />
      {[76, 101, 136].map((r) => (
        <circle
          key={r}
          cx="443"
          cy="217"
          r={r}
          fill="none"
          stroke="#c7bfff"
          strokeOpacity=".18"
          strokeDasharray={r === 136 ? "2 6" : undefined}
        />
      ))}
      {nodes.map(([id, x, y, color], i) => {
        const path = (d: number) =>
          "M" +
          x +
          " " +
          y +
          " C" +
          (x + 170) +
          " " +
          (y + d) +
          " 302 " +
          (217 + d) +
          " 443 217 S640 " +
          (216 + d * 2) +
          " 810 " +
          (216 + d * 4);
        return (
          <g key={id}>
            <path
              d={path(0)}
              fill="none"
              stroke={color}
              filter="url(#glow)"
              strokeWidth="6"
              opacity=".6"
            />
            {Array.from({ length: 21 }, (_, j) => (
              <path
                key={j}
                d={path((j - 10) * 2.2)}
                fill="none"
                stroke={j === 10 ? "#f3ecff" : color}
                strokeWidth={j === 10 ? 1.5 : 0.62}
                opacity={j === 10 ? 1 : 0.4}
              />
            ))}
            <circle r="3.2" fill="white">
              {!window.matchMedia("(prefers-reduced-motion: reduce)")
                .matches && (
                <animateMotion
                  dur={4 + i * 0.6 + "s"}
                  begin={-i * 1.43 + "s"}
                  repeatCount="indefinite"
                  path={path(0)}
                />
              )}
            </circle>
            <rect
              x={x - 31}
              y={y - 31}
              width="62"
              height="62"
              rx="17"
              fill="url(#tile)"
              stroke="#55527a"
            />
            <image
              href={logos[id]}
              x={x - 17}
              y={y - 17}
              width="34"
              height="34"
            />
          </g>
        );
      })}
      <circle
        cx="443"
        cy="217"
        r="62"
        fill="#17172b"
        stroke="#a599ff"
        strokeWidth="2"
      />
      <clipPath id="round">
        <circle cx="443" cy="217" r="51" />
      </clipPath>
      <image
        href="/brand/android-chrome-192x192.png"
        x="392"
        y="166"
        width="102"
        height="102"
        clipPath="url(#round)"
      />
    </svg>
  );
}
export function Auth() {
  const theme = useTheme();
  const [signup, change] = useState(state.mode === "signup"),
    [visible, show] = useState(false),
    [busy, set] = useState(false),
    [error, report] = useState(state.error);
  return (
    <main className="auth">
      <header>
        <Brand />
        <div className="flex items-center gap-4">
          <a className="link" href="/docs" target="_blank" rel="noreferrer">
            <BookOpen />
            API docs
            <ArrowUpRight />
          </a>
          {theme.button}
        </div>
      </header>
      <div className="auth-body">
        <section className="intro">
          <h1>
            One endpoint.
            <br />
            <span>Every model.</span>
          </h1>
          <p>
            Connect your AI providers and route requests through a single
            OpenAI-compatible API.
          </p>
          <Flow />
        </section>
        <section className="auth-form panel">
          <h1>{signup ? "Create your account" : "Welcome back"}</h1>
          <p>
            {signup
              ? "Get started with OpenBalancer."
              : "Sign in to your OpenBalancer account."}
          </p>
          <form
            key={String(signup)}
            action={signup ? "/register" : "/login"}
            method="post"
            onSubmit={() => set(true)}
          >
            {error && <div role="alert">{error}</div>}
            <label>
              Email address
              <div className="field">
                <Mail />
                <input
                  type="email"
                  name="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                  required
                />
              </div>
            </label>
            <label>
              Password
              <div className="field">
                <LockKeyhole />
                <input
                  type={visible ? "text" : "password"}
                  name="password"
                  required
                  minLength={signup ? 8 : undefined}
                  autoComplete={signup ? "new-password" : "current-password"}
                  placeholder={
                    signup ? "At least 8 characters" : "Enter your password"
                  }
                />
                <Button
                  type="button"
                  title={visible ? "Hide password" : "Show password"}
                  variant="ghost"
                  size="icon"
                  onClick={() => show(!visible)}
                >
                  {visible ? <EyeOff /> : <Eye />}
                </Button>
              </div>
            </label>
            <Button className="w-full h-12" disabled={busy}>
              {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}
              <ArrowRight />
            </Button>
          </form>
          <footer>
            {signup ? "Already have an account?" : "Don’t have an account?"}{" "}
            <button
              onClick={() => {
                change(!signup);
                report("");
                show(false);
              }}
            >
              {signup ? "Sign in" : "Create account"}
            </button>
          </footer>
        </section>
      </div>
    </main>
  );
}
