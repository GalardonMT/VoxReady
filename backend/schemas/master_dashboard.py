"""Read-only contract for the global master dashboard."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class DashboardPeriod(BaseModel):
    from_: datetime = Field(alias="from")
    to: datetime


class DashboardWeek(BaseModel):
    timezone: Literal["UTC"] = "UTC"
    period: DashboardPeriod
    previousPeriod: DashboardPeriod
    count: int = Field(ge=0)
    previousCount: int = Field(ge=0)
    changePercent: float | None
    changeStatus: Literal["available", "no_previous_sessions"]


class DashboardVersion(BaseModel):
    id: str
    versionLabel: str
    versionNumber: int
    publishedAt: datetime | None


class DashboardBin(BaseModel):
    label: str
    lowerBound: int
    upperBound: int
    upperInclusive: bool
    count: int = Field(ge=0)


class DashboardDistribution(BaseModel):
    population: Literal["all_completed_current_reports"] = "all_completed_current_reports"
    sampleCount: int = Field(ge=0)
    bins: list[DashboardBin]
    mean: float | None
    standardDeviation: float | None
    standardDeviationKind: Literal["population"] = "population"
    modalRanges: list[str]


class DashboardQuality(BaseModel):
    status: Literal["available", "no_reviews", "no_published_version"]
    period: DashboardPeriod
    rubricVersionId: str | None
    agreementPercent: float | None = Field(ge=0, le=100)
    sampleCount: int = Field(ge=0)
    reviewedCases: int = Field(ge=0)
    kappa: None = None

    @model_validator(mode="after")
    def validate_sample(self):
        if self.status == "available":
            if (not self.rubricVersionId or self.agreementPercent is None
                    or self.sampleCount == 0 or self.reviewedCases == 0):
                raise ValueError("El acuerdo disponible requiere una muestra y versión de rúbrica.")
        elif (self.agreementPercent is not None or self.sampleCount != 0
              or self.reviewedCases != 0
              or (self.status == "no_reviews" and not self.rubricVersionId)
              or (self.status == "no_published_version" and self.rubricVersionId is not None)):
            raise ValueError("No se puede publicar acuerdo sin una muestra válida.")
        return self


class MasterDashboardResponse(BaseModel):
    generatedAt: datetime
    activeClients: int = Field(ge=0)
    sessionsWeek: DashboardWeek
    pendingReviewCount: int = Field(ge=0)
    publishedVersion: DashboardVersion | None
    scoreDistribution: DashboardDistribution
    quality: DashboardQuality
