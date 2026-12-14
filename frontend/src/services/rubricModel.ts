export type RubricAreaKey = 'expression' | 'voice' | 'coherence' | 'empathy';
export type RubricLevel = 'high' | 'medium' | 'low';

const defaultCriteria: Record<RubricAreaKey, Record<RubricLevel, string>> = {
  expression: {
    high: 'Mantiene contacto visual, una postura estable y gestos que acompañan el mensaje.',
    medium: 'Mantiene el contacto visual y la postura de forma intermitente; algunos gestos distraen.',
    low: 'Evita de forma frecuente el contacto visual o presenta postura y gestos que dificultan el mensaje.',
  },
  voice: {
    high: 'Habla con claridad, ritmo comprensible y pausas que ayudan a seguir las ideas.',
    medium: 'El mensaje se entiende, aunque el ritmo, las pausas o la dicción son irregulares.',
    low: 'La falta de claridad, el ritmo o las pausas dificultan comprender el mensaje.',
  },
  coherence: {
    high: 'Organiza las ideas con claridad y mantiene mensajes consistentes con el escenario.',
    medium: 'Comunica la idea principal, pero presenta desorden, repeticiones o conexiones poco claras.',
    low: 'Presenta ideas desconectadas o contradictorias que dificultan identificar el mensaje principal.',
  },
  empathy: {
    high: 'Reconoce a las personas afectadas, valida su preocupación y explica cómo se las apoyará.',
    medium: 'Menciona a las personas afectadas, pero reconoce su preocupación de manera general.',
    low: 'Omite el impacto en las personas afectadas o minimiza sus preocupaciones.',
  },
};

export function prepareRubricAreas(areas: RubricArea[], publishedAreas: RubricArea[] = []): RubricArea[] {
  return areas.map(area => {
    const published = publishedAreas.find(item => item.areaKey === area.areaKey);
    const descriptors = { ...area.descriptors };
    for (const level of ['high', 'medium', 'low'] as const) {
      if (!descriptors[level]?.trim()) {
        descriptors[level] = published?.descriptors[level]?.trim() || defaultCriteria[area.areaKey][level];
      }
    }
    return { ...area, descriptors };
  });
}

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
