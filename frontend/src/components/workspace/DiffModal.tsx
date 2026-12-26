import React from 'react';
import { X, Check, Copy, ArrowRight, Columns, AlignJustify } from 'lucide-react';
import { isIndependent, pointsToCheck, whoCompared } from '../../api/edits';
import { ChangeRecord, EditResult } from '../../types';

interface DiffModalProps {
  isOpen: boolean;
  onClose: () => void;
  edit: EditResult | null;
  onAccept: (edit: EditResult) => void;
}

export const DiffModal: React.FC<DiffModalProps> = ({
  isOpen,
  onClose,
  edit,
  onAccept,
}) => {
  const [viewMode, setViewMode] = React.useState<'split' | 'unified'>('split');
  const [copied, setCopied] = React.useState(false);

  if (!isOpen || !edit) return null;

  const copyTransformed = () => {
    navigator.clipboard.writeText(edit.transformed_text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const isReady = edit.status === 'READY';
  const rulesPass = edit.meaning_preservation_status === 'PASS';
  const hasChanges = edit.transformed_text !== edit.original_text;
  const points = pointsToCheck(edit);
  const styleFindings = [
    ...edit.lint_after.map((match) => match.message),
    ...(edit.red_pen_findings ?? []).map((finding) => `"${finding.quoted_text}" ${finding.reason}`),
  ];

  return (
    <div className="modal-overlay">
      <div className="modal-card" style={{ width: '920px' }}>
        <div className="modal-header">
          <div className="modal-title">
            REVIEW THE EDITED TEXT
          </div>
          <button type="button" className="btn-drawer-close" onClick={onClose}>
            <X size={14} /> [CLOSE]
          </button>
        </div>

        {/* Verification Summary Banner */}
        <div style={{ padding: '0.65rem 1.25rem', background: 'var(--bg-surface)', borderBottom: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
            <span className={`chip ${isReady ? 'chip-pass' : 'chip-require'}`} style={{ fontSize: '0.8rem' }}>
              STATUS: {edit.status}
            </span>
            <span className="chip chip-neutral" style={{ fontSize: '0.75rem' }}>
              MODE: {edit.mode || 'article'}
            </span>
            <span className="chip chip-neutral" style={{ fontSize: '0.75rem' }}>
              CHANGES: {edit.change_count ?? edit.changes.length}
            </span>
            <span className={`chip ${rulesPass ? 'chip-pass' : 'chip-fail'}`}>
              FIXED RULES: {edit.meaning_preservation_status}
            </span>
            <span className={`chip ${edit.semantic_meaning_status === 'PASS' ? 'chip-pass' : 'chip-amber'}`}>
              REVIEW BY A MODEL: {edit.meaning_reviewer_provider ? edit.semantic_meaning_status : 'NONE'}
            </span>
            {edit.meaning_reviewer_provider && (
              <span className={`chip ${isIndependent(edit.independence_status) ? 'chip-pass' : 'chip-amber'}`}>
                REVIEWER: {edit.meaning_reviewer_provider}
              </span>
            )}
            {edit.provider && (
              <span className="chip chip-neutral" style={{ fontSize: '0.75rem' }}>
                WRITTEN BY: {edit.model || edit.provider}
              </span>
            )}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <button
              type="button"
              className={`btn-tech ${viewMode === 'split' ? 'active' : ''}`}
              onClick={() => setViewMode('split')}
              style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem' }}
            >
              <Columns size={12} /> SPLIT
            </button>
            <button
              type="button"
              className={`btn-tech ${viewMode === 'unified' ? 'active' : ''}`}
              onClick={() => setViewMode('unified')}
              style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem' }}
            >
              <AlignJustify size={12} /> UNIFIED
            </button>
          </div>
        </div>

        <div className="modal-body">
          <div style={{ background: 'var(--bg-sunken)', border: '1px solid var(--border-subtle)', padding: '0.6rem 0.85rem', marginBottom: '0.75rem', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
            {whoCompared(edit)}
          </div>

          {points.length > 0 && (
            <div data-testid="points-to-check" style={{ background: 'var(--bg-surface)', border: '1px solid var(--color-amber)', borderLeft: '4px solid var(--color-amber)', padding: '0.65rem 0.85rem', marginBottom: '0.75rem', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              <strong>CHECK BEFORE YOU ACCEPT</strong>
              <ul style={{ margin: '0.25rem 0 0', paddingLeft: '1.1rem' }}>
                {points.map((point, index) => <li key={index}>{point}</li>)}
              </ul>
            </div>
          )}

          {/* Lint Improvement Comparison */}
          <div style={{ background: 'var(--bg-surface)', border: '1px solid var(--border-subtle)', padding: '0.65rem 0.85rem', marginBottom: '1rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
            <div style={{ fontSize: '0.8rem', fontFamily: 'var(--font-mono)' }}>
              <strong>LINT BEFORE:</strong> {edit.lint_before_count} warnings
            </div>
            <ArrowRight size={14} color="var(--color-cyan)" />
            <div style={{ fontSize: '0.8rem', fontFamily: 'var(--font-mono)', color: 'var(--color-cyan)' }}>
              <strong>LINT AFTER:</strong> {edit.lint_after_count} warnings
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
              RUN ID: {edit.run_id} ({edit.duration_seconds.toFixed(2)}s)
            </div>
          </div>

          {styleFindings.length > 0 && (
            <details style={{ marginBottom: '1rem', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              <summary style={{ cursor: 'pointer', fontFamily: 'var(--font-mono)', fontSize: '0.75rem', fontWeight: 700 }}>
                LINT AND RED PEN FINDINGS IN THE EDITED TEXT ({styleFindings.length})
              </summary>
              <ul style={{ margin: '0.25rem 0 0', paddingLeft: '1.1rem' }}>
                {styleFindings.map((finding, index) => <li key={index}>{finding}</li>)}
              </ul>
            </details>
          )}

          {/* Rationale / Changes Description */}
          {!hasChanges && (
            <div style={{ marginBottom: '1rem', padding: '0.6rem 0.85rem', background: 'var(--bg-surface)', border: '1px solid var(--color-cyan)', borderRadius: '2px', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              <strong>Nothing was changed.</strong> The new text is the same as yours.
            </div>
          )}
          {edit.rationale && hasChanges && (
            <div style={{ marginBottom: '1rem', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              <strong>Transformation Strategy:</strong> {edit.rationale}
            </div>
          )}
          {hasChanges && edit.changes.length > 0 && (
            <div style={{ marginBottom: '1rem' }}>
              <div style={{ fontSize: '0.75rem', fontWeight: 700, fontFamily: 'var(--font-mono)', marginBottom: '0.35rem', color: 'var(--text-secondary)' }}>
                CHANGE REASONS
              </div>
              <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                {edit.changes.map((c: ChangeRecord, idx: number) => (
                  <li key={idx}>
                    {c.reason ? `[${c.reason}] ` : ''}
                    {c.description}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Diff View Area */}
          <div className="diff-container">
            {viewMode === 'split' ? (
              <div className="diff-split">
                <div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', fontWeight: 700, padding: '0.3rem 0.5rem', background: 'var(--bg-header-band)', color: 'var(--text-on-dark)' }}>
                    ORIGINAL DRAFT
                  </div>
                  <div className="diff-pane" style={{ borderTop: 'none' }}>
                    {edit.original_text}
                  </div>
                </div>

                <div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', fontWeight: 700, padding: '0.3rem 0.5rem', background: 'var(--bg-header-band)', color: 'var(--howl-cyan)' }}>
                    EDITED TEXT
                  </div>
                  <div className="diff-pane" style={{ borderTop: 'none', borderLeft: '2px solid var(--color-cyan)' }}>
                    {edit.transformed_text}
                  </div>
                </div>
              </div>
            ) : (
              <div>
                <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', fontWeight: 700, padding: '0.3rem 0.5rem', background: 'var(--bg-header-band)', color: 'var(--text-on-dark)' }}>
                  TRANSFORMED RESULT
                </div>
                <div className="diff-pane" style={{ borderTop: 'none' }}>
                  {edit.transformed_text}
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="btn-tech"
            onClick={copyTransformed}
          >
            {copied ? <Check size={14} color="var(--color-cyan)" /> : <Copy size={14} />}
            <span>{copied ? 'COPIED' : '[COPY TRANSFORMED]'}</span>
          </button>
          <button
            type="button"
            className="btn-tech"
            onClick={onClose}
          >
            [KEEP ORIGINAL]
          </button>
          <button
            type="button"
            className="btn-tech btn-tech-success"
            onClick={() => {
              onAccept(edit);
              onClose();
            }}
          >
            <Check size={14} />
            <span>[ACCEPT CHANGES]</span>
          </button>
        </div>
      </div>
    </div>
  );
};
