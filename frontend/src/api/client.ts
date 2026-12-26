/**
 * Typed API Client for HowlWriter local backend.
 */

import {
  AssignmentSpec,
  DocumentData,
  HowlPipelineResponse,
  HumanizeResponse,
  JobResponse,
  LintResponse,
  ProvidersResponse,
  RedPenResponse,
  RunRecord,
  ValidateSpecResponse,
  VoiceDetail,
  VoiceSummary,
  GenerationProvenance,
  PersonalComparison,
  PersonalEvaluation,
  VoiceIntelIdentities,
  VoiceIntelReviewGroup,
  VoiceIntelReviewItem,
  VoiceIntelStatus,
  WorkshopCoverage,
  WorkshopPrompt,
  WorkshopSample,
} from '../types';

import { apiFetch } from './modelChoice';

const API_BASE = '/api';

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let errorDetail = `Request failed with status ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson.error) {
        errorDetail = typeof errJson.error === 'string' ? errJson.error : JSON.stringify(errJson.error);
      } else if (errJson.detail) {
        errorDetail = typeof errJson.detail === 'string' ? errJson.detail : JSON.stringify(errJson.detail);
      }
    } catch {
      // ignore
    }
    throw new Error(errorDetail);
  }
  return res.json();
}

export const api = {
  async openDocument(path: string): Promise<DocumentData> {
    const res = await apiFetch(`${API_BASE}/documents/open`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    return handleResponse<DocumentData>(res);
  },

  async saveDocument(path: string, content: string): Promise<DocumentData> {
    const res = await apiFetch(`${API_BASE}/documents/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, content }),
    });
    return handleResponse<DocumentData>(res);
  },

  async runLint(text: string, title?: string): Promise<LintResponse> {
    const res = await apiFetch(`${API_BASE}/lint`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, title }),
    });
    return handleResponse<LintResponse>(res);
  },

  async runRedPen(text: string, title?: string): Promise<RedPenResponse> {
    const res = await apiFetch(`${API_BASE}/redpen`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, title }),
    });
    return handleResponse<RedPenResponse>(res);
  },

  async runHumanize(params: {
    text: string;
    title?: string;
    mode?: string;
    deterministic_only?: boolean;
    apply_safe_rewrites?: boolean;
    instruction?: string;
    voice_profile?: string;
  }): Promise<HumanizeResponse> {
    const res = await apiFetch(`${API_BASE}/humanize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
    return handleResponse<HumanizeResponse>(res);
  },

  async runHowl(params: {
    text: string;
    title?: string;
    mode?: string;
    deterministic_only?: boolean;
    apply_safe_rewrites?: boolean;
    instruction?: string;
    voice_profile?: string;
  }): Promise<HowlPipelineResponse> {
    const res = await apiFetch(`${API_BASE}/howl`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
    return handleResponse<HowlPipelineResponse>(res);
  },

  async validateSpec(spec: AssignmentSpec): Promise<ValidateSpecResponse> {
    const res = await apiFetch(`${API_BASE}/academic/validate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ spec }),
    });
    return handleResponse<ValidateSpecResponse>(res);
  },

  async generatePaper(spec: AssignmentSpec, deterministic_only = false): Promise<JobResponse> {
    const res = await apiFetch(`${API_BASE}/academic/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ spec, deterministic_only }),
    });
    return handleResponse<JobResponse>(res);
  },

  async getJobStatus(jobId: string): Promise<JobResponse> {
    const res = await apiFetch(`${API_BASE}/jobs/${jobId}`);
    return handleResponse<JobResponse>(res);
  },

  subscribeToJobEvents(
    jobId: string,
    onEvent: (event: any) => void,
    onError: (err: any) => void
  ): () => void {
    const eventSource = new EventSource(`${API_BASE}/jobs/${jobId}/events`);

    eventSource.onmessage = (e) => {
      try {
        const data = JSON.parse(e.data);
        onEvent(data);
      } catch (err) {
        // ping or comment
      }
    };

    eventSource.addEventListener('snapshot', (e: any) => {
      try {
        const data = JSON.parse(e.data);
        onEvent({ event: 'snapshot', data });
      } catch {}
    });

    eventSource.addEventListener('stage_update', (e: any) => {
      try {
        const data = JSON.parse(e.data);
        onEvent(data);
      } catch {}
    });

    eventSource.addEventListener('completed', (e: any) => {
      try {
        const data = JSON.parse(e.data);
        onEvent(data);
        eventSource.close();
      } catch {}
    });

    eventSource.addEventListener('failed', (e: any) => {
      try {
        const data = JSON.parse(e.data);
        onEvent(data);
        eventSource.close();
      } catch {}
    });

    eventSource.onerror = (e) => {
      onError(e);
    };

    return () => {
      eventSource.close();
    };
  },

  async listRuns(limit = 30): Promise<RunRecord[]> {
    const res = await apiFetch(`${API_BASE}/runs?limit=${limit}`);
    return handleResponse<RunRecord[]>(res);
  },

  async getRun(runId: string): Promise<RunRecord> {
    const res = await apiFetch(`${API_BASE}/runs/${runId}`);
    return handleResponse<RunRecord>(res);
  },

  async getProviders(): Promise<ProvidersResponse> {
    const res = await apiFetch(`${API_BASE}/providers`);
    return handleResponse<ProvidersResponse>(res);
  },

  // --- Personal voices ---

  async listVoices(): Promise<VoiceSummary[]> {
    const res = await apiFetch(`${API_BASE}/voices`);
    return handleResponse<VoiceSummary[]>(res);
  },

  async getVoice(name: string): Promise<VoiceDetail> {
    const res = await apiFetch(`${API_BASE}/voices/${encodeURIComponent(name)}`);
    return handleResponse<VoiceDetail>(res);
  },

  // --- Generation provenance (read-only) ---

  async getProvenance(runId: string, includePrompts = false): Promise<GenerationProvenance> {
    const query = includePrompts ? '?include_prompts=true' : '';
    const res = await apiFetch(`${API_BASE}/provenance/${encodeURIComponent(runId)}${query}`);
    return handleResponse<GenerationProvenance>(res);
  },

  async rebuildVoice(
    name: string,
    params: { deterministic?: boolean; reuse_cache?: boolean } = {},
  ): Promise<JobResponse> {
    const res = await apiFetch(`${API_BASE}/voices/${encodeURIComponent(name)}/rebuild`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ deterministic: false, reuse_cache: true, ...params }),
    });
    return handleResponse<JobResponse>(res);
  },

  // --- Voice Intelligence ---

  async listIdentities(): Promise<VoiceIntelIdentities> {
    return handleResponse<VoiceIntelIdentities>(await apiFetch(`${API_BASE}/voice-intel/identities`));
  },

  async getIdentityStatus(identity: string): Promise<VoiceIntelStatus> {
    return handleResponse<VoiceIntelStatus>(
      await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/status`),
    );
  },

  async getReviewQueue(
    identity: string,
  ): Promise<{ summary: VoiceIntelStatus['review']; pending: VoiceIntelReviewItem[] }> {
    return handleResponse(await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/review`));
  },

  async attest(
    identity: string,
    docId: string,
    body: {
      authorship: string;
      category?: string;
      context?: string;
      include_paragraphs?: string;
      use_proposed_extraction?: boolean;
      note?: string;
    },
  ): Promise<{ doc_id: string; authorship: string }> {
    const res = await apiFetch(
      `${API_BASE}/voice-intel/${encodeURIComponent(identity)}/review/${encodeURIComponent(docId)}`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
    );
    return handleResponse(res);
  },

  async getReviewGroups(
    identity: string,
  ): Promise<{ groups: VoiceIntelReviewGroup[]; descriptions: Record<string, string> }> {
    return handleResponse(await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/review-groups`));
  },

  async decideGroup(
    identity: string,
    groupId: string,
    body: { authorship: string; doc_ids: string[]; use_proposed_extraction?: boolean },
  ): Promise<{ recorded: number }> {
    const res = await apiFetch(
      `${API_BASE}/voice-intel/${encodeURIComponent(identity)}/review-groups/${encodeURIComponent(groupId)}`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
    );
    return handleResponse(res);
  },

  async previewDocument(identity: string, docId: string): Promise<{ paragraphs: string[] }> {
    return handleResponse(
      await apiFetch(
        `${API_BASE}/voice-intel/${encodeURIComponent(identity)}/review/${encodeURIComponent(docId)}/preview?confirm=true`,
      ),
    );
  },

  async startIdentityJob(identity: string, kind: 'scan' | 'build'): Promise<JobResponse> {
    const res = await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/${kind}`, { method: 'POST' });
    return handleResponse<JobResponse>(res);
  },

  async evaluatePersonal(body: {
    text: string;
    mode?: string | null;
    voice?: string | null;
    identity?: string | null;
    auto_voice?: boolean;
  }): Promise<PersonalEvaluation> {
    const res = await apiFetch(`${API_BASE}/voice-intel/evaluate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return handleResponse<PersonalEvaluation>(res);
  },

  async comparePersonal(body: {
    original: string;
    revised: string;
    mode?: string | null;
    voice?: string | null;
    identity?: string | null;
    auto_voice?: boolean;
  }): Promise<PersonalComparison> {
    const res = await apiFetch(`${API_BASE}/voice-intel/compare`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return handleResponse<PersonalComparison>(res);
  },
  // --- Voice Workshop ---

  async getWorkshop(
    identity: string,
    showText = false,
  ): Promise<{ coverage: WorkshopCoverage; samples: WorkshopSample[]; local_only: boolean }> {
    const query = showText ? '?show_text=true' : '';
    return handleResponse(await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/workshop${query}`));
  },

  async workshopPrompt(
    identity: string,
    body: { context?: string | null; subject?: string | null; follow_up_of?: string | null },
  ): Promise<WorkshopPrompt> {
    const res = await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/workshop/prompt`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return handleResponse<WorkshopPrompt>(res);
  },

  async workshopAnswer(
    identity: string,
    body: { prompt_id: string; subject: string; text: string; self_written: boolean; approve: boolean },
  ): Promise<WorkshopSample> {
    const res = await apiFetch(`${API_BASE}/voice-intel/${encodeURIComponent(identity)}/workshop/samples`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return handleResponse<WorkshopSample>(res);
  },

  async workshopAction(
    identity: string,
    sampleId: string,
    action: 'approve' | 'exclude' | 'remove',
  ): Promise<{ status: string }> {
    const res = await apiFetch(
      `${API_BASE}/voice-intel/${encodeURIComponent(identity)}/workshop/samples/${encodeURIComponent(sampleId)}/actions/${action}`,
      { method: 'POST' },
    );
    return handleResponse(res);
  },

  async workshopReclassify(identity: string, sampleId: string, context: string): Promise<{ context: string }> {
    const res = await apiFetch(
      `${API_BASE}/voice-intel/${encodeURIComponent(identity)}/workshop/samples/${encodeURIComponent(sampleId)}/context`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ context }) },
    );
    return handleResponse(res);
  },

  async workshopRevision(identity: string, sampleId: string, text: string): Promise<unknown> {
    const res = await apiFetch(
      `${API_BASE}/voice-intel/${encodeURIComponent(identity)}/workshop/samples/${encodeURIComponent(sampleId)}/revision`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) },
    );
    return handleResponse(res);
  },
};
