import os
import re
import time
import json
import uuid
import datetime
from typing import Optional, Dict, Any, Tuple, List
try:
    from utils.logger import get_logger
    from services.keyvault_service import get_secret
    from config.scoring_rules import DynamicRubricConfig, DEFAULT_METRIC_THRESHOLDS
except (ImportError, ValueError):
    try:
        from worker.utils.logger import get_logger
        from worker.services.keyvault_service import get_secret
        from worker.config.scoring_rules import DynamicRubricConfig, DEFAULT_METRIC_THRESHOLDS
    except (ImportError, ValueError):
        from core.scoring_rules import DynamicRubricConfig, DEFAULT_METRIC_THRESHOLDS

logger = get_logger("services.db_service")


def guid_output_converter(raw_bytes) -> Optional[str]:
    """Decode SQL Server UNIQUEIDENTIFIER (pyodbc.SQL_GUID) to lowercase RFC 4122 UUID."""
    if raw_bytes is None:
        return None
    if isinstance(raw_bytes, memoryview):
        raw_bytes = raw_bytes.tobytes()
    if isinstance(raw_bytes, (bytes, bytearray)):
        if len(raw_bytes) == 16:
            return str(uuid.UUID(bytes_le=bytes(raw_bytes)))
        text = bytes(raw_bytes).decode("ascii", errors="strict").strip().strip("{}")
        return str(uuid.UUID(text))
    text = str(raw_bytes).strip().strip("{}")
    return str(uuid.UUID(text))


def canonical_identifier(value) -> str:
    """Normalize valid UUID strings to lowercase; preserve non-UUID opaque identifiers."""
    if value is None:
        return ""
    if isinstance(value, uuid.UUID):
        return str(value)
    text = str(value).strip()
    if not text:
        return ""
    try:
        return str(uuid.UUID(text))
    except (ValueError, TypeError, AttributeError):
        return text



USER_AREA_PROGRESS_REFRESH_DML = """
;WITH target_actor AS (
    SELECT user_id,client_id
    FROM dbo.session
    WHERE id=? AND is_deleted=0
),
current_reports AS (
    SELECT r.id,r.session_id,
           ROW_NUMBER() OVER (
               PARTITION BY r.session_id
               ORDER BY r.generated_at DESC,r.id DESC
           ) AS report_position
    FROM dbo.report r
    JOIN dbo.session s ON s.id=r.session_id
    JOIN target_actor actor
      ON actor.user_id=s.user_id AND actor.client_id=s.client_id
    WHERE r.is_current=1 AND s.status='completed' AND s.is_deleted=0
),
ranked_area_scores AS (
    SELECT a.report_id,a.rubric_area_id,ra.area_key,a.value,
           ROW_NUMBER() OVER (
               PARTITION BY a.report_id,ra.area_key
               ORDER BY a.id DESC
           ) AS score_position
    FROM dbo.area_score a
    JOIN dbo.rubric_area ra ON ra.id=a.rubric_area_id
),
scored_sessions AS (
    SELECT s.user_id,a.rubric_area_id,a.area_key,a.value,
           COALESCE(s.finished_at,s.updated_at,s.created_at) AS session_at,
           ROW_NUMBER() OVER (
               PARTITION BY s.user_id,a.area_key
               ORDER BY COALESCE(s.finished_at,s.updated_at,s.created_at) DESC,s.id DESC
           ) AS area_position,
           LEAD(a.value) OVER (
               PARTITION BY s.user_id,a.area_key
               ORDER BY COALESCE(s.finished_at,s.updated_at,s.created_at) DESC,s.id DESC
           ) AS previous_value
    FROM dbo.session s
    JOIN target_actor actor
      ON actor.user_id=s.user_id AND actor.client_id=s.client_id
    JOIN current_reports r ON r.session_id=s.id AND r.report_position=1
    JOIN ranked_area_scores a ON a.report_id=r.id AND a.score_position=1
    WHERE s.status='completed' AND s.is_deleted=0
),
session_totals AS (
    SELECT s.user_id,COUNT_BIG(DISTINCT s.id) AS sessions_count,
           MAX(COALESCE(s.finished_at,s.updated_at,s.created_at)) AS last_session_at
    FROM dbo.session s
    JOIN target_actor actor
      ON actor.user_id=s.user_id AND actor.client_id=s.client_id
    WHERE s.status='completed' AND s.is_deleted=0
      AND EXISTS (
          SELECT 1 FROM current_reports r
          WHERE r.session_id=s.id AND r.report_position=1
      )
    GROUP BY s.user_id
),
latest AS (
    SELECT scored.user_id,scored.rubric_area_id,scored.value AS current_value,
           CASE WHEN scored.previous_value IS NULL THEN NULL
                ELSE scored.value-scored.previous_value END AS delta_value,
           CONVERT(INT,totals.sessions_count) AS sessions_count,
           totals.last_session_at
    FROM scored_sessions scored
    JOIN session_totals totals ON totals.user_id=scored.user_id
    WHERE scored.area_position=1
)
MERGE dbo.user_area_progress WITH (HOLDLOCK) AS target
USING latest AS source
   ON target.user_id=source.user_id
  AND target.rubric_area_id=source.rubric_area_id
WHEN MATCHED THEN UPDATE SET
    current_value=source.current_value,
    [delta]=source.delta_value,
    sessions_count=source.sessions_count,
    last_session_at=source.last_session_at,
    updated_at=SYSUTCDATETIME()
WHEN NOT MATCHED THEN INSERT (
    id,user_id,rubric_area_id,current_value,[delta],sessions_count,
    last_session_at,created_at,updated_at
) VALUES (
    NEWID(),source.user_id,source.rubric_area_id,source.current_value,
    source.delta_value,source.sessions_count,source.last_session_at,
    SYSUTCDATETIME(),SYSUTCDATETIME()
);
"""

LINKED_SCHEDULE_COMPLETE_DML = """
UPDATE sch
SET sch.status = 'completed', sch.updated_at = SYSUTCDATETIME()
FROM dbo.schedule sch
JOIN dbo.session s ON s.id = sch.session_id
WHERE sch.session_id = ?
  AND sch.user_id = s.user_id AND sch.client_id = s.client_id
  AND sch.status = 'scheduled'
"""


class DatabaseService:
    """
    Servicio de conexión resiliente para Azure SQL Serverless (sqldb-voxready).
    Implementa reintentos con retroceso exponencial (exponential backoff) para
    manejar el cold-start cuando la base de datos se encuentra auto-pausada.
    """

    def __init__(
        self,
        connection_string: Optional[str] = None,
        max_retries: int = 3,
        retry_delay_seconds: float = 15.0,
    ):
        self.connection_string = (
            connection_string
            or os.getenv("SQL_CONNECTION_STRING")
            or get_secret("SQL_CONNECTION_STRING")
            or os.getenv("DATABASE_URL")
            or get_secret("DATABASE_URL")
        )
        self.max_retries = max_retries
        self.retry_delay_seconds = retry_delay_seconds

    def _normalize_connection_string(self, conn_str: str) -> str:
        """
        Asegura que la cadena de conexión tenga el driver instalado compatible
        (ODBC Driver 18 en Linux / Docker, o fallback en Windows) y opciones seguras.
        """
        import pyodbc

        installed_drivers = pyodbc.drivers()
        preferred_drivers = [
            "ODBC Driver 18 for SQL Server",
            "ODBC Driver 17 for SQL Server",
            "SQL Server",
        ]
        chosen_driver = None
        for d in preferred_drivers:
            if d in installed_drivers:
                chosen_driver = d
                break

        if chosen_driver and "Driver={" in conn_str:
            conn_str = re.sub(r"Driver=\{[^}]+\}", f"Driver={{{chosen_driver}}}", conn_str, flags=re.IGNORECASE)
            if chosen_driver == "SQL Server":
                conn_str = re.sub(r";Encrypt=[^;]+", "", conn_str, flags=re.IGNORECASE)
                conn_str = re.sub(r";TrustServerCertificate=[^;]+", "", conn_str, flags=re.IGNORECASE)
        elif chosen_driver and "DRIVER=" not in conn_str.upper():
            conn_str = f"DRIVER={{{chosen_driver}}};{conn_str}"

        # Parámetros recomendados para Azure SQL si es Driver 18 o 17
        if chosen_driver != "SQL Server":
            if "Encrypt=" not in conn_str and "ENCRYPT=" not in conn_str:
                conn_str += ";Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"

        return conn_str

    def _get_connection(self):
        """
        Intenta conectar a Azure SQL con reintentos para tolerar el tiempo de
        despertar de Azure SQL Serverless (Auto-paused resume time: ~15 a 45s).
        """
        if not self.connection_string:
            raise ValueError(
                "No se encontró la cadena de conexión SQL_CONNECTION_STRING ni DATABASE_URL para Azure SQL."
            )

        try:
            import pyodbc
        except ImportError:
            raise ImportError(
                "El paquete 'pyodbc' es requerido para conectar a Azure SQL Serverless. "
                "Instálelo con 'pip install pyodbc'."
            )

        conn_str = self._normalize_connection_string(self.connection_string)

        last_error = None
        for attempt in range(1, self.max_retries + 1):
            try:
                logger.info(
                    f"Conectando a Azure SQL Serverless (intento {attempt}/{self.max_retries})..."
                )
                conn = pyodbc.connect(conn_str, timeout=30)
                if hasattr(conn, "add_output_converter") and hasattr(pyodbc, "SQL_GUID"):
                    conn.add_output_converter(pyodbc.SQL_GUID, guid_output_converter)
                logger.info("Conexión exitosa a Azure SQL Database.")
                return conn
            except pyodbc.Error as e:
                last_error = e
                error_msg = str(e)
                logger.warning(
                    f"Error al conectar con Azure SQL (intento {attempt}/{self.max_retries}): {error_msg}"
                )

                if attempt < self.max_retries:
                    sleep_time = self.retry_delay_seconds * (1.5 ** (attempt - 1))
                    logger.info(
                        f"Esperando {sleep_time:.1f}s para que Azure SQL despierte del estado Auto-paused..."
                    )
                    time.sleep(sleep_time)

        logger.error(
            f"No se pudo establecer conexión con Azure SQL tras {self.max_retries} intentos: {last_error}"
        )
        raise last_error

    def get_connection(self):
        """Alias público de _get_connection compatible con gestor de contexto with."""
        return self._get_connection()

    def get_session_context(self, session_id: str, job_id: str) -> Dict[str, Any]:
        """Carga solo la sesion y el job persistidos, con su escenario y rubrica."""
        if not session_id or not job_id:
            raise ValueError("La sesion y el job son obligatorios.")
        try:
            internal_id = str(uuid.UUID(str(session_id)))
        except (TypeError, ValueError, AttributeError):
            internal_id = None

        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT s.id, s.client_id, s.user_id, s.scenario_id,
                       s.rubric_version_id, sc.title, t.context, t.optics,
                       t.audience, t.id, j.rubric_version_id, s.external_session_id,
                       sc.difficulty
                FROM dbo.analysis_job j
                JOIN dbo.session s ON s.id = j.session_id
                JOIN dbo.app_user u ON u.id = s.user_id
                                   AND u.client_id = s.client_id
                                   AND (u.is_deleted IS NULL OR u.is_deleted = 0)
                JOIN dbo.scenario sc ON sc.id = s.scenario_id
                                     AND sc.client_id = s.client_id
                JOIN dbo.topic t ON t.id = sc.topic_id
                                AND (t.client_id IS NULL OR t.client_id = s.client_id)
                WHERE j.id = ? AND (s.external_session_id = ? OR s.id = ?)
                  AND s.is_deleted = 0 AND sc.is_deleted = 0 AND t.is_deleted = 0
            """, job_id, str(session_id), internal_id)
            row = cur.fetchone()
            if row is None:
                raise LookupError("Job o sesion no encontrada para este cliente.")
            if any(row[index] is None for index in (1, 2, 3, 4)):
                raise ValueError("La sesion carece de cliente, usuario, escenario o rubrica.")
            if row[10] is not None and str(row[10]).lower() != str(row[4]).lower():
                raise ValueError("La rubrica del job no coincide con la sesion.")

            cur.execute("""
                SELECT text FROM dbo.topic_key_message
                WHERE topic_id = ? AND status = 'active' ORDER BY sort_order
            """, row[9])
            key_messages = [message[0] for message in cur.fetchall()]

            red_lines = []
            try:
                cur.execute("""
                    SELECT text FROM dbo.topic_red_line
                    WHERE topic_id = ? AND (status IS NULL OR status = 'active')
                    ORDER BY sort_order ASC
                """, row[9])
                red_lines = [rl[0] for rl in cur.fetchall()]
            except Exception as ex_rl:
                logger.warning(f"Aviso al consultar dbo.topic_red_line, intentando fallback dbo.red_line: {ex_rl}")
                try:
                    cur.execute("""
                        SELECT text FROM dbo.red_line
                        WHERE topic_id = ? ORDER BY sort_order ASC
                    """, row[9])
                    red_lines = [rl[0] for rl in cur.fetchall()]
                except Exception:
                    red_lines = []

            cur.execute("""
                SELECT id, area_key, weight FROM dbo.rubric_area
                WHERE rubric_version_id = ?
            """, row[4])
            areas = {area[1]: {"id": str(area[0]), "weight": area[2]}
                     for area in cur.fetchall()}
            return {
                "session_id": str(row[0]),
                "external_session_id": row[11],
                "client_id": str(row[1]),
                "user_id": str(row[2]),
                "scenario": {
                    "scenario_id": str(row[3]),
                    "title": row[5],
                    "context": row[6],
                    "optics": row[7],
                    "audience": row[8],
                    "difficulty": str(row[12]).strip() if len(row) > 12 and row[12] else "intermediate",
                    "key_messages": key_messages,
                    "red_lines": red_lines,
                },
                "rubric_version_id": str(row[4]),
                "rubric_areas": areas,
            }

    def _resolve_session_id(self, cur, session_id: str) -> str:
        """Resuelve una sesion existente; nunca fabrica un identificador."""
        cur.execute("SELECT id FROM dbo.session WHERE external_session_id=? AND is_deleted=0", str(session_id))
        row = cur.fetchone()
        if row:
            return str(row[0])
        try:
            internal_id = str(uuid.UUID(str(session_id)))
        except (TypeError, ValueError, AttributeError):
            raise LookupError("Sesion no encontrada.") from None
        cur.execute("SELECT id FROM dbo.session WHERE id=? AND is_deleted=0", internal_id)
        row = cur.fetchone()
        if row:
            return str(row[0])
        raise LookupError("Sesion no encontrada.")

    def has_persisted_report(self, job_id: str, session_id: str) -> bool:
        """Comprueba si el job ya confirmó un informe para esta sesión."""
        try:
            valid_job_uuid = str(uuid.UUID(str(job_id)))
        except (TypeError, ValueError, AttributeError):
            valid_job_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, str(job_id)))
        with self._get_connection() as conn:
            try:
                cur = conn.cursor()
                cur.execute(
                    """IF @@TRANCOUNT=0 BEGIN TRANSACTION;
                       DECLARE @lock_result int;
                       EXEC @lock_result=sys.sp_getapplock
                           @Resource=?, @LockMode='Exclusive',
                           @LockOwner='Transaction', @LockTimeout=30000;
                       IF @lock_result < 0
                           THROW 51000, 'No fue posible confirmar el estado del job.', 1;""",
                    f"voxready:analysis-job:{valid_job_uuid}",
                )
                valid_session_uuid = self._resolve_session_id(cur, session_id)
                cur.execute(
                    """SELECT TOP (1) 1
                         FROM dbo.report
                        WHERE analysis_job_id=? AND session_id=?""",
                    valid_job_uuid,
                    valid_session_uuid,
                )
                exists = cur.fetchone() is not None
                conn.commit()
                return exists
            except Exception:
                conn.rollback()
                raise

    def finalize_session_analysis(
        self,
        session_id: str,
        overall_score: int,
        visum_report: Dict[str, Any],
        area_scores: Dict[str, int],
        rubric_version_id: str,
        rubric_areas: Dict[str, Any],
        job_id: Optional[str] = None,
    ) -> str:
        """
        Persiste atómicamente el informe y sus áreas, completa la sesión,
        refresca ``user_area_progress`` y completa su agenda vinculada.
        """
        valid_job_uuid = None
        if job_id:
            try:
                valid_job_uuid = str(uuid.UUID(str(job_id)))
            except Exception:
                valid_job_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, str(job_id)))
        report_id = str(uuid.uuid4())
        strengths_list = visum_report.get("desempeno_observado", {}).get("fortalezas", [])
        improvements_list = visum_report.get("desempeno_observado", {}).get("oportunidades_desarrollo", [])
        cross_signal = str(visum_report.get("observacion_senal_cruzada", ""))[:1000]

        strengths_json = json.dumps(strengths_list, ensure_ascii=False)
        improvements_json = json.dumps(improvements_list, ensure_ascii=False)

        conn = self._get_connection()
        valid_session_uuid = session_id
        try:
            cur = conn.cursor()
            valid_session_uuid = self._resolve_session_id(cur, session_id)

            # Un redelivery del mismo job puede ocurrir despues de confirmar el
            # informe, pero antes de materializar los pipelines o el caso de
            # etiquetado. Reutilizar ese informe permite reanudar el flujo sin
            # crear otra version ni degradar una sesion ya completada.
            if valid_job_uuid:
                lock_resource = f"voxready:analysis-job:{valid_job_uuid}"
                cur.execute("""
                    IF @@TRANCOUNT=0 BEGIN TRANSACTION;
                    DECLARE @lock_result int;
                    EXEC @lock_result=sys.sp_getapplock
                        @Resource=?, @LockMode='Exclusive',
                        @LockOwner='Transaction', @LockTimeout=15000;
                    IF @lock_result < 0
                        THROW 51000, 'No fue posible serializar la persistencia del job.', 1;
                """, lock_resource)
                cur.execute("""
                    SELECT TOP (2) id,session_id,rubric_version_id
                    FROM dbo.report WITH (UPDLOCK,HOLDLOCK)
                    WHERE analysis_job_id=?
                    ORDER BY generated_at,id
                """, valid_job_uuid)
                existing_reports = list(cur.fetchall())
                if len(existing_reports) > 1:
                    raise ValueError("El job tiene mas de un informe persistido.")
                if existing_reports:
                    existing = existing_reports[0]
                    same_identity = (
                        str(existing[1]).lower() == str(valid_session_uuid).lower()
                        and str(existing[2]).lower() == str(rubric_version_id).lower()
                    )
                    if not same_identity:
                        raise ValueError(
                            "El informe persistido para el job no coincide con la sesion o rubrica."
                        )

                    cur.execute("""
                        UPDATE dbo.session
                           SET status='completed',
                               finished_at=COALESCE(finished_at,SYSUTCDATETIME()),
                               updated_at=SYSUTCDATETIME()
                         WHERE id=? AND status<>'completed'
                    """, valid_session_uuid)
                    conn.commit()
                    logger.info(
                        "Reutilizando Report ID %s ya persistido para el job %s.",
                        existing[0],
                        valid_job_uuid,
                    )
                    return str(existing[0])

            # 1. Insertar en report con analysis_job_id
            cur.execute("""
                INSERT INTO report (
                    id, session_id, analysis_job_id, rubric_version_id, overall_score,
                    narrative_strengths, narrative_improvements, cross_signal_observation,
                    version_no, is_current, generated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 1, SYSUTCDATETIME())
            """, (
                report_id,
                valid_session_uuid,
                valid_job_uuid,
                rubric_version_id,
                int(round(overall_score)),
                strengths_json,
                improvements_json,
                cross_signal,
            ))

            # 2. Insertar los 4 puntajes por área en area_score
            for area_key, score_val in area_scores.items():
                area_meta = rubric_areas.get(area_key)
                if area_meta and "id" in area_meta:
                    rubric_area_id = area_meta["id"]
                    cur.execute("""
                        INSERT INTO area_score (id, report_id, rubric_area_id, value)
                        VALUES (NEWID(), ?, ?, ?)
                    """, (
                        report_id,
                        rubric_area_id,
                        int(round(score_val)),
                    ))

            # 3. Actualizar session a completed
            cur.execute("""
                UPDATE session
                SET status = 'completed', finished_at = SYSUTCDATETIME(), updated_at = SYSUTCDATETIME()
                WHERE id = ?
            """, valid_session_uuid)

            # 4. Refrescar el resumen de progreso del mismo vocero/cliente.
            cur.execute(USER_AREA_PROGRESS_REFRESH_DML, valid_session_uuid)

            # 5. Completar únicamente la cita desde la que nació esta sesión.
            cur.execute(LINKED_SCHEDULE_COMPLETE_DML, valid_session_uuid)

            conn.commit()
            logger.info(f"Sesión {valid_session_uuid} finalizada y persistida con Report ID: {report_id} (Job: {valid_job_uuid})")
            return report_id
        except Exception as e:
            conn.rollback()
            logger.error(f"Error persistiendo informe en SQL para {session_id} ({valid_session_uuid}): {e}")
            # El estado operacional lo decide el orquestador despues del
            # rollback. Mantenerlo fuera de esta transaccion evita que un
            # redelivery concurrente degrade una sesion que otro worker ya
            # completo correctamente.
            raise
        finally:
            conn.close()

    def update_question_responses(
        self,
        session_id: str,
        turn_responses: List[Dict[str, Any]]
    ):
        """
        Actualiza el texto transcrito de la respuesta (response_text) para cada pregunta
        en la tabla session_question.
        """
        if not turn_responses:
            return

        with self._get_connection() as conn:
            cur = conn.cursor()
            valid_session_uuid = self._resolve_session_id(cur, session_id)
            for tr in turn_responses:
                q_id = tr.get("questionId") or tr.get("question_id") or ""
                seq = tr.get("sequenceNo") or tr.get("sequence_no") or 1
                resp_text = (tr.get("transcript") or tr.get("response_text") or "").strip()
                q_text = tr.get("questionText") or tr.get("question_text")

                try:
                    q_uuid = str(uuid.UUID(str(q_id)))
                except Exception:
                    q_uuid = None

                # 1. Intentar actualizar response_text en fila existente
                if q_uuid:
                    cur.execute("""
                        UPDATE session_question
                        SET response_text = ?, updated_at = SYSUTCDATETIME()
                        WHERE session_id = ? AND (question_id = ? OR sequence_no = ?)
                    """, (resp_text, valid_session_uuid, q_uuid, seq))
                else:
                    cur.execute("""
                        UPDATE session_question
                        SET response_text = ?, updated_at = SYSUTCDATETIME()
                        WHERE session_id = ? AND sequence_no = ?
                    """, (resp_text, valid_session_uuid, seq))

                # 2. Si no existía la fila, resolver question_id válido y crearla (sin question_text)
                if cur.rowcount == 0:
                    real_q_uuid = q_uuid
                    if real_q_uuid:
                        cur.execute("SELECT id FROM question WHERE id = ?", real_q_uuid)
                        if not cur.fetchone():
                            real_q_uuid = None

                    if not real_q_uuid:
                        cur.execute("""
                            SELECT sq.question_id 
                            FROM scenario_question sq
                            JOIN session s ON s.scenario_id = sq.scenario_id
                            WHERE s.id = ? AND sq.sequence_no = ?
                        """, (valid_session_uuid, seq))
                        sq_row = cur.fetchone()
                        if sq_row:
                            real_q_uuid = str(sq_row[0])

                    if not real_q_uuid:
                        cur.execute("SELECT TOP 1 id FROM question")
                        any_q = cur.fetchone()
                        real_q_uuid = str(any_q[0]) if any_q else None

                    if real_q_uuid:
                        cur.execute("""
                            INSERT INTO session_question (
                                id, session_id, question_id, sequence_no, asked_at, response_text, created_at, updated_at
                            )
                            VALUES (NEWID(), ?, ?, ?, SYSUTCDATETIME(), ?, SYSUTCDATETIME(), SYSUTCDATETIME())
                        """, (
                            valid_session_uuid,
                            real_q_uuid,
                            seq,
                            resp_text
                        ))
            conn.commit()
            logger.info(f"Respuestas transcritas de {len(turn_responses)} preguntas actualizadas en session_question para sesión {valid_session_uuid}")

    def get_session_turns(self, session_id: str) -> List[Dict[str, Any]]:
        """Lee los turnos persistidos en dbo.session_turn para la sesión (vacío si es legacy)."""
        try:
            with self._get_connection() as conn:
                cur = conn.cursor()
                valid_session_uuid = self._resolve_session_id(cur, session_id)
                cur.execute(
                    """
                    SELECT id, session_id, session_question_id, parent_turn_id,
                           base_sequence_no, turn_index, followup_depth, turn_kind,
                           question_text, followup_generated, followup_question_text,
                           followup_trigger_reason, start_offset_ms, end_offset_ms,
                           audio_duration_sec, speech_time_sec, silence_time_sec,
                           phonation_ratio, acoustic_pauses_json, transcript,
                           words_json, asr_status, asr_error
                    FROM dbo.session_turn
                    WHERE session_id = ?
                    ORDER BY turn_index ASC
                    """,
                    valid_session_uuid,
                )
                turns: List[Dict[str, Any]] = []
                for row in cur.fetchall():
                    try:
                        words = json.loads(row[20]) if row[20] else []
                    except Exception:
                        words = []
                    try:
                        acoustic_pauses = json.loads(row[18]) if row[18] else []
                    except Exception:
                        acoustic_pauses = []
                    turns.append(
                        {
                            "turn_id": str(row[0]),
                            "session_id": str(row[1]),
                            "session_question_id": str(row[2]) if row[2] else None,
                            "parent_turn_id": str(row[3]) if row[3] else None,
                            "base_sequence_no": int(row[4]),
                            "turn_index": int(row[5]),
                            "followup_depth": int(row[6]),
                            "turn_kind": str(row[7]),
                            "question_text": str(row[8] or ""),
                            "followup_generated": bool(row[9]),
                            "followup_question_text": row[10],
                            "followup_trigger_reason": row[11],
                            "start_offset_ms": row[12],
                            "end_offset_ms": row[13],
                            "audio_duration_sec": float(row[14]) if row[14] is not None else 0.0,
                            "speech_time_sec": float(row[15]) if row[15] is not None else 0.0,
                            "silence_time_sec": float(row[16]) if row[16] is not None else 0.0,
                            "phonation_ratio": float(row[17]) if row[17] is not None else 0.0,
                            "acoustic_pauses": acoustic_pauses,
                            "transcript": str(row[19] or ""),
                            "words": words,
                            "asr_status": str(row[21] or "pending"),
                            "asr_error": row[22],
                        }
                    )
                return turns
        except Exception as exc:
            if "Invalid object name" in str(exc) or "session_turn" in str(exc):
                logger.info("Tabla dbo.session_turn no disponible aún; operando en modo legacy.")
                return []
            logger.warning(f"Aviso consultando dbo.session_turn para {session_id}: {exc}")
            return []

    def update_turn_worker_fallback(
        self,
        *,
        turn_id: str,
        session_id: str,
        session_question_id: Optional[str],
        base_sequence_no: int,
        turn_kind: str,
        transcript: str,
        words: List[Dict[str, Any]],
        acoustics: Dict[str, Any],
    ) -> None:
        """Persiste la transcripción y acústica de fallback calculadas por el worker en dbo.session_turn."""
        with self._get_connection() as conn:
            cur = conn.cursor()
            valid_session_uuid = self._resolve_session_id(cur, session_id)
            cur.execute(
                """
                UPDATE dbo.session_turn
                SET transcript = ?,
                    words_json = ?,
                    audio_duration_sec = ?,
                    speech_time_sec = ?,
                    silence_time_sec = ?,
                    phonation_ratio = ?,
                    acoustic_pauses_json = ?,
                    asr_status = 'fallback_worker',
                    asr_error = NULL,
                    updated_at = SYSUTCDATETIME()
                WHERE id = ?
                """,
                (
                    transcript,
                    json.dumps(words, ensure_ascii=False),
                    acoustics.get("total_duration_sec"),
                    acoustics.get("speech_time_sec"),
                    acoustics.get("silence_time_sec"),
                    acoustics.get("phonation_ratio"),
                    json.dumps(acoustics.get("pausas_prolongadas_acusticas", []), ensure_ascii=False),
                    turn_id,
                ),
            )
            if turn_kind == "base" and transcript:
                if session_question_id:
                    cur.execute(
                        """
                        UPDATE dbo.session_question
                        SET response_text = ?, updated_at = SYSUTCDATETIME()
                        WHERE id = ? AND session_id = ?
                        """,
                        (transcript, session_question_id, valid_session_uuid),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE dbo.session_question
                        SET response_text = ?, updated_at = SYSUTCDATETIME()
                        WHERE session_id = ? AND sequence_no = ?
                        """,
                        (transcript, valid_session_uuid, base_sequence_no),
                    )
            conn.commit()

    def get_session_body_baseline(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Lee la línea base corporal registrada en dbo.session_body_baseline para la sesión."""
        try:
            with self._get_connection() as conn:
                cur = conn.cursor()
                valid_session_uuid = self._resolve_session_id(cur, session_id)
                cur.execute(
                    """
                    SELECT id, session_id, client_id, status, quality_status,
                           duration_sec, frames_analyzed, visible_zones_json,
                           excluded_zones_json, baseline_metrics_json, error_message
                    FROM dbo.session_body_baseline
                    WHERE session_id = ?
                    """,
                    valid_session_uuid,
                )
                row = cur.fetchone()
                if not row:
                    return None
                try:
                    visible_zones = json.loads(row[7]) if row[7] else []
                except Exception:
                    visible_zones = []
                try:
                    excluded_zones = json.loads(row[8]) if row[8] else []
                except Exception:
                    excluded_zones = []
                try:
                    baseline_metrics = json.loads(row[9]) if row[9] else None
                except Exception:
                    baseline_metrics = None
                return {
                    "id": canonical_identifier(row[0]),
                    "sessionId": canonical_identifier(row[1]),
                    "clientId": canonical_identifier(row[2]),
                    "status": str(row[3] or "none").lower(),
                    "qualityStatus": str(row[4]).lower() if row[4] else None,
                    "durationSeconds": float(row[5]) if row[5] is not None else None,
                    "framesAnalyzed": int(row[6]) if row[6] is not None else None,
                    "visibleZones": visible_zones if isinstance(visible_zones, list) else [],
                    "excludedZones": excluded_zones if isinstance(excluded_zones, list) else [],
                    "baselineMetrics": baseline_metrics if isinstance(baseline_metrics, dict) else None,
                    "errorMessage": str(row[10]) if row[10] else None,
                }
        except Exception as exc:
            msg = str(exc).lower()
            if "session_body_baseline" in msg and ("invalid object name" in msg or "42s02" in msg):
                logger.info("Tabla dbo.session_body_baseline no disponible aún; usando evaluación postural estándar.")
                return None
            logger.warning(f"Aviso consultando dbo.session_body_baseline para {session_id}: {exc}")
            return None

    def upsert_session_body_baseline(
        self,
        *,
        session_id: str,
        client_id: str,
        status: str,
        quality_status: Optional[str] = None,
        duration_sec: Optional[float] = None,
        frames_analyzed: Optional[int] = None,
        visible_zones: Optional[List[str]] = None,
        excluded_zones: Optional[List[str]] = None,
        baseline_metrics: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Persiste atómicamente (MERGE) el resultado de calibración corporal para la sesión."""
        vis_json = json.dumps(list(visible_zones or []), ensure_ascii=False)
        exc_json = json.dumps(list(excluded_zones or []), ensure_ascii=False)
        metrics_json = json.dumps(baseline_metrics, ensure_ascii=False) if baseline_metrics is not None else None
        clean_error = str(error_message).strip()[:500] if error_message else None
        try:
            with self._get_connection() as conn:
                cur = conn.cursor()
                valid_session_uuid = self._resolve_session_id(cur, session_id)
                resolved_client_id = canonical_identifier(client_id)
                if not resolved_client_id:
                    cur.execute("SELECT client_id FROM dbo.session WHERE id = ?", valid_session_uuid)
                    c_row = cur.fetchone()
                    resolved_client_id = canonical_identifier(c_row[0]) if c_row else ""
                if not resolved_client_id:
                    raise ValueError("No se pudo resolver client_id para guardar la línea base corporal.")
                cur.execute(
                    """
                    MERGE dbo.session_body_baseline WITH (HOLDLOCK) AS target
                    USING (SELECT ? AS session_id, ? AS client_id) AS source
                       ON target.session_id = source.session_id
                    WHEN MATCHED AND target.client_id = source.client_id THEN
                        UPDATE SET
                            status = ?,
                            quality_status = ?,
                            duration_sec = ?,
                            frames_analyzed = ?,
                            visible_zones_json = ?,
                            excluded_zones_json = ?,
                            baseline_metrics_json = ?,
                            error_message = ?,
                            updated_at = SYSUTCDATETIME()
                    WHEN NOT MATCHED THEN
                        INSERT (
                            id, session_id, client_id, status, quality_status,
                            duration_sec, frames_analyzed, visible_zones_json,
                            excluded_zones_json, baseline_metrics_json, error_message,
                            created_at, updated_at
                        )
                        VALUES (
                            NEWID(), source.session_id, source.client_id, ?, ?,
                            ?, ?, ?, ?, ?, ?, SYSUTCDATETIME(), SYSUTCDATETIME()
                        );
                    """,
                    valid_session_uuid,
                    resolved_client_id,
                    status,
                    quality_status,
                    duration_sec,
                    frames_analyzed,
                    vis_json,
                    exc_json,
                    metrics_json,
                    clean_error,
                    status,
                    quality_status,
                    duration_sec,
                    frames_analyzed,
                    vis_json,
                    exc_json,
                    metrics_json,
                    clean_error,
                )
                conn.commit()
        except Exception as exc:
            msg = str(exc).lower()
            if "session_body_baseline" in msg and ("invalid object name" in msg or "42s02" in msg):
                logger.warning("Tabla dbo.session_body_baseline no existe aún; omitiendo persistencia SQL en worker.")
                return
            raise

    save_analysis_report = finalize_session_analysis

    def update_session_status(
        self,
        session_id: str,
        status: str,
    ) -> bool:
        """
        Actualiza el estado de la sesión ('processing', 'completed', 'failed').
        """
        with self._get_connection() as conn:
            cur = conn.cursor()
            valid_session_uuid = self._resolve_session_id(cur, session_id)
            if status == "failed":
                cur.execute("""
                    UPDATE session
                    SET status = 'failed', updated_at = SYSUTCDATETIME()
                    WHERE id = ? AND status <> 'completed'
                """, valid_session_uuid)
            else:
                cur.execute("""
                    UPDATE session
                    SET status = ?, updated_at = SYSUTCDATETIME()
                    WHERE id = ?
                """, (status, valid_session_uuid))
            conn.commit()
            return True

    def get_rubric_config(self, version_id: str) -> DynamicRubricConfig:
        """Load the session's exact immutable version; never substitute today's rubric.

        Historical versions without metric rows retain the legacy numeric defaults.
        Database errors fail the analysis rather than assigning another version's scores.
        """
        cfg = DynamicRubricConfig()
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""SELECT id,version_label FROM dbo.rubric_version
                              WHERE id=? AND status='published'""", version_id)
            row = cursor.fetchone()
            if not row:
                raise ValueError('La versión de rúbrica de la sesión no está publicada.')
            cfg.rubric_version_id, cfg.version_code = str(row[0]), str(row[1])
            cursor.execute('SELECT area_key,weight FROM dbo.rubric_area WHERE rubric_version_id=?', version_id)
            weights = {str(key): float(weight) / 100.0 for key, weight in cursor.fetchall()}
            if (set(weights) != set(cfg.area_weights) or any(w < 0 or w > 1 for w in weights.values())
                    or abs(sum(weights.values()) - 1.0) > 0.00001):
                raise ValueError('Los pesos de la rúbrica de la sesión son inválidos.')
            cfg.area_weights = weights
            cursor.execute('SELECT metric_key,thresholds_json FROM dbo.rubric_metric_value WHERE rubric_version_id=?', version_id)
            values = list(cursor.fetchall())
            if values and (len(values) != len(cfg.thresholds) or {r[0] for r in values} != set(cfg.thresholds)):
                raise ValueError('Las métricas de la rúbrica de la sesión están incompletas.')
            for key, raw in values:
                cfg.thresholds[key] = json.loads(raw)
            cursor.execute("""SELECT a.area_key,d.level,d.description FROM dbo.rubric_descriptor d
                              JOIN dbo.rubric_area a ON a.id=d.rubric_area_id
                              WHERE a.rubric_version_id=?""", version_id)
            for key, level, text in cursor.fetchall():
                cfg.descriptors.setdefault(key, {})[level] = text
        return cfg

    def get_active_rubric_config(self) -> DynamicRubricConfig:
        """
        Lee la última versión publicada en dbo.rubric_version y sus 16 límites desde dbo.rubric_metric_value.
        Si falla o es una versión histórica sin filas (ej. v0.4), opera con el fallback estático.
        """
        cfg = DynamicRubricConfig()
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # 1. Obtener la última versión publicada (priorizando la que tenga métricas cargadas)
                try:
                    cursor.execute("""
                        SELECT TOP 1 rv.id, rv.version_label
                        FROM dbo.rubric_version rv
                        WHERE rv.status = 'published'
                        ORDER BY 
                            CASE WHEN EXISTS (
                                SELECT 1 FROM dbo.rubric_metric_value rmv WHERE rmv.rubric_version_id = rv.id
                            ) THEN 0 ELSE 1 END,
                            rv.created_at DESC
                    """)
                    row = cursor.fetchone()
                except Exception:
                    cursor.execute("""
                        SELECT TOP 1 rv.id, rv.version_code
                        FROM dbo.rubric_version rv
                        WHERE rv.status = 'published'
                        ORDER BY 
                            CASE WHEN EXISTS (
                                SELECT 1 FROM dbo.rubric_metric_value rmv WHERE rmv.rubric_version_id = rv.id
                            ) THEN 0 ELSE 1 END,
                            rv.created_at DESC
                    """)
                    row = cursor.fetchone()

                if not row:
                    return cfg

                cfg.rubric_version_id = str(row[0])
                cfg.version_code = str(row[1]) if row[1] else "published"

                # 2. Cargar pesos de dbo.rubric_area para esta versión
                try:
                    cursor.execute("""
                        SELECT area_key, weight
                        FROM dbo.rubric_area
                        WHERE rubric_version_id = ?
                    """, (cfg.rubric_version_id,))
                    area_rows = cursor.fetchall()
                except Exception:
                    cursor.execute("""
                        SELECT code, weight
                        FROM dbo.rubric_area
                        WHERE rubric_version_id = ?
                    """, (cfg.rubric_version_id,))
                    area_rows = cursor.fetchall()

                for area_code, weight_val in area_rows:
                    key = str(area_code).lower().strip()
                    if key in cfg.area_weights and weight_val is not None:
                        w = float(weight_val)
                        cfg.area_weights[key] = w / 100.0 if w > 1.0 else w

                # 3. Cargar los 16 límites desde dbo.rubric_metric_value
                cursor.execute("""
                    SELECT metric_key, thresholds_json
                    FROM dbo.rubric_metric_value
                    WHERE rubric_version_id = ?
                """, (cfg.rubric_version_id,))
                for metric_key, thresholds_raw in cursor.fetchall():
                    if metric_key and thresholds_raw:
                        parsed = json.loads(thresholds_raw) if isinstance(thresholds_raw, str) else thresholds_raw
                        if isinstance(parsed, dict):
                            base = cfg.thresholds.get(metric_key, {}).copy()
                            base.update({k: float(v) for k, v in parsed.items() if v is not None})
                            cfg.thresholds[metric_key] = base
        except Exception as exc:
            logger.warning(f"Usando DynamicRubricConfig por defecto tras excepción SQL: {exc}")
        return cfg

    def create_labeling_case_if_needed(self, report_id: str) -> str:
        """Create or return the canonical labeling case for an exact report."""
        if not str(report_id or "").strip():
            raise ValueError("report_id es obligatorio para crear el caso de etiquetado.")
        try:
            from worker.services.labeling_runtime import (
                ensure_labeling_case_for_report,
                runtime_enabled,
            )
        except ImportError:
            from services.labeling_runtime import (
                ensure_labeling_case_for_report,
                runtime_enabled,
            )

        if not runtime_enabled():
            raise RuntimeError("El runtime de etiquetado está deshabilitado.")

        with self.get_connection() as conn:
            result = ensure_labeling_case_for_report(
                conn.cursor(), str(report_id), materialize=True
            )
            case_id = result.get("caseId") if result else None
            if not case_id:
                raise RuntimeError("La creación canónica no devolvió un caso.")
            conn.commit()
        logger.info(f"Caso de etiquetado canónico creado/asegurado: {case_id}")
        return str(case_id)

