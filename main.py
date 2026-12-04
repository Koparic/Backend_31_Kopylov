import time

from dotenv import load_dotenv
load_dotenv()  # должен стоять ДО обращений к os.getenv в db.py и auth.py

from fastapi import FastAPI, HTTPException, Request, status, Response, Depends
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError

from models import (AnimalCreate, AnimalUpdate, AnimalOut,
                    RequestCreate, RequestOut, Status, StatsOut,
                    UserCreate, UserOut, TokenOut, LoginCreate)
from auth import (get_current_user, hash_password, verify_password, make_token,
                  register_failed_login, is_rate_limited, reset_failures)
from db import SessionLocal, User
from storage import get_storage, NotFoundError, RuleViolationError

app = FastAPI(
    title="Lab 3: Приют для животных",
    description="CRUD + заявки + пользователи и доступ",
    version="3.0.0",
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    error_detail = exc.errors()[0]
    field_name = error_detail.get("loc")[-1]
    error_msg = error_detail.get("msg")
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"error": error_msg, "field": field_name},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        process_time = (time.perf_counter() - start_time) * 1000
        storage.add_log(request.method, request.url.path, 500, process_time)
        raise
    process_time = (time.perf_counter() - start_time) * 1000
    storage.add_log(request.method, request.url.path, response.status_code, process_time)
    return response


storage = get_storage()


# --- Auth ---

AUTH_PATH = "/auth"


@app.post(f"{AUTH_PATH}/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(payload: UserCreate):
    with SessionLocal() as session:
        exists = session.query(User).filter_by(username=payload.username).first()
        if exists:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="Username already taken")
        user = User(username=payload.username,
                    password_hash=hash_password(payload.password))
        session.add(user)
        session.commit()
        session.refresh(user)
        return {"id": user.id, "username": user.username, "is_admin": user.is_admin}


@app.post(f"{AUTH_PATH}/login", response_model=TokenOut)
async def login(payload: LoginCreate):
    if is_rate_limited(payload.username):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many failed attempts, try again later")
    with SessionLocal() as session:
        user = session.query(User).filter_by(username=payload.username).first()
        if user is None or not verify_password(payload.password, user.password_hash):
            register_failed_login(payload.username)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                                detail="Invalid credentials")
    reset_failures(payload.username)
    return {"access_token": make_token(user.id), "token_type": "bearer"}


@app.get(f"{AUTH_PATH}/me", response_model=UserOut)
async def me(user: dict = Depends(get_current_user)):
    return user


# --- Health ---

@app.get("/health", status_code=200)
async def health():
    return {"status": "ok"}


RESOURCE_PATH = "/api/animals"


# --- Чтение публично: GET-эндпоинты без Depends ---

@app.get(f"{RESOURCE_PATH}", response_model=list[AnimalOut])
async def list_animals(limit: int = 10, offset: int = 0,
                       animal_status: Status | None = None,
                       species: str | None = None,
                       q: str | None = None):
    _, items = storage.list_animals(
        limit=limit, offset=offset, status=animal_status, species=species, q=q
    )
    return items


@app.get(f"{RESOURCE_PATH}/stats", response_model=StatsOut)
async def adopted_stats():
    return storage.adopted_stats()


@app.get(f"{RESOURCE_PATH}/{{animal_id}}", response_model=AnimalOut)
async def get_animal(animal_id: int):
    item = storage.get_animal(animal_id)
    if not item:
        raise HTTPException(status_code=404, detail="Animal not found")
    return item


# --- Изменение только с авторизацией ---

@app.post(f"{RESOURCE_PATH}", response_model=AnimalOut, status_code=status.HTTP_201_CREATED)
async def create_animal(payload: AnimalCreate, user: dict = Depends(get_current_user)):
    return storage.create_animal(payload, owner_id=user["id"])


@app.put(f"{RESOURCE_PATH}/{{animal_id}}", response_model=AnimalOut)
async def update_animal(animal_id: int, payload: AnimalCreate,
                        user: dict = Depends(get_current_user)):
    try:
        return storage.update_animal(animal_id, payload, user=user)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")


@app.patch(f"{RESOURCE_PATH}/{{animal_id}}", response_model=AnimalOut)
async def partial_update_animal(animal_id: int, payload: AnimalUpdate,
                                user: dict = Depends(get_current_user)):
    try:
        return storage.partial_update(animal_id, payload, user=user)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")


@app.delete(f"{RESOURCE_PATH}/{{animal_id}}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_animal(animal_id: int, user: dict = Depends(get_current_user)):
    try:
        storage.delete_animal(animal_id, user=user)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")


# --- Заявки: вложенный маршрут (чтение и создание публичные, как в лабе 2) ---

@app.get(f"{RESOURCE_PATH}/{{animal_id}}/requests", response_model=list[RequestOut])
async def list_requests(animal_id: int):
    try:
        return storage.list_requests(animal_id)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")


@app.post(
    f"{RESOURCE_PATH}/{{animal_id}}/requests",
    response_model=RequestOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_request(animal_id: int, payload: RequestCreate, user: dict = Depends(get_current_user)):
    try:
        return storage.create_request(animal_id, payload)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")
    except RuleViolationError as e:
        raise HTTPException(status_code=409, detail=str(e))


# --- Логи ---

@app.get("/logs", response_model=dict)
async def get_logs(limit: int = 50, offset: int = 0):
    logs_data = storage.get_logs(limit=limit, offset=offset)
    return {
        "total": logs_data["total"],
        "limit": logs_data["limit"],
        "offset": logs_data["offset"],
        "items": [
            {
                "timestamp": log.timestamp,
                "method": log.method,
                "path": log.path,
                "status": log.status,
                "duration_ms": log.duration_ms,
            }
            for log in logs_data["items"]
        ],
    }
