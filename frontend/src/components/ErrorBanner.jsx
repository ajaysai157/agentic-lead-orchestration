import React from 'react';

export default function ErrorBanner({ error, success, onDismiss }) {
  if (!error && !success) return null;
  return (
    <div className={`banner ${error ? 'banner-error' : 'banner-ok'}`} role="alert">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
        <span>{error || success}</span>
        {onDismiss ? (
          <button type="button" className="btn" style={{ padding: '2px 8px' }} onClick={onDismiss}>
            Dismiss
          </button>
        ) : null}
      </div>
    </div>
  );
}
