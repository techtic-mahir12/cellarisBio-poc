import { Link, useNavigate } from "react-router-dom";

import { DealSummary, getDeals, STAGES } from "../api";
import { Chip, Page, pct, State, TierChip, TypeChip, useLoad } from "../ui";

export default function Pipeline() {
  const { data, error, loading, reload } = useLoad(getDeals, []);
  const nav = useNavigate();
  const deals = data ?? [];
  const byStage = (s: string) => deals.filter((d) => d.stage === s);
  const other = deals.filter((d) => !(STAGES as readonly string[]).includes(d.stage));

  const card = (d: DealSummary) => (
    <div
      key={d.id}
      className={`deal-card ${d.in_review ? "review" : ""}`}
      onClick={() => nav(`/deals/${d.id}`)}
      onKeyDown={(e) => e.key === "Enter" && nav(`/deals/${d.id}`)}
      role="link"
      tabIndex={0}
    >
      <div className="deal-name">{d.contact_name || d.organization || `Deal ${d.id}`}</div>
      {d.organization && d.contact_name && <div className="muted small">{d.organization}</div>}
      <div className="row wrap">
        <TypeChip t={d.deal_type} />
        <TierChip tier={d.tier} />
        {d.in_review && <Chip tone="amber">in review</Chip>}
        {d.ambiguous && <Chip tone="amber">ambiguous</Chip>}
      </div>
      <div className="small muted">
        Win chance <strong>{d.win_prob == null ? "not enough data" : pct(d.win_prob)}</strong>
      </div>
    </div>
  );

  return (
    <Page title="Pipeline" sub={`${deals.length} deals. A deal with an amber edge has a stage call waiting for a human look; open it to see the evidence.`}>
      <State loading={loading} error={error} onRetry={reload} empty={deals.length === 0} emptyText="No deals yet. Go to Workflows and press Run cycle to load the data.">
        <div className="board">
          {STAGES.map((s) => (
            <div className="column" key={s}>
              <div className="col-head">
                <span>{s}</span> <span className="count">{byStage(s).length}</span>
              </div>
              {byStage(s).map(card)}
              {byStage(s).length === 0 && <div className="muted small empty-col">No deals</div>}
            </div>
          ))}
        </div>
        {other.length > 0 && (
          <p className="muted small">
            {other.length} deals have an unrecognised stage: {other.map((d) => <Link key={d.id} to={`/deals/${d.id}`}>#{d.id} </Link>)}
          </p>
        )}
      </State>
    </Page>
  );
}
