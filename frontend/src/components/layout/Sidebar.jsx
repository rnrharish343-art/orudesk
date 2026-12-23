import { NavLink, Link } from 'react-router-dom';
import { X, Settings } from 'lucide-react';
import { OruDeskLogo } from '../common/OruDeskLogo';
import { BusinessSelector } from './BusinessSelector';
import { NAV_GROUPS } from '../../data/navigation';
import { DEMO_USER } from '../../data/demoData';

function SidebarContent({
  collapsed = false,
  isMobile = false,
  businesses,
  selectedBusiness,
  onSelectBusiness,
  onToggleCollapse,
  onNavigate,
}) {
  const showLabels = !collapsed || isMobile;
  const handleBrandClick = (event) => {
    if (!isMobile && collapsed) {
      event.preventDefault();
      onToggleCollapse();
      return;
    }
    onNavigate?.();
  };

  return (
    <>
      <div className="sidebar-header">
        <Link
          to="/"
          className="sidebar-brand-link"
          onClick={handleBrandClick}
          aria-label={!isMobile && collapsed ? 'Open sidebar' : 'OruDesk Home'}
          title={!isMobile && collapsed ? 'Open sidebar' : undefined}
        >
          {showLabels ? (
            <OruDeskLogo variant="compact" height={26} />
          ) : (
            <OruDeskLogo variant="symbol" height={28} />
          )}
        </Link>

        {!isMobile && !collapsed && (
          <button
            type="button"
            className="sidebar-toggle-btn"
            onClick={onToggleCollapse}
            aria-label="Close sidebar"
            title="Close sidebar"
          >
            <X size={18} />
          </button>
        )}

        {isMobile && (
          <button
            type="button"
            className="mobile-drawer-close"
            onClick={onNavigate}
            aria-label="Close navigation menu"
          >
            <X size={18} />
          </button>
        )}
      </div>

      <BusinessSelector
        businesses={businesses}
        selectedBusiness={selectedBusiness}
        onSelectBusiness={onSelectBusiness}
        collapsed={!showLabels}
      />

      <nav className="sidebar-nav" aria-label="Primary navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.id} className="nav-group">
            <div className="nav-group-label" aria-hidden={!showLabels}>
              {group.label}
            </div>
            {group.items.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.path === '/'}
                  onClick={onNavigate}
                  title={!showLabels ? item.label : undefined}
                  className={({ isActive }) =>
                    `nav-item ${isActive ? 'is-active' : ''}`
                  }
                >
                  <Icon size={17} strokeWidth={1.85} className="nav-item-icon" />
                  {showLabels && (
                    <>
                      <span className="nav-item-label truncate">{item.label}</span>
                      {item.badge && <span className="nav-item-badge">{item.badge}</span>}
                    </>
                  )}
                </NavLink>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        {showLabels && (
          <div className="sidebar-demo-pill" title="Using local frontend shell data only">
            <span className="sidebar-demo-dot" aria-hidden="true" />
            <span className="truncate">Phase 1 · Demo Shell</span>
          </div>
        )}

        <Link
          to="/settings"
          className="sidebar-profile-btn"
          onClick={onNavigate}
          title={!showLabels ? `${DEMO_USER.name} (${DEMO_USER.role})` : undefined}
        >
          <span className="user-avatar" aria-hidden="true">
            {DEMO_USER.initials}
          </span>
          {showLabels && (
            <>
              <span className="profile-text">
                <span className="profile-name truncate">{DEMO_USER.name}</span>
                <span className="profile-role truncate">{DEMO_USER.role}</span>
              </span>
              <Settings size={14} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
            </>
          )}
        </Link>
      </div>
    </>
  );
}

export function Sidebar({
  collapsed,
  mobileOpen,
  onToggleCollapse,
  onCloseMobile,
  businesses,
  selectedBusiness,
  onSelectBusiness,
}) {
  return (
    <>
      <aside
        className={`sidebar ${collapsed ? 'is-collapsed' : ''}`}
        aria-label="Workspace sidebar"
      >
        <SidebarContent
          collapsed={collapsed}
          businesses={businesses}
          selectedBusiness={selectedBusiness}
          onSelectBusiness={onSelectBusiness}
          onToggleCollapse={onToggleCollapse}
        />
      </aside>

      {mobileOpen && (
        <>
          <div
            className="mobile-backdrop"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside
            className="mobile-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Mobile navigation"
          >
            <SidebarContent
              isMobile
              businesses={businesses}
              selectedBusiness={selectedBusiness}
              onSelectBusiness={onSelectBusiness}
              onNavigate={onCloseMobile}
            />
          </aside>
        </>
      )}
    </>
  );
}

export default Sidebar;
