import type { BodyEvaluation } from './bodyCalibrationService';

export function bodyEvaluationFeedback(result: BodyEvaluation): string {
  const measures = Object.entries(result.measures ?? {});
  if (measures.some(([, value]) => value.reason === 'incompatible_extractor')) {
    return 'Necesitamos actualizar tu referencia. Selecciona «Volver a registrar mi postura».';
  }
  if (measures.some(([, value]) => value.reason === 'framing_not_comparable')) {
    return 'El encuadre cambió o no podemos compararlo con fiabilidad. Reajusta la cámara o vuelve a registrar tu postura.';
  }
  if (result.status === 'unavailable') {
    return 'No pudimos obtener medidas fiables. Ajusta la luz y el encuadre, repite o continúa sin evaluación corporal.';
  }
  const zones = [['head', 'cabeza'], ['shoulders', 'hombros'], ['torso', 'tronco']];
  const available = zones.filter(([key]) => measures.some(([name, value]) => name.startsWith(key + '.') && value.status === 'observed')).map(([, label]) => label);
  const missing = zones.filter(([key]) => !measures.some(([name, value]) => name.startsWith(key + '.') && value.status === 'observed')).map(([, label]) => label);
  if (result.status === 'partial' && available.length) {
    return `Podemos evaluar ${available.join(' y ')}.${missing.length ? ` ${missing.join(' y ')} quedará sin evaluar.` : ' Algunas medidas quedarán sin evaluar.'}`;
  }
  return result.status === 'partial' ? 'Puedes continuar. Las zonas que no se ven bien quedarán sin evaluar.' : 'Ya puedes continuar con el escenario.';
}
