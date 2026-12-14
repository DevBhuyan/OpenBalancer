import { useState, useRef } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Github,
  Sun,
  Moon,
  Check,
  Copy,
  Server,
  Eye,
  EyeOff,
  X,
} from "lucide-react";
import * as Dialog from "@radix-ui/react-dialog";
import { Button } from "./components/ui/button";
import { access, state } from "./data";
import groq from "@lobehub/icons-static-svg/icons/groq.svg";
import nvidia from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import mistral from "@lobehub/icons-static-svg/icons/mistral-color.svg";
import cloudflare from "@lobehub/icons-static-svg/icons/cloudflare-color.svg";
import gemini from "@lobehub/icons-static-svg/icons/gemini-color.svg";
import openrouter from "@lobehub/icons-static-svg/icons/openrouter.svg";
import cerebras from "@lobehub/icons-static-svg/icons/cerebras-color.svg";
import anthropic from "@lobehub/icons-static-svg/icons/claude-color.svg";
import huggingface from "@lobehub/icons-static-svg/icons/huggingface-color.svg";
import siliconflow from "@lobehub/icons-static-svg/icons/siliconcloud-color.svg";
import cohere from "@lobehub/icons-static-svg/icons/cohere-color.svg";
export const logos: Record<string, string> = {
  groq,
  nvidia,
  mistral,
  cloudflare,
  gemini,
  openrouter,
  cerebras,
  anthropic,
  huggingface,
  siliconflow,
  cohere,
};
export function Logo({ id }: { id: string }) {
  return (
    <span className={"logo " + id}>
      {logos[id] ? <img alt="" src={logos[id]} /> : <Server />}
    </span>
  );
}
export function HeaderLinks() {
  return (
    <>
      <a
        className="link"
        href="/docs"
        target="_blank"
        rel="noreferrer"
        title="API docs"
      >
        <BookOpen />
        API docs
        <ArrowUpRight />
      </a>
      <a
        className="link"
        href="https://github.com/DevBhuyan/OpenBalancer"
        target="_blank"
        rel="noopener noreferrer"
        title="Contribute on GitHub"
      >
        <Github />
        Contribute
      </a>
    </>
  );
}

export function Brand() {
  return (
    <a href="/dashboard" className="brand">
      <img src="/brand/android-chrome-192x192.png" alt="" />
      OpenBalancer
    </a>
  );
}
export function useTheme() {
  const [dark, setDark] = useState(
    document.documentElement.dataset.theme !== "light",
  );
  function toggle() {
    const t = dark ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    localStorage.setItem("ob-theme", t);
    setDark(!dark);
  }
  return {
    dark,
    toggle,
    button: (
      <Button
        size="icon"
        variant="ghost"
        title={dark ? "Switch to light theme" : "Switch to dark theme"}
        onClick={toggle}
      >
        {dark ? <Sun /> : <Moon />}
      </Button>
    ),
  };
}
export function CopyButton({
  text,
  label,
}: {
  text: string | (() => Promise<string>);
  label?: string;
}) {
  const [msg, set] = useState("");
  const timer = useRef<number>(0);
  return (
    <Button
      type="button"
      variant="ghost"
      size={label ? "sm" : "icon"}
      title={msg || label || "Copy"}
      aria-label={msg || label || "Copy"}
      onClick={async () => {
        try {
          if (
            typeof text === "function" &&
            window.ClipboardItem &&
            navigator.clipboard?.write
          ) {
            await navigator.clipboard.write([
              new ClipboardItem({
                "text/plain": text().then(
                  (value) => new Blob([value], { type: "text/plain" }),
                ),
              }),
            ]);
          } else
            await navigator.clipboard.writeText(
              typeof text === "string" ? text : await text(),
            );
          set("Copied");
        } catch {
          set("Copy failed");
        }
        clearTimeout(timer.current);
        timer.current = window.setTimeout(() => set(""), 2200);
      }}
    >
      {msg === "Copied" ? <Check className="success" /> : <Copy />}
      {label ? (
        msg || label
      ) : msg ? (
        <span role="status" className="copied">
          {msg}
        </span>
      ) : null}
    </Button>
  );
}
export function Masked() {
  const [key, set] = useState(""),
    [err, error] = useState("");
  if (!state.key?.available)
    return (
      <span className="muted">
        {state.key
          ? "Regenerate to enable key access"
          : "Add a provider to generate a key"}
      </span>
    );
  return (
    <>
      <div className={key ? "secret revealed" : "secret"}>
        <code>{key || "obk_••••••••••••••••••••••••"}</code>
        <Button
          variant="ghost"
          size="icon"
          title={key ? "Hide key" : "Reveal key"}
          onClick={async () => {
            try {
              error("");
              set(key ? "" : await access());
            } catch {
              error("Key unavailable");
            }
          }}
        >
          {key ? <EyeOff /> : <Eye />}
        </Button>
        <CopyButton text={access} />
      </div>
      {err && <p role="alert">{err}</p>}
    </>
  );
}
export function Modal({
  title,
  description,
  close,
  children,
}: {
  title: string;
  description: string;
  close: () => void;
  children: React.ReactNode;
}) {
  return (
    <Dialog.Root open onOpenChange={(v) => !v && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="scrim" />
        <Dialog.Content className="modal panel">
          <Dialog.Title>{title}</Dialog.Title>
          <Dialog.Description>{description}</Dialog.Description>
          <Dialog.Close asChild>
            <Button
              variant="ghost"
              size="icon"
              className="absolute top-4 right-4"
              title="Close"
            >
              <X />
            </Button>
          </Dialog.Close>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
