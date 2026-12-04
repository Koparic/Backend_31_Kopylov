import time
from fastapi import FastAPI, HTTPException, Request, status, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError

from models import AnimalCreate, AnimalUpdate, AnimalOut, RequestCreate, RequestOut, Status, StatsOut
from storage import get_storage, NotFoundError, RuleViolationError

app = FastAPI(
    title="Lab 2: Приют для животных",
    description="CRUD + заявки, данные в реляционной БД",
    version="2.0.0",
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


@app.get("/health", status_code=200)
async def health():
    return {"status": "ok"}


RESOURCE_PATH = "/api/animals"


@app.get(f"{RESOURCE_PATH}", response_model=list[AnimalOut])
async def list_animals(limit: int = 30, offset: int = 0,
                       animal_status: Status | None = None,
                       species: str | None = None,
                       q: str | None = None):
    total, items = storage.list_animals(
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


@app.post(f"{RESOURCE_PATH}", response_model=AnimalOut, status_code=status.HTTP_201_CREATED)
async def create_animal(payload: AnimalCreate):
    return storage.create_animal(payload)


@app.put(f"{RESOURCE_PATH}/{{animal_id}}", response_model=AnimalOut)
async def update_animal(animal_id: int, payload: AnimalCreate):
    try:
        return storage.update_animal(animal_id, payload)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")


@app.patch(f"{RESOURCE_PATH}/{{animal_id}}", response_model=AnimalOut)
async def partial_update_animal(animal_id: int, payload: AnimalUpdate):
    try:
        return storage.partial_update(animal_id, payload)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")


@app.delete(f"{RESOURCE_PATH}/{{animal_id}}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_animal(animal_id: int):
    try:
        storage.delete_animal(animal_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")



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
async def create_request(animal_id: int, payload: RequestCreate):
    try:
        return storage.create_request(animal_id, payload)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Animal not found")
    except RuleViolationError as e:
        raise HTTPException(status_code=409, detail=str(e))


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
