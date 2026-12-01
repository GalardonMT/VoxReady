import { apiFetch } from './apiClient';
import { rubricDraftPayload } from './rubricModel';
import type { RubricArea, RubricState, RubricVersion } from './rubricModel';

const base = '/master/rubric';

export const rubricService = {
  getMasterRubric(signal?: AbortSignal): Promise<RubricState> {
    return apiFetch<RubricState>(base, { signal, cache: 'no-store' });
  },
  saveDraft(version: RubricVersion, areas: RubricArea[]): Promise<RubricVersion> {
    return apiFetch<RubricVersion>(base, {
      method: 'PUT', body: JSON.stringify(rubricDraftPayload(version, areas)),
    });
  },
  publishRubric(draft: RubricVersion): Promise<RubricState> {
    return apiFetch<RubricState>(`${base}/publish`, {
      method: 'POST',
      body: JSON.stringify({ version: draft.version, revision: draft.revision, reevaluate: false }),
    });
  },
  discardDraft(draft: RubricVersion): Promise<void> {
    return apiFetch<void>(base, {
      method: 'DELETE', body: JSON.stringify({ draftId: draft.id, revision: draft.revision }),
    });
  },
};
