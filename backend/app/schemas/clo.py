from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CLOBase(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=3, max_length=2000)
    topic_references: str | None = Field(default=None, max_length=2000)
    bloom_level: str | None = Field(default=None, max_length=64)
    order_index: int = Field(default=0, ge=0)
    source_document_id: int | None = None


class CLOCreate(CLOBase):
    pass


class CLOUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=32)
    description: str | None = Field(default=None, min_length=3, max_length=2000)
    topic_references: str | None = Field(default=None, max_length=2000)
    bloom_level: str | None = Field(default=None, max_length=64)
    order_index: int | None = Field(default=None, ge=0)
    source_document_id: int | None = None


class CLOResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    code: str
    description: str
    topic_references: str | None = None
    bloom_level: str | None = None
    source_document_id: int | None = None
    order_index: int
    created_at: datetime
    updated_at: datetime | None = None


CLOStatusLiteral = Literal["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"]
