import { Link, useOutletContext } from 'react-router-dom';
import {
  Package,
  IndianRupee,
  ShoppingBag,
  MessageSquareText,
  ArrowRight,
} from 'lucide-react';
import { Card, CardHeader, CardBody } from '../components/ui/Card';

const OVERVIEW_STATS = [
  { label: 'Total Products', value: '—', icon: Package },
  { label: 'Inventory Value', value: '—', icon: IndianRupee },
  { label: 'Pending Orders', value: '—', icon: ShoppingBag },
  { label: 'Customer Enquiries', value: '—', icon: MessageSquareText },
];

export function Dashboard() {
  const { selectedBusiness } = useOutletContext();

  return (
    <div>
      <div className="page-header">
        <div>
          <h2 className="page-title">Dashboard</h2>
          <p className="page-description">
            {selectedBusiness.name} · {selectedBusiness.location}
          </p>
        </div>

        <div className="page-actions">
          <Link to="/products" className="btn btn-secondary">
            Products
          </Link>
          <Link to="/inbox" className="btn btn-primary">
            Open Inbox
            <ArrowRight size={15} />
          </Link>
        </div>
      </div>

      {/* Overview Stats */}
      <div className="grid-4" style={{ marginBottom: 16 }}>
        {OVERVIEW_STATS.map((stat) => {
          const Icon = stat.icon;
          return (
            <div key={stat.label} className="stat-card">
              <div className="stat-card-header">
                <span className="stat-card-label">{stat.label}</span>
                <Icon size={16} className="stat-card-icon" aria-hidden="true" />
              </div>
              <div className="stat-card-value tabular-nums">{stat.value}</div>
            </div>
          );
        })}
      </div>

      {/* Recent Activity */}
      <div className="grid-2">
        <Card>
          <CardHeader
            title="Recent Orders"
            action={
              <Link to="/orders" className="btn btn-ghost btn-sm">
                View all
                <ArrowRight size={14} />
              </Link>
            }
          />
          <CardBody>
            <div className="empty-state">
              <ShoppingBag size={20} className="empty-state-icon" aria-hidden="true" />
              <p className="empty-state-text">No orders to display yet.</p>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Recent Conversations"
            action={
              <Link to="/inbox" className="btn btn-ghost btn-sm">
                Open inbox
                <ArrowRight size={14} />
              </Link>
            }
          />
          <CardBody>
            <div className="empty-state">
              <MessageSquareText size={20} className="empty-state-icon" aria-hidden="true" />
              <p className="empty-state-text">No conversations to display yet.</p>
            </div>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

export default Dashboard;
