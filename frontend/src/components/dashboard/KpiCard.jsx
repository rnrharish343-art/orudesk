import { Link } from 'react-router-dom';

/**
 * Reusable KPI summary card for the Dashboard.
 * Clicking the card navigates to its related workspace module.
 */
export function KpiCard({ label, value, meta, icon: Icon, to, highlight = false }) {
  return (
    <Link to={to} className={`stat-card stat-card-link ${highlight ? 'is-highlight' : ''}`}>
      <div className="stat-card-header">
        <span className="stat-card-label">{label}</span>
        <span className="stat-card-icon-wrap" aria-hidden="true">
          <Icon size={15} strokeWidth={1.9} />
        </span>
      </div>
      <div className="stat-card-value tabular-nums">{value}</div>
      {meta && <div className="stat-card-meta">{meta}</div>}
    </Link>
  );
}

export default KpiCard;
