import React from 'react';
import { Edit3, CheckCircle } from 'lucide-react';
import { RedPenResponse } from '../../types';

interface RedPenPanelProps {
  redPenResult: RedPenResponse | null;
  onClear: () => void;
}

export const RedPenPanel: React.FC<RedPenPanelProps> = ({ redPenResult, onClear }) => {
  if (!redPenResult) {
    return (
      <div className="tech-panel" style={{ height: '100%' }}>
        <div className="tech-header">
          <h3><Edit3 size={15} /> RED PEN CRITIQUE</h3>
          <span className="sec-id">SYS.02</span>
        </div>
        <div className="tech-body" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-dim)', textAlign: 'center', fontSize: '0.85rem' }}>
          Click [RED PEN] to find filler phrases, overlong sentences and claims without a source.
        </div>
      </div>
    );
  }

  return (
    <div className="tech-panel" style={{ height: '100%' }}>
      <div className="tech-header">
        <h3>
          <Edit3 size={15} />
          RED PEN CRITIQUES ({redPenResult.total_count})
        </h3>
        <button type="button" className="btn-tech" onClick={onClear} style={{ padding: '0.2rem 0.4rem', fontSize: '0.7rem' }}>
          [CLEAR]
        </button>
      </div>

      <div className="tech-body">
        {redPenResult.findings.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '1.5rem', color: 'var(--color-cyan)' }}>
            <CheckCircle size={24} style={{ margin: '0 auto 0.5rem', display: 'block' }} />
            <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700 }}>NO FINDINGS</div>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>No filler phrases, overlong sentences or claims without a source.</div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
            {redPenResult.findings.map((f) => (
              <div
                key={f.id}
                style={{
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  borderLeft: '3px solid var(--color-red)',
                  padding: '0.75rem',
                  fontSize: '0.82rem',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.4rem' }}>
                  <span className="chip chip-red" style={{ fontSize: '0.65rem' }}>
                    {f.recommendation.toUpperCase()}
                  </span>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.7rem', color: 'var(--text-dim)' }}>
                    P.{f.paragraph_index + 1} S.{f.sentence_index + 1}
                  </span>
                </div>

                <div style={{ fontFamily: 'var(--font-mono)', background: 'var(--bg-sunken)', padding: '0.25rem 0.45rem', marginBottom: '0.35rem', color: 'var(--color-red)' }}>
                  "{f.quoted_text}"
                </div>

                <div style={{ color: 'var(--text-secondary)' }}>{f.reason}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
