import {
  ShoppingBag,
  AlertTriangle,
  Sparkles,
  CheckCircle2,
  PackagePlus,
} from 'lucide-react';
import { Card, CardHeader, CardBody } from '../ui/Card';

const ACTIVITY_ICON_MAP = {
  order: { icon: ShoppingBag, className: 'is-order' },
  stock: { icon: AlertTriangle, className: 'is-stock' },
  ai: { icon: Sparkles, className: 'is-ai' },
  confirmed: { icon: CheckCircle2, className: 'is-confirmed' },
  product: { icon: PackagePlus, className: 'is-product' },
};

/**
 * Vertical timeline showing recent store events.
 */
export function ActivityTimeline({ events }) {
  return (
    <Card>
      <CardHeader
        title="Business Activity"
        subtitle="Recent orders, stock changes, and AI replies"
      />
      <CardBody>
        <div className="activity-timeline">
          {events.map((event, index) => {
            const config = ACTIVITY_ICON_MAP[event.type] || ACTIVITY_ICON_MAP.order;
            const Icon = config.icon;
            const isLast = index === events.length - 1;

            return (
              <div key={event.id} className="activity-item">
                <div className="activity-rail" aria-hidden="true">
                  <span className={`activity-icon ${config.className}`}>
                    <Icon size={13} strokeWidth={2} />
                  </span>
                  {!isLast && <span className="activity-line" />}
                </div>

                <div className="activity-body">
                  <div className="activity-top">
                    <span className="activity-title">{event.title}</span>
                    <span className="activity-time">{event.time}</span>
                  </div>
                  <p className="activity-detail">{event.detail}</p>
                </div>
              </div>
            );
          })}
        </div>
      </CardBody>
    </Card>
  );
}

export default ActivityTimeline;
