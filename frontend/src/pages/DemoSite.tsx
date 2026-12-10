import ChatWidget, { openChat } from "../ChatWidget";

/**
 * Demo website for the chatbot (spec M7: "an embeddable widget on a demo CellarisBio-like page with fictional
 * branding"). The brand "Nordvale Bio" is made up; the product names and every statement on the page come from
 * the approved knowledge file the chatbot answers from, so the page and the chatbot never disagree.
 */
const OFFERINGS = [
  {
    id: "oti",
    name: "OTI",
    kind: "Project-based collaboration",
    text: "Each OTI project starts with a scoping call to define your research question and the readout.",
    ask: "How does an OTI project work?",
  },
  {
    id: "reagents",
    name: "MICRO-TAG® Reagents",
    kind: "Catalogue products for your own lab",
    text: "Order by email or with an institutional purchase order. Every reagent ships with a data sheet and a protocol.",
    ask: "How do I order MICRO-TAG Reagents?",
  },
  {
    id: "services",
    name: "MICRO-TAG® Services",
    kind: "Custom projects run for you",
    text: "Our team carries out the work on your behalf. Scope, timeline and quote are set out in a written proposal.",
    ask: "What are MICRO-TAG Services?",
  },
];

const STEPS = [
  { title: "Scoping", text: "A call to agree the research question and what you need to measure." },
  { title: "Experimental work", text: "Our team runs the agreed work." },
  { title: "Results review", text: "A written report, the processed data files and a review meeting with your team." },
];

export default function DemoSite() {
  return (
    <div className="demo">
      <div className="demo-ribbon">
        Demo page with fictional branding for the CellarisBio proof of concept. The chat answers only from the
        approved knowledge file.
      </div>
      <header className="demo-nav">
        <a className="demo-logo" href="#top">
          <span aria-hidden="true" /> Nordvale Bio
        </a>
        <nav aria-label="Site">
          <a href="#offerings">Offerings</a>
          <a href="#how">How projects run</a>
          <a href="#confidential">Confidentiality</a>
        </nav>
        <button className="demo-btn" onClick={() => openChat()}>
          Ask a question
        </button>
      </header>

      <main id="top">
        <section className="demo-hero">
          <div>
            <h1>Tools and projects for life-science research teams</h1>
            <p>
              We work with academic laboratories, biotech and pharmaceutical companies and contract research
              organisations. Run the work in your own lab, or let our team run it for you.
            </p>
            <div className="demo-cta">
              <button className="demo-btn primary" onClick={() => openChat("I'd like to request a consultation.")}>
                Request a free consultation
              </button>
              <button className="demo-btn" onClick={() => openChat()}>
                Ask the assistant
              </button>
            </div>
          </div>
        </section>

        <section className="demo-section" id="offerings">
          <h2>Three ways to work with us</h2>
          <div className="demo-offers">
            {OFFERINGS.map((o) => (
              <article className="demo-offer" key={o.id}>
                <span className="demo-kind">{o.kind}</span>
                <h3>{o.name}</h3>
                <p>{o.text}</p>
                <button className="demo-link" onClick={() => openChat(o.ask)}>
                  Ask about {o.name}
                </button>
              </article>
            ))}
          </div>
          <p className="demo-note">
            Running experiments in-house? Most teams choose MICRO-TAG® Reagents. Prefer us to run the work? Choose
            MICRO-TAG® Services or OTI.
          </p>
        </section>

        <section className="demo-section alt" id="how">
          <h2>How an OTI project runs</h2>
          <ol className="demo-steps">
            {STEPS.map((s) => (
              <li key={s.title}>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="demo-section" id="confidential">
          <div className="demo-split">
            <div>
              <h2>Confidential from the first conversation</h2>
              <p>
                We can sign a confidential disclosure agreement (CDA) before you share project details, on your
                template or ours. Under a standard services agreement, project results belong to you.
              </p>
            </div>
            <div className="demo-quote-card">
              <h3>Need a quote?</h3>
              <p>Quotes are prepared by our sales team after a short scoping discussion.</p>
              <button className="demo-btn primary" onClick={() => openChat("Can I get a quote for a project?")}>
                Start with a question
              </button>
            </div>
          </div>
        </section>
      </main>

      <footer className="demo-foot">
        <span>Nordvale Bio is a fictional brand used only for this demo.</span>
        <span>Contact details you share are used only to answer your request.</span>
      </footer>
      <ChatWidget />
    </div>
  );
}
