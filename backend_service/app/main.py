import logging
import os

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.onnx_scorer import is_model_loaded, scorer_registry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("biokey")

app = FastAPI(
    title="BioKey V2",
    description=(
        "ML-Based Continuous Behavioral Authentication and Cybersecurity "
        "Framework for Real-Time Session Protection"
    ),
    version="v2.0.0",
)

# Configurable CORS origins for cloud dashboard / browser capture widget
_raw_origins = os.environ.get("BIOKEY_CORS_ORIGINS", "*")
_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.on_event("startup")
async def startup_event():
    loaded = is_model_loaded()
    logger.info(
        f"BioKey V2 backend started | model_loaded={loaded} | models={scorer_registry.loaded_models()}"
    )


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
