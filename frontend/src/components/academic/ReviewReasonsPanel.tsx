import React from 'react';
import { ShieldAlert } from 'lucide-react';
import { ReviewReason } from '../../types';

interface ReviewReasonsPanelProps {
  reasons: ReviewReason[];
}

export const ReviewReasonsPanel: React.FC<ReviewReasonsPanelProps> = ({ reasons }) => {
  const getCategoryBadge = (category: string) => {
    switch (category) {
      case 'RESEARCH_SUFFICIENCY':
        return { label: 'RESEARCH SUFFICIENCY', chipClass: 'chip-fail' };
      case 'SOURCE_CLAIM_SUPPORT':
        return { label: 'SOURCE / CLAIM SUPPORT', chipClass: 'chip-amber' };
      case 'SEMANTIC_REVIEW':
        return { label: 'MEANING / CONSISTENCY', chipClass: 'chip-blue' };
      case 'WORD_COUNT':
        return { label: 'WORD COUNT', chipClass: 'chip-neutral' };
      case 'OUTLINE':
        return { label: 'OUTLINE / REQUIREMENTS', chipClass: 'chip-require' };
      case 'CITATIONS':
        return { label: 'CITATIONS / METADATA', chipClass: 'chip-neutral' };
      case 'SOURCE_INTEGRITY':
        return { label: 'SOURCE INTEGRITY', chipClass: 'chip-amber' };
      default:
        return { label: 'OTHER', chipClass: 'chip-neutral' };
    }
  };

  const notes = reasons.filter((r) => r.severity === 'info').length;

  return (
    <div className="tech-panel" data-testid="review-reasons" style={{ marginBottom: '0.75rem' }}>
      <div className="tech-header" style={{ background: 'var(--bg-surface)', color: 'var(--text-primary)', borderBottom: '1px solid var(--border-medium)' }}>
        <h4 style={{ fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.4rem', color: 'var(--color-amber)' }}>
          <ShieldAlert size={15} />
          WHY IT IS NOT READY ({reasons.length - notes}) • NOTES ({notes})
        </h4>
      </div>

      <div className="tech-body" style={{ padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.5rem', maxHeight: '240px', overflowY: 'auto' }}>
        {reasons.map((r, idx) => {
          const badge = getCategoryBadge(r.category);
          const isCritical = r.severity === 'critical' || r.severity === 'blocked';
          const isNote = r.severity === 'info';

          return (
            <div
              key={idx}
              style={{
                background: 'var(--bg-panel)',
                border: '1px solid var(--border-subtle)',
                borderLeft: `3px solid var(${isCritical ? '--color-red' : isNote ? '--border-medium' : '--color-amber'})`,
                padding: '0.6rem 0.8rem',
                fontSize: '0.8rem',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                <span className={`chip ${badge.chipClass}`} style={{ fontSize: '0.65rem' }}>
                  {badge.label}
                </span>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.68rem', color: isCritical ? 'var(--color-red)' : 'var(--text-dim)' }}>
                  {isNote ? 'NOTE' : r.severity.toUpperCase()}
                </span>
              </div>

              <div style={{ fontWeight: 700, color: 'var(--text-primary)', marginBottom: '0.2rem' }}>
                {r.title}
              </div>

              <ul style={{ color: 'var(--text-secondary)', lineHeight: 1.4, margin: 0, paddingLeft: '1.1rem' }}>
                {r.findings.map((finding, index) => <li key={index}>{finding}</li>)}
              </ul>
            </div>
          );
        })}
      </div>
    </div>
  );
};
