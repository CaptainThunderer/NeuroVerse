from fastapi import APIRouter, FastAPI

app = FastAPI()
router = APIRouter(prefix="/items")


@router.get("/{item_id}")
async def get_item(item_id: int):
    return {"id": item_id}


@router.post("/")
async def create_item():
    return {}


app.include_router(router, prefix="/v2")


@app.get("/ping")
async def ping():
    return "pong"
