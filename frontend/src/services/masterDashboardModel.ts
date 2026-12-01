import type { MasterDashboardResponse } from '../types/api';

// A display warning, not a statistical confidence claim.
export const DASHBOARD_SMALL_SAMPLE_CASES = 20;

export function dashboardQualityHasSmallSample(quality: MasterDashboardResponse['quality'] | null | undefined): boolean {
  return quality?.status === 'available' && quality.reviewedCases < DASHBOARD_SMALL_SAMPLE_CASES;
}

export function dashboardBars(distribution: MasterDashboardResponse['scoreDistribution']) {
  const maximum = Math.max(0, ...distribution.bins.map(bin => bin.count));
  return distribution.bins.map((bin, index) => ({
    ...bin,
    x: 30 + index * 45,
    height: maximum ? bin.count / maximum * 96 : 0,
    modal: maximum > 0 && bin.count === maximum,
  }));
}

export function dashboardNumber(value: number | null | undefined, language: string, signed = false): string {
  if (value == null) return '—';
  return new Intl.NumberFormat(language, {
    maximumFractionDigits: 2,
    ...(signed ? { signDisplay: 'exceptZero' as const } : {}),
  }).format(value);
}
