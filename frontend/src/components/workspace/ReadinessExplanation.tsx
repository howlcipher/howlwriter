import React from 'react';
import { ShieldAlert, ShieldCheck } from 'lucide-react';
import { pointsToCheck, whoCompared } from '../../api/edits';
import { EditResult, LintResponse } from '../../types';

interface ReadinessExplanationProps {
  lint: LintResponse;
  /** The edit that produced exactly this text. Without it nobody compared the text with an original. */
  edit: EditResult | null;
  redPenFindingsCount: number;
}

export const ReadinessExplanation: React.FC<ReadinessExplanationProps> = ({ lint, edit, redPenFindingsCount }) => {
  const points = edit ? pointsToCheck(edit) : [];
  if (!edit && lint.banned_words_count > 0) points.push(`Banned words: ${lint.banned_words_count}.`);
  if (lint.ai_style_warnings_count > 0) points.push(`Patterns that sound generated: ${lint.ai_style_warnings_count}.`);
  if (redPenFindingsCount > 0) points.push(`Red Pen findings: ${redPenFindingsCount}.`);
  const isGood = edit ? edit.status === 'READY' : points.length === 0;
  const color = isGood ? 'var(--color-cyan)' : 'var(--color-amber)';

  return (
    <div
      data-testid="readiness"
      style={{
        background: 'var(--bg-surface)',
        border: `1px solid ${color}`,
        borderLeft: `4px solid ${color}`,
        padding: '0.75rem 1rem',
        fontSize: '0.82rem',
        marginBottom: '0.75rem',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.35rem' }}>
        {isGood ? <ShieldCheck size={16} color={color} /> : <ShieldAlert size={16} color={color} />}
        <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '0.85rem', color }}>
          {edit ? `DOCUMENT READINESS: ${edit.status}` : `STYLE CHECK: ${isGood ? 'NO FINDINGS' : 'FINDINGS'}`}
        </span>
      </div>

      <div style={{ color: 'var(--text-secondary)', lineHeight: 1.4 }}>
        {points.length > 0 && (
          <ul style={{ margin: '0 0 0.35rem 1.25rem' }}>
            {points.map((point, index) => <li key={index}>{point}</li>)}
          </ul>
        )}
        {edit ? whoCompared(edit) : 'Only the style was checked. Whether the statements are right, nobody has checked.'}
      </div>
    </div>
  );
};
