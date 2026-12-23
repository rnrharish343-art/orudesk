import { useEffect, useRef } from 'react';

export function Dropdown({
  isOpen,
  onClose,
  trigger,
  children,
  align = 'right',
  wide = false,
  fullWidth = false,
  className = '',
}) {
  const wrapperRef = useRef(null);

  useEffect(() => {
    if (!isOpen) return undefined;

    const handleClickOutside = (event) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
        onClose();
      }
    };

    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isOpen, onClose]);

  const panelClasses = [
    'dropdown-panel',
    align === 'left' ? 'is-left' : '',
    wide ? 'is-wide' : '',
    fullWidth ? 'is-full' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div ref={wrapperRef} className="dropdown-wrapper">
      {trigger}
      {isOpen && (
        <div className={panelClasses} role="menu">
          {children}
        </div>
      )}
    </div>
  );
}

export default Dropdown;
