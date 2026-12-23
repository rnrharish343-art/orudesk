export function Badge({ children, variant = 'neutral', dot = false, className = '' }) {
  return (
    <span className={`badge badge-${variant} ${className}`.trim()}>
      {dot && <span className="badge-dot" aria-hidden="true" />}
      {children}
    </span>
  );
}

export default Badge;
