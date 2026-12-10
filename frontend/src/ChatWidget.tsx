import { FormEvent, useEffect, useRef, useState } from "react";

import { sendChat } from "./api";

interface Turn {
  role: "user" | "bot";
  text: string;
  sources?: string[];
  refused?: boolean;
  error?: boolean;
}

/** Embeddable chatbot widget: floating button plus chat panel. Self-contained, no router dependency. */
export default function ChatWidget({ title = "Ask Nordvale Bio" }: { title?: string }) {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([
    { role: "bot", text: "Hello! Ask me about our technology and offerings: OTI, reagents and services." },
  ]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [session, setSession] = useState<number | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [turns, open]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText("");
    setTurns((x) => [...x, { role: "user", text: t }]);
    setBusy(true);
    try {
      const r = await sendChat(session, t);
      if (r.session_id != null) setSession(r.session_id);
      const sources = (r.sources ?? []).map((s) => (typeof s === "string" ? s : (s.id ?? s.source_doc ?? "source")));
      setTurns((x) => [...x, { role: "bot", text: r.answer ?? r.text ?? "", sources, refused: r.refused ?? r.in_scope === false }]);
    } catch (err) {
      setTurns((x) => [...x, { role: "bot", text: `Sorry, I could not reach the team's server. (${(err as Error).message})`, error: true }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="cw-root">
      {open && (
        <div className="cw-panel" role="dialog" aria-label={title}>
          <div className="cw-head">
            <strong>{title}</strong>
            <button onClick={() => setOpen(false)} aria-label="Close chat">
              ×
            </button>
          </div>
          <div className="cw-body">
            {turns.map((t, i) => (
              <div key={i} className={`cw-msg ${t.role} ${t.refused ? "refused" : ""} ${t.error ? "err" : ""}`}>
                <div>{t.text}</div>
                {t.sources && t.sources.length > 0 && (
                  <div className="cw-src">
                    Sources:{" "}
                    {t.sources.map((s) => (
                      <span key={s}>{s}</span>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {busy && <div className="cw-msg bot">Typing…</div>}
            <div ref={end} />
          </div>
          <form className="cw-form" onSubmit={submit}>
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type your question" />
            <button disabled={busy || !text.trim()}>Send</button>
          </form>
        </div>
      )}
      <button className="cw-fab" onClick={() => setOpen(!open)} aria-label="Open chat">
        {open ? "×" : "Chat"}
      </button>
    </div>
  );
}
