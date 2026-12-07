"""Contratos de lectura del catálogo y del detalle para el vocero."""
from typing import Literal

from pydantic import BaseModel, Field


class CatalogScenarioResponse(BaseModel):
    id: str
    title: str
    context: str
    category: Literal['health', 'reputational', 'operational']
    audience: Literal['leadership', 'frontline', 'technical']
    difficulty: Literal['basic', 'intermediate', 'hard']
    estimatedMinutes: int
    questionCount: int = Field(ge=0)
    languages: list[str]


class ScenarioPageResponse(BaseModel):
    items: list[CatalogScenarioResponse]
    page: int
    pageSize: int
    total: int


class ScenarioDetailResponse(CatalogScenarioResponse):
    optics: Literal['empathetic', 'formal', 'technical']
    keyMessages: list[str]
    redLines: list[str]
