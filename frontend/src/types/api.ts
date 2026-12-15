export type Role = 'spokesperson' | 'client_admin' | 'master_config';

export interface MasterDashboardResponse {
  generatedAt: string;
  activeClients: number;
  sessionsWeek: {
    timezone: 'UTC';
    period: { from: string; to: string };
    previousPeriod: { from: string; to: string };
    count: number;
    previousCount: number;
    changePercent: number | null;
    changeStatus: 'available' | 'no_previous_sessions';
  };
  pendingReviewCount: number;
  publishedVersion: {
    id: string;
    versionLabel: string;
    versionNumber: number;
    publishedAt: string | null;
  } | null;
  scoreDistribution: {
    population: 'all_completed_current_reports';
    sampleCount: number;
    bins: Array<{
      label: string;
      lowerBound: number;
      upperBound: number;
      upperInclusive: boolean;
      count: number;
    }>;
    mean: number | null;
    standardDeviation: number | null;
    standardDeviationKind: 'population';
    modalRanges: string[];
  };
  quality: {
    status: 'available' | 'no_reviews' | 'no_published_version';
    period: { from: string; to: string };
    rubricVersionId: string | null;
    agreementPercent: number | null;
    sampleCount: number;
    reviewedCases: number;
    kappa: null;
  };
}

export type LifecycleStatus = 'active' | 'archived';
export type ClientStatus = 'active' | 'suspended';
export type MasterOptics = 'empathetic' | 'formal' | 'technical';
export type MasterAudience = 'leadership' | 'frontline' | 'technical';
export type MasterCategory = 'health' | 'operational' | 'reputational';
export type MasterDifficulty = 'basic' | 'intermediate' | 'hard';

export interface ClientInfo {
  hasActiveAdmin?: boolean;
  description?: string | null;
  id: string;
  name: string;
  status?: ClientStatus;
  createdAt?: string;
  updatedAt?: string;
  isDeleted?: boolean;
  deletedAt?: string | null;
}

export interface ClientInput {
  description?: string | null;
  name: string;
  status: ClientStatus;
  spokespersonIds?: string[];
}

export type SpokespersonLinkState = 'available' | 'linked' | 'assigned_elsewhere';

export interface SpokespersonCandidate {
  id: string;
  displayName: string;
  email: string;
  clientId: string | null;
  clientName: string | null;
  linkState: SpokespersonLinkState;
}

export interface SpokespersonLinkResult {
  clientId: string;
  spokespersonIds: string[];
  total: number;
}

export interface ClientSpokesperson {
  id: string;
  displayName: string | null;
  email: string;
  preferredLanguage: 'es' | 'en' | 'pt';
}

export interface ClientUsageSummary {
  assignedSpokespersons: number;
  activeSpokespersons: number;
  participationRate: number;
  completedSessions: number;
  previousCompletedSessions: number;
  sessionChangePct: number | null;
  trainingSeconds: number;
}

export interface ClientUsageSpokesperson {
  id: string;
  displayName: string | null;
  email: string;
  lastActivityAt: string | null;
  completedSessions: number;
  trainingSeconds: number;
  activityStatus: 'active' | 'low_activity' | 'not_started';
}

export interface ClientUsageResponse {
  periodDays: 7 | 30 | 90;
  summary: ClientUsageSummary;
  statusBreakdown: { completed: number; inProgress: number; abandoned: number };
  trend: Array<{ activityDate: string; sessions: number; activeSpokespersons: number }>;
  scenarios: Array<{ scenarioId: string; title: string; sessions: number; activeSpokespersons: number }>;
  spokespersons: ClientUsageSpokesperson[];
  recentActivity: Array<{
    id: string;
    type: 'session_completed' | 'session_activity' | 'microlesson_completed' | 'microlesson_started';
    displayName: string;
    title: string;
    occurredAt: string;
  }>;
}

export type ClientRecentActivityItem = ClientUsageResponse['recentActivity'][number];

export interface ClientRecentActivityPage {
  items: ClientRecentActivityItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export type ClientParticipationStatus = 'active' | 'low_activity' | 'inactive' | 'not_started';

export interface ClientSpokespersonDetail {
  spokesperson: ClientSpokesperson & {
    lastActivityAt: string | null;
    participationStatus: ClientParticipationStatus;
    inactiveDays: number | null;
  };
  periodDays: 7 | 30 | 90;
  summary: {
    completedSessions: number;
    trainingSeconds: number;
    scenariosUsed: number;
    completedMicrolessons: number;
  };
  statusBreakdown: { completed: number; inProgress: number; abandoned: number };
  trend: ClientUsageResponse['trend'];
  scenarios: ClientUsageResponse['scenarios'];
  alerts: Array<{
    type: 'not_started' | 'inactive' | 'abandoned_sessions' | 'pending_lessons' | 'unused_scenarios';
    severity: 'warning' | 'attention' | 'info';
    message: string;
  }>;
}

export interface ClientSpokespersonSession {
  id: string;
  scenarioId: string | null;
  scenarioTitle: string;
  status: 'completed' | 'in_progress' | 'abandoned';
  activityAt: string;
  durationSeconds: number | null;
}

export interface ClientSpokespersonMicrolesson {
  assignmentId: string;
  id: string;
  title: string;
  scenarioTitle: string;
  status: MicrolessonAssignmentStatus;
  durationMinutes: number;
  assignedAt: string;
  startedAt: string | null;
  completedAt: string | null;
}

export interface ClientPagedResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface MasterQuestion {
  id: string;
  text: string;
  sortOrder?: number;
  sequenceNo?: number;
  status: LifecycleStatus;
}

export interface MasterScenarioInput {
  title: string;
  category: MasterCategory;
  difficulty: MasterDifficulty;
  estimatedMinutes: number;
  clientId: string;
  questionIds: string[];
}

export interface MasterScenarioFull extends MasterScenarioInput {
  id: string;
  clientName: string;
  questionCount: number;
  status: LifecycleStatus;
  questions: MasterQuestion[];
}

export interface MasterTopicInput {
  name: string;
  context: string;
  optics: MasterOptics;
  audience: MasterAudience;
  keyMessages: string[];
  redLines: string[];
  questions: (string | { id?: string; text: string })[];
}

export interface MasterTopicListItem {
  id: string;
  name: string;
  context: string;
  optics: MasterOptics;
  audience: MasterAudience;
  status: LifecycleStatus;
  questionCount: number;
  scenarioCount: number;
  clients: ClientInfo[];
}

export interface MasterTopicFull extends Omit<MasterTopicInput, 'questions'> {
  id: string;
  status: LifecycleStatus;
  questions: MasterQuestion[];
  scenarios: MasterScenarioFull[];
}

export interface UserSession {
  userId: string;
  email: string;
  displayName: string;
  role: Role;
  clientId: string | null;
  clientName: string;
  clientLogo?: string;
  initials: string;
  preferredLanguage: 'es' | 'en' | 'pt';
}

export type ScenarioCategory = 'Todos' | 'Sanitaria' | 'Reputacional' | 'Operativa';
export type InternalAudience = 'Dirección' | 'Planta' | 'Técnicos';
export type InstitutionalOptics = 'Empática' | 'Formal' | 'Técnica';

export interface Scenario {
  id: string;
  name: string;
  category: 'Sanitaria' | 'Reputacional' | 'Operativa';
  context: string;
  audience: InternalAudience;
  difficulty: 'Fácil' | 'Intermedio' | 'Difícil';
  estimatedMinutes: number;
  questionsCount: number;
  languages: string[];
  imageUrl?: string;
}

export interface DemoMicrolesson {
  id: string;
  title: string;
  durationMinutes: number;
  objective: string;
  videoPlaceholder: string;
  exampleAnalysis: string;
  relatedScenarioId?: string;
}

export interface MicrolessonInput {
  clientId: string;
  scenarioId: string;
  title: string;
  topicTag: string | null;
  durationMinutes: number | null;
  learningObjective: string;
  theoryContent: string;
  exampleContent: string | null;
  status: LifecycleStatus;
}

export interface Microlesson extends MicrolessonInput {
  id: string;
  clientName: string;
  scenarioTitle: string;
  hasVideo: boolean;
  videoFileName?: string | null;
  videoContentType?: string | null;
  videoSizeBytes?: number | null;
  createdAt?: string;
  updatedAt?: string;
}

export type MicrolessonAssignmentStatus = 'assigned' | 'in_progress' | 'completed' | 'revoked';

export interface SpokespersonMicrolesson {
  id: string;
  clientId: string;
  clientName: string;
  scenarioId: string;
  scenarioTitle: string;
  title: string;
  topicTag: string | null;
  durationMinutes: number | null;
  learningObjective: string;
  hasVideo: boolean;
  status: LifecycleStatus;
  createdAt?: string;
  updatedAt?: string;
  assignmentId: string | null;
  assignmentStatus: MicrolessonAssignmentStatus | null;
  canOpen: boolean;
  canPractice: boolean;
  sortOrder: number | null;
  assignedAt?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
  revokedAt?: string | null;
}

export interface SpokespersonMicrolessonDetail extends SpokespersonMicrolesson {
  theoryContent: string;
  exampleContent: string | null;
}

export interface MicrolessonCatalog {
  items: SpokespersonMicrolesson[];
  history: SpokespersonMicrolesson[];
  total: number;
}

export interface MicrolessonRecommendations {
  items: SpokespersonMicrolesson[];
  total: number;
}

export interface MicrolessonAssignment {
  id: string;
  clientId: string;
  microlessonId: string;
  userId: string;
  userDisplayName: string;
  userEmail: string;
  status: MicrolessonAssignmentStatus;
  sortOrder: number;
  assignedAt: string;
  startedAt: string | null;
  completedAt: string | null;
  revokedAt: string | null;
}

export interface MicrolessonSpokesperson {
  id: string;
  displayName: string;
  email: string;
}

export interface MicrolessonScenario {
  id: string;
  title: string;
  status: LifecycleStatus;
}

export interface PracticeSessionState {
  id: string;
  scenarioId: string;
  scenarioName: string;
  currentQuestionIndex: number;
  totalQuestions: number;
  currentQuestionText: string;
  isPaused: boolean;
  elapsedSeconds: number;
}

export interface MultimodalAnalysisStep {
  id: 'content' | 'voice' | 'image' | 'fusion';
  label: string;
  status: 'done' | 'running' | 'pending';
}

export interface CreateSessionResponse {
  sessionId: string;
  status: string;
  scenarioId: string;
  createdAt: string;
}

export type RetentionKeepMode = 'full_recording' | 'metrics_only';

export type RecordingUnavailableReason =
  | 'metrics_only'
  | 'expired'
  | 'deleted'
  | 'storage_unconfigured';

export interface EffectiveRetentionPolicy {
  version: string;
  keep: RetentionKeepMode;
  termDays: number | null;
}

export interface MasterRetentionPolicyCurrent extends EffectiveRetentionPolicy {
  id: string | null;
  effectiveFrom: string | null;
  isDefault: boolean;
}

export interface MasterRetentionPolicyVersion extends EffectiveRetentionPolicy {
  id: string;
  isCurrent: boolean;
  effectiveFrom: string | null;
  createdBy: string | null;
  createdByName: string | null;
  createdByEmail: string | null;
}

export interface MasterRetentionPolicyResponse {
  clientId: string;
  clientName: string;
  current: MasterRetentionPolicyCurrent;
  history: MasterRetentionPolicyVersion[];
  changed?: boolean;
}

export interface RetentionSweepItem {
  sessionId: string;
  internalSessionId: string;
  clientId: string;
  reason: 'metrics_only' | 'expired';
  expiresAt: string | null;
  policyVersion: string;
  blobPaths: string[];
  action: 'would_purge_media' | 'purged_media';
  blobsDeleted?: number;
  blobsMissing?: number;
}

export interface RetentionSweepLabelingItem {
  caseId: string;
  sessionId: string;
  clientId: string;
  caseStatus: string;
  reason: string;
  evidencePath: string;
  action: 'would_purge_labeling_evidence' | 'purged_labeling_evidence';
  blobOutcome?: 'deleted' | 'missing';
}

export interface RetentionSweepSummary {
  status: 'completed' | 'completed_with_errors' | 'skipped_locked';
  dryRun: boolean;
  startedAt: string | null;
  finishedAt?: string | null;
  clientId: string | null;
  batchSize: number;
  labelingEvidenceMaxDays: number;
  sessionsScanned: number;
  sessionsEligible: number;
  sessionsPurged: number;
  blobsDeleted: number;
  blobsAlreadyMissing: number;
  labelingCasesScanned: number;
  labelingEvidenceEligible: number;
  labelingEvidencePurged: number;
  labelingPendingPreserved: number;
  errors: Array<{ scope: string; sessionId?: string; caseId?: string; error: string }>;
  items: RetentionSweepItem[];
  labelingItems: RetentionSweepLabelingItem[];
}

export interface RetentionAuditEventItem {
  id: string;
  clientId: string | null;
  actorUserId: string | null;
  actorName: string | null;
  actorEmail: string | null;
  eventType:
    | 'retention_job_completed'
    | 'retention_media_purged'
    | 'retention_evidence_purged'
    | string;
  entityType: string | null;
  entityId: string | null;
  detail: Record<string, unknown>;
  occurredAt: string | null;
}

export interface RetentionAuditListResponse {
  items: RetentionAuditEventItem[];
  total: number;
}

export type DeletionRequestScope = 'single_session' | 'all_recordings' | 'full_account';
export type DeletionRequestStatus = 'pending' | 'completed' | 'rejected';

export interface DeletionExecutionSummary {
  accountAnonymized: boolean;
  labelingEvidencePurged: number;
  recordingBlobsDeleted: number;
  reportBlobsDeleted: number;
  sessionsErased: number;
}

export interface SpokespersonDeletionRequest {
  id: string;
  scope: DeletionRequestScope;
  sessionId: string | null;
  externalSessionId: string | null;
  scenarioTitle: string | null;
  reason: string | null;
  status: DeletionRequestStatus;
  requestedAt: string | null;
  processedAt: string | null;
  resolutionNote: string | null;
  executionSummary: DeletionExecutionSummary | null;
}

export interface MasterDeletionRequest extends SpokespersonDeletionRequest {
  clientId: string;
  clientName: string | null;
  subjectUserId: string;
  subjectDisplayName: string;
  subjectEmail: string | null;
  processedBy: string | null;
  processedByName: string | null;
}

export interface ProcessDeletionRequestPayload {
  decision: 'approve' | 'reject';
  resolutionNote?: string | null;
}

export interface RecordingUrlResponse {
  uploadUrl: string;
  blobPath: string;
  expiresAt: string;
  maxSizeBytes: number;
}

export interface AreaScore {
  name: string;
  channel: string;
  score: number;
  criteria?: string;
  weight?: string;
}

export interface CoachReport {
  sessionId: string;
  scenarioName: string;
  date: string;
  globalScore: number;
  goodAspects: string[];
  improveAspects: string[];
  crossSignalQuote: string;
  areas: AreaScore[];
  metrics?: Record<string, unknown>;
  recordingUrl?: string | null;
  recordingAvailable?: boolean;
  recordingUnavailableReason?: RecordingUnavailableReason | null;
  recordingExpiresAt?: string | null;
  retentionPolicy?: EffectiveRetentionPolicy | null;
  durationSeconds?: number;
}

export interface VisumExecutive {
  sintesisEjecutiva?: {
    diagnosticoGeneral?: string;
    fortalezaPrincipal?: string;
    focoDesarrollo?: string;
    continuidadRecomendada?: string;
  };
  formulaRecomendada?: string;
  hallazgosTransversales?: string;
  recomendacionesProximasVocerias?: string[];
  consideracionFinal?: string;
}

export interface MetricsSummary {
  eyeContactPct?: number;
  shoulderStabilityScore?: number;
  wpm?: number;
  fillerWordsCount?: number;
  fillerWordsDensityPct?: number;
  durationSeconds?: number;
}

export interface DialogueTurnEvaluation {
  pertinenceStatus: 'responde' | 'delimita' | 'evade' | 'incompleta';
  impact: 'positivo' | 'neutro' | 'riesgo';
  keyMessagesUsed?: string[];
  controlTechnique?: 'bridging' | 'flagging' | 'hooking' | 'ninguna';
  redLineRisk?: 'ninguno' | 'flanco_abierto' | 'infraccion';
  briefObservation?: string;
}

export interface DialogueTurnVoiceMetrics {
  wordCount: number;
  wpm: number;
  phonationRatioPct: number;
  prolongedPauses: number;
  hesitationPauses: number;
  fillersCount: number;
  fillers?: string[];
}

export interface DialogueTurnVisionMetrics {
  eyeContactPct: number;
  shoulderStabilityScore?: number;
  handsVisiblePct: number;
  framesAnalyzed: number;
}

export interface DialogueTurnReportItem {
  turnId?: string;
  turnIndex: number;
  baseSequenceNo: number;
  turnKind: 'base' | 'follow_up';
  parentTurnId?: string | null;
  questionText: string;
  transcript: string;
  triggerReason?: string | null;
  startOffsetMs?: number | null;
  endOffsetMs?: number | null;
  durationSeconds?: number | null;
  asrStatus?: string;
  evaluation?: DialogueTurnEvaluation;
  voiceMetrics?: DialogueTurnVoiceMetrics;
  visionMetrics?: DialogueTurnVisionMetrics;
}

export type BodyBaselineZone = 'head' | 'shoulders' | 'torso' | 'hands';

export interface BodyBaselineComparison {
  mode: 'personal_baseline' | 'standard';
  status?: 'ready' | 'pending' | 'skipped' | 'failed' | 'none';
  qualityStatus?: 'good' | 'partial' | 'poor' | null;
  visibleZones?: BodyBaselineZone[];
  excludedZones?: BodyBaselineZone[];
  personalizedPostureScore?: number;
  zoneScores?: Partial<Record<'head' | 'shoulders' | 'torso' | 'stability', number>>;
  sustainedDeviations?: Record<string, number>;
  deltas?: Record<string, number | null>;
  observations?: string[];
  excludedNotice?: string | null;
  perTurnChanges?: Array<{ turnIndex: number; sustainedChanges: string[] }>;
}

export interface ReportRubricConfig {
  rubricVersionId?: string;
  versionLabel?: string;
  areaWeights?: Partial<Record<'expression' | 'voice' | 'coherence' | 'empathy', number>>;
  thresholds?: Record<string, Record<string, number>>;
}

export interface FullVisumReport {
  sessionId: string;
  status: string;
  overallScore: number;
  scenarioTitle?: string;
  generatedAt?: string;
  recordingUrl?: string | null;
  recordingAvailable?: boolean;
  recordingUnavailableReason?: RecordingUnavailableReason | null;
  recordingExpiresAt?: string | null;
  retentionPolicy?: EffectiveRetentionPolicy | null;
  durationSeconds?: number;
  rubricConfig?: ReportRubricConfig;
  narrative: {
    strengths: string[];
    improvements: string[];
    crossSignal: string;
    visum?: VisumExecutive;
  };
  areaScores: { area: string; value: number; weight?: number }[];
  visumExecutive?: VisumExecutive;
  metricsSummary?: MetricsSummary;
  metrics?: {
    vision?: {
      eyeContactPct?: number;
      shoulderStabilityScore?: number;
      bodySwayStd?: number;
      handsVisiblePct?: number;
      handsActivePct?: number;
      totalFramesAnalyzed?: number;
      frames_analyzed?: number;
      bodyBaseline?: BodyBaselineComparison;
    };
    audio?: {
      palabrasTotales?: number;
      duracionSegundos?: number;
      tiempoVozActivaSegundos?: number;
      wpmGlobal?: number;
      ratioFonacion?: number;
      pausasVacilacion?: number;
      pausasProlongadas?: number;
      densidadMuletillasPct?: number;
      muletillasDetectadas?: string[];
      scoreWpm?: number;
      scoreFluidez?: number;
      scoreDiccion?: number;
    };
    judge?: {
      puntajeGlobal100?: number;
      infraccionLineaRoja?: boolean;
      evidenciaLineaRoja?: string | null;
      reconocimientoAfectados?: {
        nivel?: number;
        score?: number;
        criterio?: string;
      };
      dimensiones?: Record<
        string,
        {
          nivel: number;
          score: number;
          criterio: string;
          evidencia?: string;
          tecnicasDetectadas?: string[];
          fraseTransicion?: string;
          mensajesCumplidos?: string[];
          mensajesOmitidos?: string[];
        }
      >;
      feedback?: Record<string, unknown>;
      evaluacionPorTurno?: Array<DialogueTurnEvaluation & { turnIndex: number }>;
    };
  };
  transcript?: string;
  dialogueTurns?: DialogueTurnReportItem[];
}

export interface ProgressTrend {
  sessions: string[]; // e.g. ['S1', 'S2', 'S3', 'S4', 'S5']
  expression: number[];
  tone: number[];
  coherence: number[];
  empathy: number[];
}

export interface ActionableRecommendation {
  id: string;
  title: string;
  description: string;
  lessonId: string;
  lessonTitle: string;
}

export type LabelingCaseStatus = 'pending' | 'reviewed';
export type LabelingCaseSort = 'date_desc' | 'date_asc' | 'score_asc' | 'score_desc' | 'speaker_asc' | 'speaker_desc';
export type LabelingQueueReason = 'critical' | 'borderline' | 'disparity' | 'routine';
export type LabelingLeaseState = 'available' | 'owned' | 'locked_by_other' | 'expired' | 'not_claimable';

export interface LabelingClientSummary {
  code: string;
  displayName: string;
}

export interface LabelingReviewSummary {
  reviewId: string;
  reviewNo: number;
  reviewerCode: string;
  submittedAt: string;
}

export interface LabelingCase {
  caseId: string;
  caseNumber: string;
  status: LabelingCaseStatus;
  queueReason: LabelingQueueReason;
  reasonDetail: Record<string, unknown>;
  client: LabelingClientSummary;
  speakerCode: string;
  speakerName: string;
  rubricVersionId: string;
  scenario: {
    id: string;
    title: string;
  };
  session: {
    startedAt: string | null;
    finishedAt: string | null;
    durationSeconds: number | null;
  };
  report: {
    reportId: string;
    generatedAt: string;
    overallScore: number | null;
  };
  criticalAreas: Array<{
    areaKey: string;
    label: string;
    value: number;
  }>;
  lease: {
    state: LabelingLeaseState;
    ownerCode: string | null;
    expiresAt: string | null;
  };
  latestReview: LabelingReviewSummary | null;
}

export interface LabelingCaseListResponse {
  items: LabelingCase[];
  total: number;
  limit: number;
  page: number;
  totalPages: number;
  unfilteredTotal: number;
}

export interface LabelingScenarioDetail {
  id: string;
  title: string;
  category: string;
  difficulty: string;
  estimatedMinutes: number;
  context: string;
  optics: string;
  audience: string;
  clientName: string;
  questions: Array<{ sequenceNo: number; text: string }>;
  redLines: string[];
}

export interface LabelingRubricArea {
  areaId: string;
  areaKey: 'expression' | 'voice' | 'coherence' | 'empathy';
  label: string;
  aiValue: number | null;
  editable: boolean;
}

export interface LabelingMetricObservation {
  valueType: 'decimal' | 'integer';
  canonicalUnit: string;
  conversion: string;
  technicalMin: number | null;
  technicalMax: number | null;
}

export interface LabelingMetric {
  metricKey: string;
  categoryKey: string;
  metricKind: 'observation' | 'configuration' | 'aggregate_target';
  label: string;
  availability: 'available' | 'unknown' | 'not_emitted';
  aiValue: number | null;
  unit: string;
  precision: number;
  mappingVersion: number;
  observation: LabelingMetricObservation | null;
  editable: boolean;
  unavailableReason: string | null;
  publishedThresholds: Record<string, number>;
}

export interface LabelingCaseDetail extends LabelingCase {
  speakerId: string;
  contentRevision: number;
  sourceStatus: 'complete' | 'partial' | 'ambiguous';
  sourceIssues: string[];
  snapshotSchemaVersion: number;
  rubric: {
    rubricVersionId: string;
    areas: LabelingRubricArea[];
  };
  metricGroups: Array<{
    categoryKey: string;
    label: string;
    metrics: LabelingMetric[];
  }>;
  recording: {
    availability: 'available' | 'unavailable';
    durationSeconds: number | null;
  };
  currentReview: LabelingReviewSummary | null;
}

export interface LabelingLease {
  caseId: string;
  leaseToken: string;
  leaseGeneration: number;
  contentRevision: number;
  expiresAt: string;
  serverTime: string;
  readOnly: boolean;
}

export interface LabelingRecordingTicket {
  url: string;
  expiresAt: string;
  contentType: string;
  durationSeconds: number | null;
  etag: string;
  blobVersionId: string | null;
}

export interface LabelingRubricCorrectionRequest {
  areaId: string;
  correctedValue: number;
  comment: string | null;
}

export interface LabelingMetricCorrectionRequest {
  metricKey: string;
  correctedValue: number;
  comment: string | null;
}

export interface LabelingReviewRequest {
  leaseToken: string;
  leaseGeneration: number;
  expectedContentRevision: number;
  idempotencyKey: string;
  supersedesReviewId: string | null;
  overallComment: string;
  rubricCorrections: LabelingRubricCorrectionRequest[];
  metricCorrections: LabelingMetricCorrectionRequest[];
}

export interface LabelingReview {
  reviewId: string;
  caseId: string;
  reviewNo: number;
  reviewerCode: string;
  isCurrent: boolean;
  supersedesReviewId: string | null;
  submittedAt: string;
  contentRevision: number;
  overallComment: string;
  rubricCorrections: Array<{
    areaKey: string;
    aiValue: number;
    correctedValue: number;
    comment: string | null;
  }>;
  metricCorrections: Array<{
    metricKey: string;
    aiValue: number;
    correctedValue: number;
    unit: string;
    comment: string | null;
  }>;
}

export interface LabelingReviewListResponse {
  items: LabelingReview[];
  total: number;
}

export interface LabelingQualityAggregate {
  sampleCount: number;
  meanAiValue: number | null;
  meanCorrectedValue: number | null;
  meanDelta: number | null;
  meanAbsoluteError: number | null;
  changedCount: number;
  increasedCount: number;
  decreasedCount: number;
  unchangedCount: number;
}

export interface LabelingRubricQualityAggregate extends LabelingQualityAggregate {
  rubricVersionId: string;
  areaKey: string;
}

export interface LabelingRubricAgreement {
  rubricVersionId: string;
  reviewedCases: number;
  sampleCount: number;
  meanAbsoluteError: number;
  agreementPercent: number;
}

export interface LabelingMetricQualityAggregate extends LabelingQualityAggregate {
  metricKey: string;
  mappingVersion: number;
  unit: string;
}

export interface LabelingQualitySummary {
  period: { from: string | null; to: string | null };
  currentReviewsOnly: boolean;
  reviewedCases: number;
  rubricAgreement: LabelingRubricAgreement[];
  rubricAreas: LabelingRubricQualityAggregate[];
  metrics: LabelingMetricQualityAggregate[];
  categories: Array<{
    categoryKey: string;
    reviewedMetricCount: number;
    changedCount: number;
  }>;
}

export interface TurnInterval {
  questionId: string;
  sequenceNo: number;
  startOffsetMs: number;
  endOffsetMs: number;
  questionText?: string;
}

export interface SessionHistoryItem {
  sessionId: string;
  scenarioId: string;
  scenarioTitle: string;
  scenarioDescription?: string | null;
  createdAt: string;
  practicedAt?: string;
  status: string;
  overallScore: number;
  hasReport: boolean;
}
