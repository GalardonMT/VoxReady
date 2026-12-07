'use client';

import React, { useEffect, useRef, useState } from 'react';
import { useI18n } from '../../context/I18nContext';
import { useAuth } from '../../context/AuthContext';
import { progressService, type ProgressResponse } from '../../services/progressService';
import { sessionService } from '../../services/sessionService';
import { sessionFlowService, type SessionSetup } from '../../services/sessionFlowService';
import { microlessonService } from '../../services/microlessonService';
import { areaLabel } from '../../services/progressModel';
import { recentDistinctScenarios, weakestArea } from '../../services/homePracticeModel';
import type { SessionHistoryItem, SpokespersonMicrolesson } from '../../types/api';
import { SpokespersonLoadingView } from './SpokespersonLoadingView';

export type VoceroScreen =
  | 'u1'
  | 'u2'
  | 'u3'
  | 'u4'
  | 'u5'
  | 'u6'
  | 'u7'
  | 'u8'
  | 'lesson';

interface HomePracticeViewProps {
  onNavigate: (screen: VoceroScreen, extra?: string) => void;
  onSessionStart: (setup: SessionSetup) => void;
}

export const HomePracticeView: React.FC<HomePracticeViewProps> = ({ onNavigate, onSessionStart }) => {
  const { t, lang } = useI18n();
  const { user } = useAuth();
  const d = t.L.u1;
  const [progress, setProgress] = useState<ProgressResponse | null>(null);
  const [sessions, setSessions] = useState<SessionHistoryItem[]>([]);
  const [lessons, setLessons] = useState<SpokespersonMicrolesson[]>([]);
  const [loading, setLoading] = useState(true);
  const [progressError, setProgressError] = useState(false);
  const [historyError, setHistoryError] = useState(false);
  const [lessonsError, setLessonsError] = useState(false);
  const [pendingScenarioId, setPendingScenarioId] = useState<string | null>(null);
  const [practiceError, setPracticeError] = useState<{ scenarioId: string; message: string } | null>(null);
  const pendingKey = useRef<{ scenarioId: string; key: string } | null>(null);

  useEffect(() => {
    let active = true;
    void Promise.allSettled([
      progressService.getProgress(5),
      sessionService.getUserSessions('completed'),
      microlessonService.recommendations(),
    ]).then(([progressResult, historyResult, lessonsResult]) => {
      if (!active) return;
      if (progressResult.status === 'fulfilled') setProgress(progressResult.value);
      else setProgressError(true);
      if (historyResult.status === 'fulfilled') setSessions(historyResult.value);
      else setHistoryError(true);
      if (lessonsResult.status === 'fulfilled') setLessons(lessonsResult.value.items.filter(item => item.canOpen).slice(0, 3));
      else setLessonsError(true);
      setLoading(false);
    });
    return () => { active = false; };
  }, []);

  const recentScenarios = recentDistinctScenarios(sessions);
  const area = weakestArea(progress?.areas ?? []);
  const latestEvaluation = progress?.recentSessions[0];
  const latestScore = latestEvaluation?.overallScore;
  const formatDate = (value: string) => new Intl.DateTimeFormat(lang, {
    day: 'numeric', month: 'short', year: 'numeric',
  }).format(new Date(value));

  const practiceAgain = async (scenarioId: string) => {
    if (!user || pendingScenarioId) return;
    setPendingScenarioId(scenarioId);
    setPracticeError(null);
    if (pendingKey.current?.scenarioId !== scenarioId) {
      pendingKey.current = { scenarioId, key: crypto.randomUUID() };
    }
    try {
      const setup = await sessionFlowService.prepareSession(scenarioId, pendingKey.current.key, user.preferredLanguage);
      pendingKey.current = null;
      onSessionStart(setup);
    } catch (cause) {
      setPracticeError({ scenarioId, message: cause instanceof Error ? cause.message : d.practiceAgainError });
    } finally {
      setPendingScenarioId(null);
    }
  };

  if (loading) {
    return <div className="canvas-content"><SpokespersonLoadingView title={d.loading} description={d.loadingHelp} /></div>;
  }

  return (
    <div className="canvas-content">
      <div className="row" style={{ marginBottom: '18px' }}>
        <div className="stat col">
          <div className="k">{d.s1}</div>
          <div className="v">{progressError ? '—' : progress?.sessionsCount ?? 0}</div>
        </div>
        <div
          className="stat col"
          style={{ cursor: 'pointer' }}
          onClick={() => onNavigate('u7')}
          title="Ver mi progreso detallado"
        >
          <div className="k">{d.s2}</div>
          <div className="v">{progressError ? '—' : (latestScore ?? '-')}</div>
          {!progressError && latestEvaluation && (
            <button type="button" className="btn ghost"
              style={{ marginTop: '8px', padding: '4px 8px', fontSize: '12px' }}
              onClick={(event) => {
                event.stopPropagation();
                onNavigate('u6', latestEvaluation.sessionId);
              }}>
              {d.viewLatestEvaluation}
            </button>
          )}
        </div>
        <div className="stat col">
          <div className="k">{d.s3}</div>
          <div className="v" style={{ fontSize: '17px', color: 'var(--accent2)' }}>
            {progressError ? '—' : area ? areaLabel(area.areaKey) : progress?.sessionsCount ? d.noArea : 0}
          </div>
        </div>
      </div>
      {progressError && <p role="alert">{d.progressError}</p>}

      <div className="row">
        <div className="card col">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'baseline',
              marginBottom: '4px'
            }}
          >
            <div className="label" style={{ margin: 0 }}>
              {d.sugT}
            </div>
            <button
              type="button"
              className="btn ghost"
              style={{ fontSize: '11.5px', padding: '2px 8px' }}
              onClick={() => onNavigate('u2')}
            >
              {d.catalog}
            </button>
          </div>
          <div className="legend" style={{ margin: '0 0 14px' }}>
            {d.sugHelp}
          </div>

          {historyError ? (
            <p role="alert">{d.historyError}</p>
          ) : recentScenarios.length === 0 ? (
            <div className="scard">
              <p>{d.recentEmpty}</p>
              <button type="button" className="btn pri" onClick={() => onNavigate('u2')}>
                {d.startPractice}
              </button>
            </div>
          ) : recentScenarios.map((scenario, index) => (
            <div className="scard" key={scenario.scenarioId} style={{ marginBottom: index === recentScenarios.length - 1 ? 0 : '12px' }}>
              <h4>{scenario.scenarioTitle}</h4>
              <p className="ctx">{scenario.scenarioDescription?.trim() || d.noDescription}</p>
              <div className="meta">
                <span className="tagm">{d.lastPractice}: {formatDate(scenario.practicedAt ?? scenario.createdAt)}</span>
                {scenario.hasReport && <span className="tagm">{d.score}: {scenario.overallScore}</span>}
              </div>
              {practiceError?.scenarioId === scenario.scenarioId && <p role="alert" style={{ color: 'var(--danger)' }}>{practiceError.message}</p>}
              <button type="button" className="btn pri" disabled={pendingScenarioId !== null}
                onClick={() => void practiceAgain(scenario.scenarioId)}>
                {pendingScenarioId === scenario.scenarioId ? d.practiceAgainBusy : d.practiceAgain}
              </button>
            </div>
          ))}
        </div>

        <div className="card" style={{ width: '270px', flexShrink: 0 }}>
          <div className="label">{d.microT}</div>
          {lessonsError ? (
            <p role="alert">{d.microError}</p>
          ) : lessons.length === 0 ? (
            <p>{d.microEmpty}</p>
          ) : lessons.map(lesson => (
            <button type="button" key={lesson.id} className="box"
              style={{ display: 'block', width: '100%', padding: '12px', marginBottom: '10px', textAlign: 'left', cursor: 'pointer' }}
              onClick={() => onNavigate('lesson', lesson.id)}>
              <span style={{ display: 'block', fontSize: '13.5px', fontWeight: 600, marginBottom: '3px' }}>
                📖 {lesson.title}
              </span>
              <span className="legend" style={{ margin: 0 }}>
                {lesson.durationMinutes ? `${lesson.durationMinutes} ${d.minutes}` : lesson.scenarioTitle}
              </span>
            </button>
          ))}
          {!lessonsError && (
            <button type="button" className="btn ghost" onClick={() => onNavigate('lesson')}>
              {d.microCatalog}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
