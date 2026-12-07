import type { SessionSetup, sessionFlowService } from './sessionFlowService';
import type { progressService } from './progressService';

type SessionService = Pick<typeof sessionFlowService, 'createSession' | 'getSession'>;

// SQL Server puede devolver UUID en mayúsculas; los alias y otros IDs conservan su semántica.
const UUID_IDENTIFIER = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function canonicalIdentifier(value: string): string {
  return UUID_IDENTIFIER.test(value) ? value.toLowerCase() : value;
}

function sameIdentifier(received: unknown, expected: string): boolean {
  return typeof received === 'string' && canonicalIdentifier(received) === canonicalIdentifier(expected);
}

export function createScheduledScenarioStarter(
  service: SessionService,
  scheduleService: Pick<typeof progressService, 'startSchedule'>,
  scheduleId: string,
) {
  return createScenarioStarter({
    async createSession(scenarioId) {
      const started = await scheduleService.startSchedule(scheduleId, scenarioId);
      if (!sameIdentifier(started.scheduleId, scheduleId)) throw new Error('La sesión no corresponde a la práctica agendada.');
      return started;
    },
    getSession: (id, signal) => service.getSession(id, signal),
  });
}

// Una instancia por catálogo autenticado. No persiste claves ni sesiones en storage.
export function createScenarioStarter(service: SessionService, makeKey = () => crypto.randomUUID()) {
  const attempts = new Map<string, { key: string; sessionId?: string }>();
  let pending: { request: string; promise: Promise<SessionSetup> } | null = null;

  return {
    start(scenarioId: string, language: string, signal?: AbortSignal): Promise<SessionSetup> {
      if (signal?.aborted) return Promise.reject(new Error('La preparación fue cancelada.'));
      const request = JSON.stringify([canonicalIdentifier(scenarioId), language]);
      if (pending) {
        return pending.request === request
          ? pending.promise
          : Promise.reject(new Error('Ya hay una práctica en preparación.'));
      }
      const attempt = attempts.get(request) ?? { key: makeKey() };
      attempts.set(request, attempt);
      const promise = (async () => {
        if (!attempt.sessionId) {
          const created = await service.createSession(scenarioId, attempt.key, language);
          if (!sameIdentifier(created.scenarioId, scenarioId) || typeof created.sessionId !== 'string' || !created.sessionId) {
            throw new Error('La sesión no corresponde al escenario elegido.');
          }
          attempt.sessionId = created.sessionId;
        }
        if (signal?.aborted) throw new Error('La preparación fue cancelada.');
        const setup = await service.getSession(attempt.sessionId, signal);
        if (signal?.aborted) throw new Error('La preparación fue cancelada.');
        if (!sameIdentifier(setup.sessionId, attempt.sessionId) || !sameIdentifier(setup.scenarioId, scenarioId) ||
            !Array.isArray(setup.questions) || !setup.questions.length) {
          throw new Error('No se pudo preparar la sesión del escenario elegido.');
        }
        attempts.delete(request);
        return setup;
      })().finally(() => { pending = null; });
      pending = { request, promise };
      return promise;
    },
  };
}
