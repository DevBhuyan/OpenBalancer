import hljs from "highlight.js/lib/core";
import python from "highlight.js/lib/languages/python";
import bash from "highlight.js/lib/languages/bash";
import javascript from "highlight.js/lib/languages/javascript";
import { base } from "./data";
import { CopyButton } from "./shared";
import { useState } from "react";
hljs.registerLanguage("python", python);
hljs.registerLanguage("bash", bash);
hljs.registerLanguage("javascript", javascript);
const samples: Record<string, string> = {
  Python: `import os
from openai import OpenAI

client = OpenAI(
    base_url="${base}",
    api_key=os.environ["OPENBALANCER_API_KEY"],
)

response = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Hello!"}],
)
print(response.choices[0].message.content)`,
  cURL: `curl ${base}/chat/completions \\
  -H "Authorization: Bearer $OPENBALANCER_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'`,
  JavaScript: `import OpenAI from "openai";

const client = new OpenAI({
  baseURL: "${base}",
  apiKey: process.env.OPENBALANCER_API_KEY,
});

const response = await client.chat.completions.create({
  model: "auto",
  messages: [{role: "user", content: "Hello!"}],
});
console.log(response.choices[0].message.content);`,
  LiteLLM: `import os
from litellm import completion

response = completion(
    model="openai/auto",
    api_base="${base}",
    api_key=os.environ["OPENBALANCER_API_KEY"],
    messages=[{"role": "user", "content": "Hello!"}],
)
print(response.choices[0].message.content)`,
};
export function Quickstart() {
  const [lang, change] = useState("Python");
  const code = samples[lang],
    language =
      lang === "JavaScript"
        ? "javascript"
        : lang === "cURL"
          ? "bash"
          : "python";
  return (
    <section className="panel pad steps">
      <h2>1. Configure a provider</h2>
      <p>
        Add a key in <a href="#providers">Providers</a> to generate your
        OpenBalancer API key.
      </p>
      <h2>2. Set the environment variable</h2>
      <p>
        Store your <a href="#keys">OpenBalancer key</a> in{" "}
        <code>OPENBALANCER_API_KEY</code> on your server.
      </p>
      <h2>3. Send a request</h2>
      <div className="codebox">
        <header>
          {Object.keys(samples).map((l) => (
            <button
              key={l}
              className={l === lang ? "chosen" : ""}
              onClick={() => change(l)}
            >
              {l}
            </button>
          ))}
          <CopyButton text={code} />
        </header>
        <pre>
          <code
            dangerouslySetInnerHTML={{
              __html: hljs.highlight(code, { language }).value,
            }}
          />
        </pre>
      </div>
      <p>
        {
          {
            Python: "Install the SDK with pip install openai.",
            JavaScript: "Install the SDK with npm install openai.",
            LiteLLM: "Install LiteLLM with pip install litellm.",
            cURL: "Run in a terminal with curl installed.",
          }[lang]
        }
      </p>
    </section>
  );
}
