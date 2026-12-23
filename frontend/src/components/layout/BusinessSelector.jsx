import { useState } from 'react';
import { ChevronsUpDown, Check } from 'lucide-react';
import { Dropdown } from '../ui/Dropdown';

/**
 * Sidebar business switcher dropdown.
 * Shows the active store and lets the user switch between demo workspaces.
 */
export function BusinessSelector({
  businesses,
  selectedBusiness,
  onSelectBusiness,
  collapsed = false,
}) {
  const [isOpen, setIsOpen] = useState(false);

  function handleSelect(business) {
    onSelectBusiness(business);
    setIsOpen(false);
  }

  return (
    <div className="sidebar-business-wrap">
      <Dropdown
        isOpen={isOpen}
        onClose={() => setIsOpen(false)}
        align="left"
        fullWidth={!collapsed}
        trigger={
          <button
            type="button"
            className="business-selector"
            onClick={() => setIsOpen((prev) => !prev)}
            aria-haspopup="menu"
            aria-expanded={isOpen}
            title={collapsed ? selectedBusiness.name : undefined}
          >
            <span className="business-avatar" aria-hidden="true">
              {selectedBusiness.initials}
            </span>
            {!collapsed && (
              <>
                <span className="business-info">
                  <span className="business-name truncate">{selectedBusiness.name}</span>
                  <span className="business-meta truncate">{selectedBusiness.location}</span>
                </span>
                <ChevronsUpDown size={14} className="business-chevron" />
              </>
            )}
          </button>
        }
      >
        <div className="dropdown-header">
          <div className="dropdown-title">Switch business</div>
          <div className="dropdown-subtitle">Demo workspace selector</div>
        </div>

        {businesses.map((business) => {
          const isSelected = business.id === selectedBusiness.id;
          return (
            <button
              key={business.id}
              type="button"
              className={`dropdown-item ${isSelected ? 'is-selected' : ''}`}
              onClick={() => handleSelect(business)}
            >
              <span
                className="business-avatar"
                style={{ width: 24, height: 24, fontSize: '0.66rem' }}
                aria-hidden="true"
              >
                {business.initials}
              </span>
              <span style={{ flex: 1, minWidth: 0 }}>
                <span className="truncate" style={{ display: 'block', lineHeight: 1.2 }}>
                  {business.name}
                </span>
                <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                  {business.location}
                </span>
              </span>
              {isSelected && <Check size={14} style={{ color: 'var(--brand-crimson)' }} />}
            </button>
          );
        })}
      </Dropdown>
    </div>
  );
}

export default BusinessSelector;
