import { FormEvent, useEffect, useRef, useState } from "react";

import { sendChat } from "./api";

interface Turn {
  role: "user" | "bot";
  text: string;
  sources?: string[];
  refused?: boolean;
  error?: boolean;
}

const OPEN_EVENT = "demo-chat:open";
const SUGGESTIONS = ["What is OTI?", "How do I order MICRO-TAG Reagents?", "Can you sign a CDA?"];

/** Opens the widget from anywhere on the page, optionally sending a first question. */
export function openChat(question?: string) {
  window.dispatchEvent(new CustomEvent(OPEN_EVENT, { detail: question ?? null }));
}

/** Embeddable chatbot widget: a floating button and a chat panel. Self-contained, no router dependency. */
export default function ChatWidget({ title = "Ask our team" }: { title?: string }) {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([
    {
      role: "bot",
      text: "Hello. I can answer questions about OTI, MICRO-TAG® Reagents and MICRO-TAG® Services. For prices or custom projects I will pass you to the team.",
    },
  ]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [session, setSession] = useState<number | null>(null);
  const body = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const sessionRef = useRef<number | null>(null);
  sessionRef.current = session;

  useEffect(() => {
    // scroll only the conversation, never the host page
    if (body.current) body.current.scrollTop = body.current.scrollHeight;
  }, [turns, open, busy]);

  const ask = async (q: string) => {
    const t = q.trim();
    if (!t || busy) return;
    setText("");
    setTurns((x) => [...x, { role: "user", text: t }]);
    setBusy(true);
    try {
      const r = await sendChat(sessionRef.current, t);
      if (r.session_id != null) setSession(r.session_id);
      const sources = (r.sources ?? []).map((s) => (typeof s === "string" ? s : (s.id ?? s.source_doc ?? "source")));
      setTurns((x) => [...x, { role: "bot", text: r.answer ?? r.text ?? "", sources, refused: r.refused ?? r.in_scope === false }]);
    } catch (err) {
      setTurns((x) => [
        ...x,
        { role: "bot", text: `The assistant is not reachable right now. Please try again in a moment. (${(err as Error).message})`, error: true },
      ]);
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  };

  useEffect(() => {
    const onOpen = (e: Event) => {
      setOpen(true);
      const q = (e as CustomEvent<string | null>).detail;
      if (q) void ask(q);
      else setTimeout(() => input.current?.focus(), 0);
    };
    window.addEventListener(OPEN_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_EVENT, onOpen);
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(text);
  };
  const started = turns.some((t) => t.role === "user");

  return (
    <div className="cw-root">
      {open && (
        <div className="cw-panel" role="dialog" aria-label={title}>
          <div className="cw-head">
            <div>
              <strong>{title}</strong>
              <span>Answers come from our approved product information</span>
            </div>
            <button onClick={() => setOpen(false)} aria-label="Close chat">
              ×
            </button>
          </div>
          <div className="cw-body" aria-live="polite" ref={body}>
            {turns.map((t, i) => (
              <div key={i} className={`cw-msg ${t.role} ${t.refused ? "refused" : ""} ${t.error ? "err" : ""}`}>
                <div>{t.text}</div>
              </div>
            ))}
            {!started && (
              <div className="cw-suggest">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => void ask(s)}>
                    {s}
                  </button>
                ))}
              </div>
            )}
            {busy && (
              <div className="cw-msg bot cw-typing" aria-label="The assistant is typing">
                <i />
                <i />
                <i />
              </div>
            )}
          </div>
          <form className="cw-form" onSubmit={submit}>
            <input
              ref={input}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Type your question"
              aria-label="Your question"
            />
            <button disabled={busy || !text.trim()}>Send</button>
          </form>
        </div>
      )}
      <button
        className={`cw-fab ${open ? "is-open" : ""}`}
        onClick={() => {
          setOpen(!open);
          if (!open) setTimeout(() => input.current?.focus(), 0); // ready to type straight away
        }}
        aria-label={open ? "Close chat" : "Open chat"}
      >
        {open ? (
          "×"
        ) : (
          <>
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
              <path
                d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4h0A2.5 2.5 0 0 1 4 13.5z"
                fill="currentColor"
              />
            </svg>
            Ask us
          </>
        )}
      </button>
    </div>
  );
}
