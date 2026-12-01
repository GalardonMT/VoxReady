"""Only weights and Spanish level descriptors are writable by a master."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

AreaKey = Literal['expression', 'voice', 'coherence', 'empathy']
Descriptor = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class RubricDescriptors(BaseModel):
    model_config = ConfigDict(extra='forbid')
    high: Descriptor
    medium: Descriptor
    low: Descriptor

    @field_validator('high', 'medium', 'low')
    @classmethod
    def fits_sql_nvarchar(cls, value):
        try:
            units = len(value.encode('utf-16-le')) // 2
        except UnicodeEncodeError:
            raise ValueError('El descriptor debe contener texto Unicode válido.') from None
        if units > 1000:
            raise ValueError('El descriptor excede la capacidad de 1.000 caracteres UTF-16.')
        return value


class RubricAreaUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    areaKey: AreaKey
    weight: int = Field(strict=True, ge=5, le=60, multiple_of=5)
    descriptors: RubricDescriptors


class RubricDraftUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sourceVersionId: UUID
    draftId: UUID | None = None
    revision: int = Field(strict=True, ge=0)
    areas: list[RubricAreaUpdate] = Field(min_length=4, max_length=4)

    @model_validator(mode='after')
    def complete_rubric(self):
        if len({area.areaKey for area in self.areas}) != 4:
            raise ValueError('Se requieren las cuatro áreas, sin duplicados.')
        if sum(area.weight for area in self.areas) != 100:
            raise ValueError('Los pesos deben sumar 100%.')
        if (self.draftId is None) != (self.revision == 0):
            raise ValueError('La revisión debe corresponder al borrador.')
        return self


class RubricPublishRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: str = Field(min_length=1, max_length=20)
    revision: int = Field(strict=True, ge=1)
    reevaluate: Literal[False] = False


class RubricDiscardRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    draftId: UUID
    revision: int = Field(strict=True, ge=1)
