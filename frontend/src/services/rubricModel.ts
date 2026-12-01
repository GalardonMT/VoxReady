export type RubricAreaKey = 'expression' | 'voice' | 'coherence' | 'empathy';
export type RubricLevel = 'high' | 'medium' | 'low';

export const rubricLevels: { key: RubricLevel; label: string; hint: string }[] = [
  { key: 'high', label: 'Alto', hint: 'Desempeño sólido y consistente' },
  { key: 'medium', label: 'Medio', hint: 'Desempeño parcial o mejorable' },
  { key: 'low', label: 'Bajo', hint: 'Brechas que requieren atención' },
];

export interface RubricArea {
  id: string;
  areaKey: RubricAreaKey;
  name: string;
  channel: string;
  criteria: string;
  weight: number;
  descriptors: Record<RubricLevel, string>;
}

export interface RubricVersion {
  id: string;
  sourceVersionId: string;
  version: string;
  status: 'draft' | 'published';
  revision: number;
  publishedAt: string | null;
  updatedAt?: string;
  areas: RubricArea[];
  languages: ['es'];
}

export interface RubricState extends RubricVersion {
  draft: RubricVersion | null;
}

export function rubricChanges(areas: RubricArea[]) {
  return areas.map(({ areaKey, weight, descriptors }) => ({ areaKey, weight, descriptors }));
}

export function rubricFingerprint(areas: RubricArea[]): string {
  return JSON.stringify(rubricChanges(areas).sort((a, b) => a.areaKey.localeCompare(b.areaKey)));
}

export function validateRubric(areas: RubricArea[]): string[] {
  const errors: string[] = [];
  const keys = new Set(areas.map(area => area.areaKey));
  if (areas.length !== 4 || keys.size !== 4 ||
      !['expression', 'voice', 'coherence', 'empathy'].every(key => keys.has(key as RubricAreaKey))) {
    errors.push('La rúbrica debe incluir las cuatro áreas de evaluación.');
  }
  if (areas.some(area => !Number.isInteger(area.weight) || area.weight < 5 || area.weight > 60 || area.weight % 5 !== 0)) {
    errors.push('Cada peso debe estar entre 5% y 60%, en pasos de 5%.');
  }
  if (areas.reduce((sum, area) => sum + area.weight, 0) !== 100) {
    errors.push('Los pesos deben sumar exactamente 100%.');
  }
  if (areas.some(area => rubricLevels.some(({ key }) => {
    const text = area.descriptors[key].trim();
    return !text || text.length > 1000;
  }))) {
    errors.push('Completa los tres niveles de cada área (máximo 1.000 caracteres por nivel).');
  }
  return errors;
}

export function rubricDraftPayload(version: RubricVersion, areas: RubricArea[]) {
  return {
    sourceVersionId: version.sourceVersionId,
    draftId: version.status === 'draft' ? version.id : null,
    revision: version.revision,
    areas: rubricChanges(areas),
  };
}
