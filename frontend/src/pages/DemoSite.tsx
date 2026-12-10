import ChatWidget from "../ChatWidget";

/** Fictional marketing page ("Nordvale Bio", not a real company) hosting the embeddable widget. */
export default function DemoSite() {
  return (
    <div className="demo">
      <header className="demo-nav">
        <strong>Nordvale Bio</strong>
        <nav>
          <span>Technology</span>
          <span>Reagents</span>
          <span>Services</span>
          <span>Contact</span>
        </nav>
        <span className="syn-badge">SYNTHETIC DEMO PAGE</span>
      </header>
      <section className="demo-hero">
        <h1>Gentler cell tools for ambitious science</h1>
        <p>Fictional demo brand. Open-top imaging, validated reagents and custom services for life-science teams.</p>
        <button className="btn primary">Request a conversation</button>
      </section>
      <section className="demo-cards">
        <div className="card">
          <h3>Open-top imaging (OTI)</h3>
          <p>Observe live samples without sealed chambers.</p>
        </div>
        <div className="card">
          <h3>Reagents</h3>
          <p>Ready-to-use kits for reproducible assays.</p>
        </div>
        <div className="card">
          <h3>Services</h3>
          <p>Project support from pilot to publication.</p>
        </div>
      </section>
      <footer className="demo-foot">Fictional branding for a proof of concept. No real company.</footer>
      <ChatWidget />
    </div>
  );
}
