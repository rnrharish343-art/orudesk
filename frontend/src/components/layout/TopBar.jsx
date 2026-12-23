import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  PanelLeft,
  Search,
  Bell,
  ChevronRight,
  Settings,
  User,
  Plug,
  LogOut,
  CheckCheck,
} from 'lucide-react';
import { Dropdown } from '../ui/Dropdown';
import { ThemeToggle } from '../ui/ThemeToggle';
import { DEMO_USER, DEMO_NOTIFICATIONS } from '../../data/demoData';

export function TopBar({
  currentNav,
  selectedBusiness,
  onOpenMobileMenu,
  onOpenSearch,
}) {
  const navigate = useNavigate();
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [notifications, setNotifications] = useState(DEMO_NOTIFICATIONS);

  const unreadCount = notifications.filter((n) => n.unread).length;

  const markAllRead = () => {
    setNotifications((prev) => prev.map((item) => ({ ...item, unread: false })));
  };

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="mobile-menu-btn"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          title="Toggle sidebar"
        >
          <PanelLeft size={18} />
        </button>

        <div className="topbar-heading">
          <div className="topbar-breadcrumbs">
            <span className="truncate">{currentNav.section}</span>
            <ChevronRight size={12} className="topbar-breadcrumb-sep" aria-hidden="true" />
            <span className="truncate" style={{ color: 'var(--text-secondary)' }}>
              {currentNav.label}
            </span>
          </div>
          <h1 className="topbar-title truncate">{currentNav.label}</h1>
        </div>
      </div>

      <div className="topbar-right">
        {/* Global Search Trigger */}
        <button
          type="button"
          className="search-trigger"
          onClick={onOpenSearch}
          aria-label="Open global search"
        >
          <Search size={14} strokeWidth={2} />
          <span className="search-trigger-text">Search OruDesk…</span>
          <span className="kbd">Ctrl K</span>
        </button>

        {/* Notifications */}
        <Dropdown
          isOpen={notifOpen}
          onClose={() => setNotifOpen(false)}
          wide
          trigger={
            <button
              type="button"
              className="icon-btn"
              onClick={() => {
                setNotifOpen((prev) => !prev);
                setProfileOpen(false);
              }}
              aria-label="Notifications"
              aria-expanded={notifOpen}
              title="Notifications"
            >
              <Bell size={16} strokeWidth={1.9} />
              {unreadCount > 0 && <span className="notif-dot" aria-hidden="true" />}
            </button>
          }
        >
          <div
            className="dropdown-header"
            style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
          >
            <div>
              <div className="dropdown-title">Notifications</div>
              <div className="dropdown-subtitle">
                {unreadCount > 0 ? `${unreadCount} unread` : 'All caught up'}
              </div>
            </div>
            {unreadCount > 0 && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={markAllRead}
                style={{ fontSize: '0.72rem', height: 26, padding: '0 8px' }}
              >
                <CheckCheck size={13} />
                Mark read
              </button>
            )}
          </div>

          {notifications.map((item) => (
            <div
              key={item.id}
              style={{
                padding: '9px 10px',
                borderRadius: 'var(--radius-sm)',
                backgroundColor: item.unread ? 'var(--bg-subtle)' : 'transparent',
                marginBottom: 2,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 8,
                  marginBottom: 2,
                }}
              >
                <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                  {item.title}
                </span>
                <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)', flexShrink: 0 }}>
                  {item.time}
                </span>
              </div>
              <p style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', lineHeight: 1.4 }}>
                {item.description}
              </p>
            </div>
          ))}
        </Dropdown>

        {/* Theme Switch */}
        <ThemeToggle />

        {/* User Profile Menu */}
        <Dropdown
          isOpen={profileOpen}
          onClose={() => setProfileOpen(false)}
          trigger={
            <button
              type="button"
              className="topbar-profile-trigger"
              onClick={() => {
                setProfileOpen((prev) => !prev);
                setNotifOpen(false);
              }}
              aria-label="User profile menu"
              aria-expanded={profileOpen}
            >
              <span className="user-avatar user-avatar-sm" aria-hidden="true">
                {DEMO_USER.initials}
              </span>
              <span
                className="topbar-profile-name"
                style={{
                  fontSize: '0.8rem',
                  fontWeight: 500,
                  color: 'var(--text-primary)',
                  paddingRight: 2,
                }}
              >
                {DEMO_USER.name.split(' ')[0]}
              </span>
            </button>
          }
        >
          <div className="dropdown-header">
            <div className="dropdown-title">{DEMO_USER.name}</div>
            <div className="dropdown-subtitle">{DEMO_USER.email}</div>
            <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: 4 }}>
              Workspace: {selectedBusiness.name}
            </div>
          </div>

          <button
            type="button"
            className="dropdown-item"
            onClick={() => {
              navigate('/settings');
              setProfileOpen(false);
            }}
          >
            <User size={15} />
            Account Profile
          </button>
          <button
            type="button"
            className="dropdown-item"
            onClick={() => {
              navigate('/integrations');
              setProfileOpen(false);
            }}
          >
            <Plug size={15} />
            Integrations
          </button>
          <button
            type="button"
            className="dropdown-item"
            onClick={() => {
              navigate('/settings');
              setProfileOpen(false);
            }}
          >
            <Settings size={15} />
            Workspace Settings
          </button>
          <div className="dropdown-divider" />
          <button
            type="button"
            className="dropdown-item is-danger"
            onClick={() => setProfileOpen(false)}
            title="Authentication will be connected with FastAPI backend"
          >
            <LogOut size={15} />
            Sign out (auth pending)
          </button>
        </Dropdown>
      </div>
    </header>
  );
}

export default TopBar;
