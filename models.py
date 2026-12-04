from enum import Enum
from datetime import datetime
from pydantic import BaseModel, Field, validator
from typing import Optional


class Status(str, Enum):
    IN_SHELTER = "в приюте"
    ADOPTED = "пристроено"


class AnimalBase(BaseModel):
    name: str = Field(..., min_length=1, description="Кличка животного")
    species: str = Field(..., min_length=1, description="Вид (собака, кошка, хомяк и т.д.)")
    age: int = Field(..., ge=0, description="Возраст")
    status: Status = Field(..., description="Текущий статус")

    @validator("name", "species")
    def not_empty(cls, v):
        if not v.strip():
            raise ValueError("field cannot be empty or whitespace")
        return v


class AnimalCreate(AnimalBase):
    pass


class AnimalUpdate(BaseModel):
    name: Optional[str] = None
    species: Optional[str] = None
    age: Optional[int] = None
    status: Optional[Status] = None


class AnimalOut(AnimalBase):
    id: int
    adopted_at: Optional[datetime] = None
    owner_id: Optional[int] = None


class RequestCreate(BaseModel):
    """Тело заявки на пристройство"""
    name: str = Field(..., min_length=1, description="Имя заявителя")
    phone: str = Field(..., min_length=5, description="Контактный телефон")
    comment: Optional[str] = Field(None, max_length=500, description="Комментарий")

    @validator("name")
    def not_empty(cls, v):
        if not v.strip():
            raise ValueError("field cannot be empty or whitespace")
        return v


class RequestOut(BaseModel):
    id: int
    animal_id: int
    name: str
    phone: str
    comment: Optional[str] = None
    created_at: datetime


class StatsItemOut(BaseModel):
    month: str
    count: int


class StatsOut(BaseModel):
    total: int
    items: list[StatsItemOut]

class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, description="Логин")
    password: str = Field(..., min_length=8, description="Пароль")

    @validator("username")
    def not_empty(cls, v):
        if not v.strip():
            raise ValueError("field cannot be empty or whitespace")
        return v

    @validator("password")
    def password_strength(cls, v):
        if not v.strip():
            raise ValueError("field cannot be empty or whitespace")
        return v


class UserOut(BaseModel):
    id: int
    username: str
    is_admin: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginCreate(BaseModel):
    username: str
    password: str
