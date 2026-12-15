-- =============================================================================
-- VoxReady — 02_seed_obligatorio.sql
-- Datos minimos obligatorios para arranque en produccion (sin datos de prueba):
--   1. Rubrica oficial VISUM publicada inicial (v1.0) con 4 areas (100%)
--   2. Descriptores de rubrica VISUM en espanol (12 registros)
--   3. Catalogo fijo de 16 metricas y umbrales iniciales publicados
-- Idempotente: puede re-ejecutarse sin duplicar registros.
-- =============================================================================
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @RubricVersionId UNIQUEIDENTIFIER = '10000000-0000-4000-8000-000000000001';

-- 1. Version de rubrica publicada inicial (solo si no existe ninguna publicada ni esta version)
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_version WHERE id = @RubricVersionId)
BEGIN
    INSERT INTO dbo.rubric_version (id, version_label, status, notes, published_at, created_at)
    VALUES (@RubricVersionId, N'v1.0', N'published', N'Rúbrica inicial publicada VISUM para puesta en marcha.', SYSUTCDATETIME(), SYSUTCDATETIME());
END;

-- 2. Areas oficiales de la rubrica (ponderaciones suman 100%)
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_area WHERE id = '10000000-0000-4000-8000-000000000101')
    INSERT INTO dbo.rubric_area (id, rubric_version_id, area_key, name, channel, criteria, weight, sort_order) VALUES ('10000000-0000-4000-8000-000000000101', @RubricVersionId, N'expression', N'Expresión no verbal', N'imagen/no verbal', N'Contacto visual y postura', 30, 1);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_area WHERE id = '10000000-0000-4000-8000-000000000102')
    INSERT INTO dbo.rubric_area (id, rubric_version_id, area_key, name, channel, criteria, weight, sort_order) VALUES ('10000000-0000-4000-8000-000000000102', @RubricVersionId, N'voice', N'Tono y velocidad de voz', N'voz/prosodia', N'Ritmo, pausas y muletillas', 20, 2);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_area WHERE id = '10000000-0000-4000-8000-000000000103')
    INSERT INTO dbo.rubric_area (id, rubric_version_id, area_key, name, channel, criteria, weight, sort_order) VALUES ('10000000-0000-4000-8000-000000000103', @RubricVersionId, N'coherence', N'Coherencia y mensaje', N'contenido', N'Alineación a mensajes clave y bridging', 35, 3);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_area WHERE id = '10000000-0000-4000-8000-000000000104')
    INSERT INTO dbo.rubric_area (id, rubric_version_id, area_key, name, channel, criteria, weight, sort_order) VALUES ('10000000-0000-4000-8000-000000000104', @RubricVersionId, N'empathy', N'Empatía', N'señal cruzada', N'Congruencia no verbal y calidez', 15, 4);

-- 3. Descriptores de niveles por area
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000201')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000201', '10000000-0000-4000-8000-000000000101', N'high', N'Mantiene contacto visual, una postura estable y gestos que acompañan el mensaje.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000202')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000202', '10000000-0000-4000-8000-000000000101', N'low', N'Evita de forma frecuente el contacto visual o presenta postura y gestos que dificultan el mensaje.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000203')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000203', '10000000-0000-4000-8000-000000000101', N'medium', N'Mantiene el contacto visual y la postura de forma intermitente; algunos gestos distraen.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000204')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000204', '10000000-0000-4000-8000-000000000102', N'high', N'Habla con claridad, ritmo comprensible y pausas que ayudan a seguir las ideas.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000205')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000205', '10000000-0000-4000-8000-000000000102', N'low', N'La falta de claridad, el ritmo o las pausas dificultan comprender el mensaje.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000206')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000206', '10000000-0000-4000-8000-000000000102', N'medium', N'El mensaje se entiende, aunque el ritmo, las pausas o la dicción son irregulares.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000207')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000207', '10000000-0000-4000-8000-000000000103', N'high', N'Organiza las ideas con claridad y mantiene mensajes consistentes con el escenario.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000208')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000208', '10000000-0000-4000-8000-000000000103', N'low', N'Presenta ideas desconectadas o contradictorias que dificultan identificar el mensaje principal.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000209')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000209', '10000000-0000-4000-8000-000000000103', N'medium', N'Comunica la idea principal, pero presenta desorden, repeticiones o conexiones poco claras.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000210')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000210', '10000000-0000-4000-8000-000000000104', N'high', N'Reconoce a las personas afectadas, valida su preocupación y explica cómo se las apoyará.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000211')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000211', '10000000-0000-4000-8000-000000000104', N'low', N'Omite el impacto en las personas afectadas o minimiza sus preocupaciones.', SYSUTCDATETIME(), SYSUTCDATETIME());
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_descriptor WHERE id = '10000000-0000-4000-8000-000000000212')
    INSERT INTO dbo.rubric_descriptor (id, rubric_area_id, level, description, created_at, updated_at) VALUES ('10000000-0000-4000-8000-000000000212', '10000000-0000-4000-8000-000000000104', N'medium', N'Menciona a las personas afectadas, pero reconoce su preocupación de manera general.', SYSUTCDATETIME(), SYSUTCDATETIME());

-- 4. Catalogo de las 16 definiciones de metricas de rubrica
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'voice.wpm')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'voice.wpm', N'voice', N'Ritmo de habla', N'Palabras pronunciadas por minuto.', N'WPM', 60.0, 220.0, 1.0, N'range', N'["warningLow", "optimalLow", "optimalHigh", "warningHigh"]', 1);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'voice.filler_density')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'voice.filler_density', N'voice', N'Densidad de muletillas', N'Proporción de muletillas en el discurso.', N'%', 0.0, 10.0, 0.1, N'range', N'["optimalMax", "warningMax"]', 2);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'voice.prolonged_pause')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'voice.prolonged_pause', N'voice', N'Pausas prolongadas', N'Silencios de más de 1,5 segundos.', N'pausas', 0.0, 10.0, 1.0, N'stepper', N'["optimalMax", "warningMax"]', 3);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'voice.hesitation_pause')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'voice.hesitation_pause', N'voice', N'Pausas de vacilación', N'Titubeos de 0,7 a 1,5 segundos.', N'pausas', 0.0, 15.0, 1.0, N'stepper', N'["optimalMax", "warningMax"]', 4);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'voice.phonation_ratio')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'voice.phonation_ratio', N'voice', N'Ratio de fonación', N'Tiempo de voz activa respecto del total.', N'%', 20.0, 100.0, 1.0, N'range', N'["criticalBelow", "optimalLow", "optimalHigh"]', 5);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'voice.asr_confidence')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'voice.asr_confidence', N'voice', N'Confianza de dicción', N'Confianza fonética promedio del reconocimiento de voz.', N'%', 50.0, 100.0, 1.0, N'range', N'["warningLow", "optimalLow"]', 6);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'vision.eye_contact')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'vision.eye_contact', N'vision', N'Contacto visual', N'Tiempo de mirada hacia la cámara.', N'%', 0.0, 100.0, 1.0, N'range', N'["warningLow", "optimalLow"]', 7);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'vision.posture')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'vision.posture', N'vision', N'Estabilidad de hombros', N'Estabilidad de la postura de hombros.', N'%', 0.0, 100.0, 1.0, N'range', N'["warningLow", "optimalLow"]', 8);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'vision.sway_tolerance')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'vision.sway_tolerance', N'vision', N'Balanceo del torso', N'Variación lateral del torso.', N'std', 0.005, 0.08, 0.001, N'range', N'["optimalMax", "warningMax"]', 9);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'content.red_line_cap')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'content.red_line_cap', N'content', N'Techo por línea roja', N'Puntaje máximo de contenido ante infracción confirmada.', N'pts', 0.0, 50.0, 5.0, N'number', N'["cap"]', 10);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'empathy.victim_recog')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'empathy.victim_recog', N'empathy', N'Reconocimiento del afectado', N'Nivel de prioridad del impacto en las personas.', N'nivel', 1.0, 5.0, 1.0, N'levels', N'["warningLevel", "optimalLevel"]', 11);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'gov.confidence_min')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'gov.confidence_min', N'governance', N'Confianza para auditoría', N'Corte de confianza técnica para revisión.', N'%', 50.0, 95.0, 1.0, N'range', N'["warningLow", "optimalLow"]', 12);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'gov.borderline_delta')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'gov.borderline_delta', N'governance', N'Ventana de puntaje límite', N'Semiamplitud alrededor de 50; observación se extiende 3 puntos más.', N'pts', 1.0, 10.0, 1.0, N'stepper', N'["halfWidth"]', 13);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'gov.disparity_delta')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'gov.disparity_delta', N'governance', N'Disparidad entre canales', N'Diferencia de puntaje entre áreas.', N'pts', 20.0, 70.0, 5.0, N'stepper', N'["normalBelow", "auditAt"]', 14);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'gov.random_sample')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'gov.random_sample', N'governance', N'Muestreo aleatorio', N'Porcentaje de sesiones ordinarias para calibración.', N'%', 0.0, 30.0, 1.0, N'number', N'["rate"]', 15);
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_definition WHERE metric_key = N'gov.agreement_target')
    INSERT INTO dbo.rubric_metric_definition (metric_key, category, label, description, unit, min_value, max_value, step_value, control, threshold_keys, sort_order) VALUES (N'gov.agreement_target', N'governance', N'Acuerdo IA–humano', N'Concordancia de puntuaciones para recalibración.', N'ratio', 0.5, 0.99, 0.01, N'range', N'["warningLow", "optimalLow"]', 16);

-- 5. Umbrales iniciales publicados para las 16 metricas
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'content.red_line_cap')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'content.red_line_cap', N'{"cap": 25.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'empathy.victim_recog')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'empathy.victim_recog', N'{"optimalLevel": 4.0, "warningLevel": 3.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'gov.agreement_target')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'gov.agreement_target', N'{"optimalLow": 0.85, "warningLow": 0.7}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'gov.borderline_delta')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'gov.borderline_delta', N'{"halfWidth": 2.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'gov.confidence_min')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'gov.confidence_min', N'{"optimalLow": 85.0, "warningLow": 70.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'gov.disparity_delta')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'gov.disparity_delta', N'{"auditAt": 50.0, "normalBelow": 35.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'gov.random_sample')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'gov.random_sample', N'{"rate": 10.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'vision.eye_contact')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'vision.eye_contact', N'{"optimalLow": 75.0, "warningLow": 50.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'vision.posture')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'vision.posture', N'{"optimalLow": 75.0, "warningLow": 50.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'vision.sway_tolerance')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'vision.sway_tolerance', N'{"optimalMax": 0.015, "warningMax": 0.035}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'voice.asr_confidence')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'voice.asr_confidence', N'{"optimalLow": 85.0, "warningLow": 70.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'voice.filler_density')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'voice.filler_density', N'{"optimalMax": 1.5, "warningMax": 3.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'voice.hesitation_pause')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'voice.hesitation_pause', N'{"optimalMax": 2.0, "warningMax": 5.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'voice.phonation_ratio')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'voice.phonation_ratio', N'{"criticalBelow": 45.0, "optimalHigh": 85.0, "optimalLow": 60.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'voice.prolonged_pause')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'voice.prolonged_pause', N'{"optimalMax": 1.0, "warningMax": 3.0}');
IF NOT EXISTS (SELECT 1 FROM dbo.rubric_metric_value WHERE rubric_version_id = @RubricVersionId AND metric_key = N'voice.wpm')
    INSERT INTO dbo.rubric_metric_value (rubric_version_id, metric_key, thresholds_json) VALUES (@RubricVersionId, N'voice.wpm', N'{"optimalHigh": 150.0, "optimalLow": 120.0, "warningHigh": 170.0, "warningLow": 100.0}');

COMMIT TRANSACTION;
GO
