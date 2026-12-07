interface SpokespersonLoadingViewProps {
  title: string;
  description: string;
}

export function SpokespersonLoadingView({ title, description }: SpokespersonLoadingViewProps) {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '360px', padding: '40px 20px' }}>
      <div role="status" aria-live="polite" style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
        maxWidth: '460px', width: '100%', textAlign: 'center',
      }}>
        <div className="upload-overlay-spinner" aria-hidden="true" style={{ width: '48px', height: '48px', borderWidth: '3.5px', marginBottom: '20px' }} />
        <h3 style={{ fontSize: '18px', fontWeight: 700, margin: '0 0 8px', color: 'var(--ink)' }}>
          {title}
        </h3>
        <p style={{ fontSize: '13px', color: 'var(--muted)', margin: 0, lineHeight: 1.5 }}>
          {description}
        </p>
      </div>
    </div>
  );
}
