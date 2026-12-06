import React from 'react';

export function ClassificationBadge({ value }) {
  if (!value) return <span className="badge badge-neutral">UNSCORED</span>;
  const cls =
    value === 'HOT'
      ? 'badge-hot'
      : value === 'WARM'
        ? 'badge-warm'
        : value === 'COLD'
          ? 'badge-cold'
          : 'badge-neutral';
  return <span className={`badge ${cls}`}>{value}</span>;
}

export function StatusBadge({ value }) {
  if (!value) return <span className="badge badge-neutral">—</span>;
  let cls = 'badge-neutral';
  if (value === 'BOOKING_IN_PROGRESS' || value === 'APPROVED' || value === 'DELIVERED') cls = 'badge-ok';
  else if (value === 'FOLLOW_UP_SENT' || value === 'AWAITING_CLARIFICATION' || value === 'OPEN') cls = 'badge-warn';
  else if (value === 'HANDED_OVER' || value === 'FAILED_REVIEW' || value === 'OPTED_OUT' || value === 'FAILED') cls = 'badge-danger';
  return <span className={`badge ${cls}`}>{value}</span>;
}
