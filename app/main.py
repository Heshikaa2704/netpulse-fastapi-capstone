from fastapi import FastAPI

from app.routes.devices import router


app = FastAPI(title="NetPulse")
app.include_router(router)