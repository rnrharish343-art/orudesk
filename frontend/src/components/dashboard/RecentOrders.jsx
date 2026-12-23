import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { Card, CardHeader, CardBody } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { formatINR } from '../../utils/formatters';

const ORDER_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'pending', label: 'Pending' },
  { id: 'confirmed', label: 'Confirmed' },
  { id: 'cancelled', label: 'Cancelled' },
];

const STATUS_BADGE_MAP = {
  pending: { label: 'Pending Review', variant: 'warning' },
  confirmed: { label: 'Confirmed', variant: 'success' },
  cancelled: { label: 'Cancelled', variant: 'neutral' },
};

/**
 * Displays recent retail orders with interactive status filtering.
 */
export function RecentOrders({ orders, businessId }) {
  const [activeFilter, setActiveFilter] = useState('all');

  useEffect(() => {
    setActiveFilter('all');
  }, [businessId]);

  const filteredOrders =
    activeFilter === 'all'
      ? orders
      : orders.filter((order) => order.status === activeFilter);

  return (
    <Card>
      <CardHeader
        title="Recent Orders"
        subtitle="Latest customer orders awaiting review or confirmed"
        action={
          <Link to="/orders" className="btn btn-ghost btn-sm">
            View all
            <ArrowRight size={14} />
          </Link>
        }
      />

      <div className="filter-tabs" role="tablist" aria-label="Filter recent orders by status">
        {ORDER_FILTERS.map((tab) => {
          const isActive = activeFilter === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              className={`filter-tab ${isActive ? 'is-active' : ''}`}
              onClick={() => setActiveFilter(tab.id)}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <CardBody className="card-body-flush">
        {filteredOrders.length === 0 ? (
          <div className="empty-state">
            <p className="empty-state-text">No {activeFilter} orders for this business.</p>
          </div>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Customer</th>
                  <th>Items</th>
                  <th>Payment</th>
                  <th className="text-right">Total</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {filteredOrders.map((order) => {
                  const statusInfo = STATUS_BADGE_MAP[order.status] || STATUS_BADGE_MAP.pending;
                  return (
                    <tr key={order.id}>
                      <td>
                        <Link to="/orders" className="order-id-link tabular-nums">
                          {order.id}
                        </Link>
                        <div className="table-subtext">{order.date}</div>
                      </td>
                      <td className="table-primary-cell">{order.customer}</td>
                      <td className="table-muted-cell">{order.itemsSummary}</td>
                      <td className="table-muted-cell">{order.payment}</td>
                      <td className="text-right table-amount tabular-nums">
                        {formatINR(order.amount)}
                      </td>
                      <td>
                        <Badge variant={statusInfo.variant} dot>
                          {statusInfo.label}
                        </Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default RecentOrders;
