import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, ArrowRight, Sun, Moon } from 'lucide-react';
import { ALL_NAV_ITEMS } from '../../data/navigation';
import { useTheme } from '../../context/ThemeContext';

export function GlobalSearch({ isOpen, onClose }) {
  const navigate = useNavigate();
  const { isDark, toggleTheme } = useTheme();
  const [query, setQuery] = useState('');
  const inputRef = useRef(null);

  useEffect(() => {
    if (!isOpen) {
      setQuery('');
      return undefined;
    }

    const timer = setTimeout(() => {
      inputRef.current?.focus();
    }, 30);

    const handleKey = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    document.addEventListener('keydown', handleKey);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('keydown', handleKey);
    };
  }, [isOpen, onClose]);

  const filteredItems = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return ALL_NAV_ITEMS;
    return ALL_NAV_ITEMS.filter(
      (item) =>
        item.label.toLowerCase().includes(term) ||
        item.section.toLowerCase().includes(term) ||
        item.description.toLowerCase().includes(term)
    );
  }, [query]);

  if (!isOpen) return null;

  const handleSelectRoute = (path) => {
    navigate(path);
    onClose();
  };

  return (
    <div
      className="modal-backdrop"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Global search"
    >
      <div className="command-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="command-input-row">
          <Search size={16} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
          <input
            ref={inputRef}
            type="text"
            className="command-input"
            placeholder="Jump to a page or action…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button type="button" className="kbd" onClick={onClose}>
            Esc
          </button>
        </div>

        <div className="command-list">
          <div className="command-section-label">Navigation</div>
          {filteredItems.length > 0 ? (
            filteredItems.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.path}
                  type="button"
                  className="command-item"
                  onClick={() => handleSelectRoute(item.path)}
                >
                  <span className="command-item-left">
                    <Icon size={16} style={{ color: 'var(--text-muted)' }} />
                    <span>{item.label}</span>
                  </span>
                  <span
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      fontSize: '0.72rem',
                      color: 'var(--text-muted)',
                    }}
                  >
                    <span>Phase {item.phase}</span>
                    <ArrowRight size={13} />
                  </span>
                </button>
              );
            })
          ) : (
            <div className="dropdown-empty">No matching pages found for &ldquo;{query}&rdquo;.</div>
          )}

          <div className="command-section-label" style={{ marginTop: 8 }}>
            Preferences
          </div>
          <button
            type="button"
            className="command-item"
            onClick={() => {
              toggleTheme();
              onClose();
            }}
          >
            <span className="command-item-left">
              {isDark ? (
                <Sun size={16} style={{ color: 'var(--text-muted)' }} />
              ) : (
                <Moon size={16} style={{ color: 'var(--text-muted)' }} />
              )}
              <span>Switch to {isDark ? 'Light' : 'Dark'} theme</span>
            </span>
            <ArrowRight size={13} style={{ color: 'var(--text-muted)' }} />
          </button>
        </div>

        <div className="command-footer">
          <span>OruDesk Workspace Search</span>
          <span>Entity search (products, orders, customers) arrives in later phases</span>
        </div>
      </div>
    </div>
  );
}

export default GlobalSearch;
