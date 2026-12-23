import { useTheme } from '../../context/ThemeContext';

/**
 * Production-ready inline SVG logo component for OruDesk.
 * Supports:
 * - variant: 'horizontal' | 'compact' | 'symbol' | 'app-icon'
 * - tone: 'auto' (follows active theme) | 'light' (for light surfaces) | 'dark' (for dark surfaces)
 * - showTagline: boolean (only for horizontal variant)
 */
export function OruDeskSymbol({ tone = 'auto', size = 28, className = '' }) {
  const { isDark } = useTheme();
  const darkSurface = tone === 'auto' ? isDark : tone === 'dark';

  const archFill = darkSurface ? '#545454' : '#000000';
  const archStroke = darkSurface ? '#6B6B6B' : 'none';
  const laptopFill = darkSurface ? '#737373' : '#1A1A1A';

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 100 100"
      width={size}
      height={size}
      fill="none"
      className={className}
      role="img"
      aria-label="OruDesk"
    >
      {/* Upper-left Crimson Accent */}
      <path
        d="M12 67.5V38C12 22.536 24.536 10 40 10H55.5L51.3 23H40C31.716 23 25 29.716 25 38V54.5L12 67.5Z"
        fill="#BE1E2D"
      />
      {/* Structural O/D Arch & Integrated Desk */}
      <path
        d="M60.2 10C75.553 10 88 22.447 88 37.8V71.5C88 80.613 80.613 88 71.5 88H65.5C64.395 88 63.5 87.105 63.5 86V78C63.5 76.343 62.157 75 60.5 75H27C25.895 75 25 75.895 25 77V86C25 87.105 24.105 88 23 88H14C12.895 88 12 87.105 12 86V74L23 63H71C73.209 63 75 61.209 75 59V37.8C75 29.626 68.374 23 60.2 23H56L60.2 10Z"
        fill={archFill}
        stroke={archStroke}
        strokeWidth={darkSurface ? '0.8' : '0'}
      />
      {/* Subtle Integrated Laptop */}
      <rect x="37" y="40.5" width="26" height="17" rx="1.8" fill={laptopFill} />
      <rect x="33" y="59" width="34" height="2.4" rx="1.2" fill={laptopFill} />
    </svg>
  );
}

export function OruDeskLogo({
  variant = 'compact',
  tone = 'auto',
  showTagline = false,
  height = 28,
  className = '',
}) {
  const { isDark } = useTheme();
  const darkSurface = tone === 'auto' ? isDark : tone === 'dark';

  if (variant === 'symbol') {
    return <OruDeskSymbol tone={tone} size={height} className={className} />;
  }

  if (variant === 'app-icon') {
    return (
      <img
        src="/logos/orudesk-app-icon.svg"
        alt="OruDesk App Icon"
        width={height}
        height={height}
        className={className}
        style={{ borderRadius: Math.round(height * 0.22) }}
      />
    );
  }

  const oruColor = darkSurface ? '#F5F5F5' : '#000000';
  const deskColor = darkSurface ? '#8A8A8A' : '#000000';
  const taglineColor = darkSurface ? '#A3A3A3' : '#404040';

  if (variant === 'horizontal') {
    return (
      <div
        className={className}
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: Math.round(height * 0.28),
          lineHeight: 1,
        }}
      >
        <OruDeskSymbol tone={tone} size={height} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: showTagline ? 4 : 0 }}>
          <span
            style={{
              fontFamily: 'var(--font-sans)',
              fontSize: Math.round(height * (showTagline ? 0.62 : 0.68)),
              fontWeight: 700,
              letterSpacing: '-0.03em',
              lineHeight: 1,
              whiteSpace: 'nowrap',
            }}
          >
            <span style={{ color: oruColor }}>Oru</span>
            <span style={{ color: deskColor }}>Desk</span>
            <span style={{ color: '#BE1E2D' }}>.</span>
          </span>
          {showTagline && (
            <span
              style={{
                fontFamily: 'var(--font-sans)',
                fontSize: Math.max(8.5, Math.round(height * 0.165)),
                fontWeight: 500,
                letterSpacing: '0.18em',
                textTransform: 'uppercase',
                color: taglineColor,
                whiteSpace: 'nowrap',
              }}
            >
              Your Business, One Desk.
            </span>
          )}
        </div>
      </div>
    );
  }

  // Compact sidebar header lockup
  return (
    <div
      className={className}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 9,
        lineHeight: 1,
      }}
    >
      <OruDeskSymbol tone={tone} size={height} />
      <span
        style={{
          fontFamily: 'var(--font-sans)',
          fontSize: '1.12rem',
          fontWeight: 700,
          letterSpacing: '-0.03em',
          whiteSpace: 'nowrap',
        }}
      >
        <span style={{ color: oruColor }}>Oru</span>
        <span style={{ color: deskColor }}>Desk</span>
        <span style={{ color: '#BE1E2D' }}>.</span>
      </span>
    </div>
  );
}

export default OruDeskLogo;
