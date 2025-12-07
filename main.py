from fastapi import FastAPI
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(dotenv_path=Path(__file__).parent / '.env')

from routers.planner import router as planner_router

app = FastAPI(title="Vacation Planner API")

from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(planner_router, prefix="", tags=["planner"])


@app.get("/health")
async def health():
    return {"status": "ok"}


from fastapi import Request, Response


@app.options("/{path:path}")
async def global_options(request: Request, path: str):
    origin = request.headers.get("origin", "*")
    request_headers = request.headers.get("access-control-request-headers", "*")
    headers = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": request_headers,
        "Access-Control-Allow-Credentials": "true",
    }
    return Response(status_code=200, headers=headers)
