import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { GlobalSearch } from './GlobalSearch';
import { useLocalStorage } from '../../hooks/useLocalStorage';
import { getNavItemByPath } from '../../data/navigation';
import { DEMO_BUSINESSES } from '../../data/demoData';

export function AppShell() {
  const location = useLocation();
  const [sidebarCollapsed, setSidebarCollapsed] = useLocalStorage(
    'orudesk-sidebar-collapsed',
    false
  );
  const [selectedBizId, setSelectedBizId] = useLocalStorage(
    'orudesk-active-business',
    DEMO_BUSINESSES[0].id
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);

  const currentNav = getNavItemByPath(location.pathname);
  const selectedBusiness =
    DEMO_BUSINESSES.find((b) => b.id === selectedBizId) || DEMO_BUSINESSES[0];

  // Close mobile drawer on route change
  useEffect(() => {
    setMobileMenuOpen(false);
  }, [location.pathname]);

  // Update browser tab title dynamically
  useEffect(() => {
    document.title = `${currentNav.label} — OruDesk`;
  }, [currentNav.label]);

  // Keyboard shortcut Ctrl/Cmd + K for global search
  useEffect(() => {
    const handleKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setSearchOpen((prev) => !prev);
      }
      if (event.key === 'Escape' && mobileMenuOpen) {
        setMobileMenuOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [mobileMenuOpen]);

  return (
    <div className={`app-shell ${sidebarCollapsed ? 'is-collapsed' : ''}`}>
      <Sidebar
        collapsed={sidebarCollapsed}
        mobileOpen={mobileMenuOpen}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        onCloseMobile={() => setMobileMenuOpen(false)}
        businesses={DEMO_BUSINESSES}
        selectedBusiness={selectedBusiness}
        onSelectBusiness={(biz) => setSelectedBizId(biz.id)}
      />

      <div className="app-main">
        <TopBar
          currentNav={currentNav}
          selectedBusiness={selectedBusiness}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          onOpenSearch={() => setSearchOpen(true)}
        />

        <main className="app-content">
          <Outlet context={{ selectedBusiness }} />
        </main>
      </div>

      <GlobalSearch isOpen={searchOpen} onClose={() => setSearchOpen(false)} />
    </div>
  );
}

export default AppShell;
