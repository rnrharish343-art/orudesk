import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check } from 'lucide-react';
import { Card, CardHeader, CardBody } from '../ui/Card';
import { Badge } from '../ui/Badge';

/**
 * Displays products that are low on stock or out of stock.
 * Users can mark alerts as reviewed locally (demo behavior).
 */
export function LowStockAlerts({ items, businessId }) {
  const [reviewedIds, setReviewedIds] = useState([]);

  useEffect(() => {
    setReviewedIds([]);
  }, [businessId]);

  function toggleReviewed(itemId) {
    setReviewedIds((prev) =>
      prev.includes(itemId)
        ? prev.filter((id) => id !== itemId)
        : [...prev, itemId]
    );
  }

  const activeAlertCount = items.filter((item) => !reviewedIds.includes(item.id)).length;

  return (
    <Card>
      <CardHeader
        title="Low-Stock Alerts"
        subtitle={
          activeAlertCount > 0
            ? `${activeAlertCount} item${activeAlertCount === 1 ? '' : 's'} need attention`
            : 'All listed alerts reviewed'
        }
        action={
          <Link to="/inventory" className="btn btn-ghost btn-sm">
            Manage stock
            <ArrowRight size={14} />
          </Link>
        }
      />
      <CardBody className="card-body-flush">
        {items.length === 0 ? (
          <div className="empty-state">
            <p className="empty-state-text">Inventory levels look healthy.</p>
          </div>
        ) : (
          <div className="alert-list">
            {items.map((item) => {
              const isOut = item.status === 'out';
              const isReviewed = reviewedIds.includes(item.id);
              const fillPercent = Math.min(
                100,
                Math.round((item.stock / Math.max(item.threshold, 1)) * 100)
              );

              return (
                <div
                  key={item.id}
                  className={`alert-row ${isReviewed ? 'is-reviewed' : ''}`}
                >
                  <div className="alert-row-main">
                    <div className="alert-row-top">
                      <span className="alert-item-name truncate">{item.name}</span>
                      {isOut ? (
                        <Badge variant="accent">Out of stock</Badge>
                      ) : (
                        <Badge variant="warning">Low stock</Badge>
                      )}
                    </div>

                    <div className="alert-row-meta">
                      <span className="alert-sku">{item.sku}</span>
                      <span className="tabular-nums">
                        {item.stock} / {item.threshold} min
                      </span>
                    </div>

                    <div className="stock-meter" aria-hidden="true">
                      <div
                        className={`stock-meter-fill ${isOut ? 'is-out' : 'is-low'}`}
                        style={{ width: `${Math.max(fillPercent, isOut ? 0 : 8)}%` }}
                      />
                    </div>
                  </div>

                  <button
                    type="button"
                    className={`btn btn-sm ${isReviewed ? 'btn-ghost' : 'btn-secondary'}`}
                    onClick={() => toggleReviewed(item.id)}
                    aria-pressed={isReviewed}
                  >
                    {isReviewed && <Check size={13} />}
                    {isReviewed ? 'Reviewed' : 'Acknowledge'}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default LowStockAlerts;
