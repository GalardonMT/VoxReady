import type { SessionHistoryItem } from '../types/api';
import type { ProgressArea } from './progressService';

export function recentDistinctScenarios(sessions: SessionHistoryItem[]): SessionHistoryItem[] {
  const seen = new Set<string>();
  return [...sessions]
    .filter(session => session.scenarioId && Number.isFinite(Date.parse(session.practicedAt ?? session.createdAt)))
    .sort((a, b) => Date.parse(b.practicedAt ?? b.createdAt) - Date.parse(a.practicedAt ?? a.createdAt))
    .filter(session => {
      const id = session.scenarioId.toLowerCase();
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    })
    .slice(0, 2);
}

export function weakestArea(areas: ProgressArea[]): ProgressArea | null {
  return areas
    .filter(area => area.current !== null && Number.isFinite(area.current))
    .sort((a, b) => (a.current ?? 0) - (b.current ?? 0))[0] ?? null;
}
