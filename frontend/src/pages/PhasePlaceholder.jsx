import { Link } from 'react-router-dom';
import { ArrowLeft, Check } from 'lucide-react';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { getNavItemByPath } from '../data/navigation';

export function PhasePlaceholder({ path }) {
  const item = getNavItemByPath(path);
  const Icon = item.icon;

  return (
    <Card>
      <div className="placeholder-shell">
        <div className="placeholder-icon-wrap">
          <Icon size={22} strokeWidth={1.85} />
        </div>

        <Badge variant="neutral" dot>
          Scheduled for Phase {item.phase}
        </Badge>

        <h2 className="placeholder-title" style={{ marginTop: 12 }}>
          {item.label}
        </h2>

        <p className="placeholder-desc">{item.description}</p>

        <div className="placeholder-features">
          {item.plannedFeatures.map((feature) => (
            <div key={feature} className="placeholder-feature">
              <Check size={14} style={{ color: 'var(--brand-crimson)', flexShrink: 0 }} />
              <span>{feature}</span>
            </div>
          ))}
        </div>

        <Link to="/" className="btn btn-secondary btn-sm">
          <ArrowLeft size={14} />
          Back to Phase 1 Overview
        </Link>
      </div>
    </Card>
  );
}

export default PhasePlaceholder;
