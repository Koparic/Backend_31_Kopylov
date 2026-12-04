import os
import time
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select

from db import Animal, AdoptionRequest, User, SessionLocal, IS_SQLITE
from models import AnimalCreate, AnimalUpdate, RequestCreate, Status
from auth import hash_password, require_owner


class NotFoundError(Exception):
    pass


class RuleViolationError(Exception):
    pass


class PermissionError403(Exception):
    pass  # имя PermissionError занято встроенным исключением Python


ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


LOWER = func.lower_ci if IS_SQLITE else func.lower


SEED_ANIMALS = [
    {"name": "Барон", "species": "Собака", "age": 3, "status": Status.IN_SHELTER.value},
    {"name": "Мурка", "species": "Кошка", "age": 1, "status": Status.IN_SHELTER.value},
    {"name": "Рыжик", "species": "Хомяк", "age": 2, "status": Status.IN_SHELTER.value},
    {"name": "Кеша", "species": "Попугай", "age": 5, "status": Status.IN_SHELTER.value},
    {"name": "Бусинка", "species": "Кошка", "age": 4, "status": Status.IN_SHELTER.value},
    {"name": "Шарик", "species": "Собака", "age": 7, "status": Status.IN_SHELTER.value},
    {"name": "Тоша", "species": "Кролик", "age": 1, "status": Status.IN_SHELTER.value},
    {"name": "Лаки", "species": "Собака", "age": 2, "status": Status.ADOPTED.value,
     "adopted_at": datetime(2026, 11, 15)},
    {"name": "Соня", "species": "Кошка", "age": 3, "status": Status.IN_SHELTER.value},
    {"name": "Арчи", "species": "Собака", "age": 6, "status": Status.IN_SHELTER.value},
]


class LogEntry:
    def __init__(self, method: str, path: str, status: int, duration_ms: float):
        self.timestamp = time.time()
        self.method = method
        self.path = path
        self.status = status
        self.duration_ms = duration_ms


def _animal_out(a: Animal) -> dict:
    return {
        "id": a.id,
        "name": a.name,
        "species": a.species,
        "age": a.age,
        "status": a.status,
        "adopted_at": a.adopted_at,
        "owner_id": a.owner_id,
    }


def _request_out(r: AdoptionRequest) -> dict:
    return {
        "id": r.id,
        "animal_id": r.animal_id,
        "name": r.name,
        "phone": r.phone,
        "comment": r.comment,
        "created_at": r.created_at,
    }


class SqlStorage:
    def __init__(self):
        self._logs: list[LogEntry] = []

    # --- Жизненный цикл ---

    def init_db(self):
        # Base.metadata.create_all(engine)
        self._seed_if_empty()
        self._seed_admin()

    def _seed_if_empty(self):
        with SessionLocal() as session:
            if session.scalar(select(func.count(Animal.id))) == 0:
                for payload in SEED_ANIMALS:
                    session.add(Animal(**payload))
                session.commit()

    def _seed_admin(self):
        # Админ создаётся из окружения, через регистрацию им стать нельзя
        if not ADMIN_USERNAME or not ADMIN_PASSWORD:
            return
        with SessionLocal() as session:
            if not session.query(User).filter_by(username=ADMIN_USERNAME).first():
                session.add(User(
                    username=ADMIN_USERNAME,
                    password_hash=hash_password(ADMIN_PASSWORD),
                    is_admin=True,
                ))
                session.commit()

    # --- Животные ---

    def list_animals(self, *, limit: int = 10, offset: int = 0,
                     status: Optional[Status] = None,
                     species: Optional[str] = None,
                     q: Optional[str] = None) -> tuple[int, list[dict]]:
        with SessionLocal() as session:
            query = select(Animal)
            if status is not None:
                query = query.where(Animal.status == status.value)
            if species:
                query = query.where(LOWER(Animal.species) == species.lower())
            if q:
                if IS_SQLITE:
                    query = query.where(LOWER(Animal.name).like(f"%{q.lower()}%"))
                else:
                    query = query.where(Animal.name.ilike(f"%{q}%"))
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.scalars(query.order_by(Animal.id).offset(offset).limit(limit)).all()
            return total, [_animal_out(a) for a in rows]

    def get_animal(self, animal_id: int) -> Optional[dict]:
        with SessionLocal() as session:
            animal = session.get(Animal, animal_id)
            return _animal_out(animal) if animal else None

    def create_animal(self, data: AnimalCreate, owner_id: int) -> dict:
        adopted_at = utcnow() if data.status == Status.ADOPTED else None
        with SessionLocal() as session, session.begin():
            animal = Animal(
                name=data.name, species=data.species, age=data.age,
                status=data.status.value, adopted_at=adopted_at,
                owner_id=owner_id,  # owner_id ставит СЕРВЕР, из тела его не берём
            )
            session.add(animal)
            session.flush()
            return _animal_out(animal)

    def update_animal(self, animal_id: int, data: AnimalCreate, user: dict) -> dict:
        with SessionLocal() as session, session.begin():
            animal = session.get(Animal, animal_id)
            if animal is None:
                raise NotFoundError("Animal not found")
            require_owner(user, _animal_out(animal))  # 403, если чужая
            animal.name = data.name
            animal.species = data.species
            animal.age = data.age
            self._apply_status(animal, data.status.value)
            session.flush()
            return _animal_out(animal)

    def partial_update(self, animal_id: int, data: AnimalUpdate, user: dict) -> dict:
        updates = data.model_dump(exclude_unset=True)
        with SessionLocal() as session, session.begin():
            animal = session.get(Animal, animal_id)
            if animal is None:
                raise NotFoundError("Animal not found")
            require_owner(user, _animal_out(animal))  # 403, если чужая
            for field, value in updates.items():
                if field == "status":
                    self._apply_status(animal, Status(value).value)
                else:
                    setattr(animal, field, value)
            session.flush()
            return _animal_out(animal)

    @staticmethod
    def _apply_status(animal: Animal, new_status: str):
        animal.status = new_status
        if new_status == Status.ADOPTED.value and animal.adopted_at is None:
            animal.adopted_at = utcnow()
        elif new_status == Status.IN_SHELTER.value:
            animal.adopted_at = None

    def delete_animal(self, animal_id: int, user: dict) -> None:
        with SessionLocal() as session, session.begin():
            animal = session.get(Animal, animal_id)
            if animal is None:
                raise NotFoundError("Animal not found")
            require_owner(user, _animal_out(animal))  # 403, если чужая
            session.delete(animal)

    # --- Заявки (вложенный маршрут) ---

    def list_requests(self, animal_id: int) -> list[dict]:
        with SessionLocal() as session:
            if session.get(Animal, animal_id) is None:
                raise NotFoundError("Animal not found")
            rows = session.scalars(
                select(AdoptionRequest)
                .where(AdoptionRequest.animal_id == animal_id)
                .order_by(AdoptionRequest.id)
            ).all()
            return [_request_out(r) for r in rows]

    def create_request(self, animal_id: int, data: RequestCreate) -> dict:
        # Проверка правила и запись — в одной транзакции
        with SessionLocal() as session, session.begin():
            animal = session.get(Animal, animal_id)
            if animal is None:
                raise NotFoundError("Animal not found")
            if animal.status == Status.ADOPTED.value:
                raise RuleViolationError("Нельзя подать заявку на пристроенное животное")
            req = AdoptionRequest(
                animal_id=animal.id, name=data.name, phone=data.phone,
                comment=data.comment, created_at=utcnow(),
            )
            session.add(req)
            session.flush()
            return _request_out(req)

    # --- Статистика ---

    def adopted_stats(self) -> dict:
        if IS_SQLITE:
            month = func.strftime("%Y-%m", Animal.adopted_at)
        else:
            month = func.to_char(Animal.adopted_at, "YYYY-MM")
        with SessionLocal() as session:
            rows = session.execute(
                select(month.label("month"), func.count(Animal.id).label("count"))
                .where(Animal.status == Status.ADOPTED.value,
                       Animal.adopted_at.is_not(None))
                .group_by(month)
                .order_by(month)
            ).all()
        return {"items": [{"month": m, "count": c} for m, c in rows],
                "total": len(rows)}

    # --- Логи остаются в памяти ---

    def add_log(self, method: str, path: str, status: int, duration_ms: float):
        self._logs.append(LogEntry(method, path, status, duration_ms))

    def get_logs(self, limit: int = 100, offset: int = 0):
        total = len(self._logs)
        paginated = self._logs[-(offset + limit):-offset if offset else None][::-1]
        return {"total": total, "limit": limit, "offset": offset, "items": paginated}


_storage_instance: SqlStorage | None = None


def get_storage() -> SqlStorage:
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = SqlStorage()
        _storage_instance.init_db()
    return _storage_instance
