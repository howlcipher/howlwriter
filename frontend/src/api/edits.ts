import { EditResult, HowlPipelineResponse } from '../types';

/** The answer of the full pipeline as an edit, so that the author reviews both in the same window. */
export function howlAsEdit(res: HowlPipelineResponse): EditResult {
  const report = res.report;
  return {
    original_text: res.original_text,
    transformed_text: res.final_text,
    changes: report.changes ?? [],
    rationale: '',
    warnings: report.warnings ?? [],
    meaning_findings: report.meaning_findings ?? [],
    provider: report.humanizer_provider,
    meaning_reviewer_provider: report.meaning_reviewer_provider,
    duration_seconds: report.total_duration_seconds ?? 0,
    independence_status: report.reviewer_independence ?? 'UNKNOWN',
    lint_before: [],
    lint_after: res.lint_matches,
    lint_before_count: report.lint_before_count ?? 0,
    lint_after_count: res.lint_matches.length,
    banned_words_count: report.banned_words ?? 0,
    ai_style_warnings_count: report.ai_style_warnings ?? 0,
    meaning_preservation_status: res.meaning_preservation,
    semantic_meaning_status: res.semantic_meaning_status,
    mode: report.mode,
    change_count: report.change_count ?? 0,
    run_id: res.run_id,
    status: res.status,
    red_pen_findings: res.red_pen_findings,
  };
}

/** Runs of a single step say INDEPENDENT, pipelines say INDEPENDENT_PROVIDER. */
export function isIndependent(status?: string | null): boolean {
  return status === 'INDEPENDENT' || status === 'INDEPENDENT_PROVIDER';
}

/** Who compared the new text with the old one. */
export function whoCompared(edit: EditResult): string {
  if (!edit.meaning_reviewer_provider) {
    return 'No model compared the two texts. Fixed rules looked for changes such as other numbers, negations and hedges.';
  }
  const compared = `The two texts were compared by ${edit.meaning_reviewer_provider}`;
  if (isIndependent(edit.independence_status)) {
    return `${compared}, and another provider wrote the new one. The comparison can still be wrong.`;
  }
  if (edit.independence_status === 'SAME_PROVIDER') {
    return `${compared}, which also wrote the new one. That makes the check weak.`;
  }
  return `${compared}. Whether another provider wrote the new one is not known.`;
}

/** What the author should look at before they accept an edit. */
export function pointsToCheck(edit: EditResult): string[] {
  const points = [...new Set([...edit.meaning_findings, ...edit.warnings])];
  if (edit.semantic_meaning_status && edit.semantic_meaning_status !== 'PASS' && edit.meaning_findings.length === 0) {
    points.push(`The review by a model says ${edit.semantic_meaning_status} and gives no reason.`);
  }
  if (edit.banned_words_count > 0) {
    points.push(`The new text still contains banned words: ${edit.banned_words_count}.`);
  }
  return points;
}
