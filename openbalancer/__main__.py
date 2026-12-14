import os

import uvicorn


if __name__ == "__main__":
    uvicorn.run(
        "openbalancer.app:app",
        host=os.getenv("OPENBALANCER_HOST", "127.0.0.1"),
        port=int(os.getenv("OPENBALANCER_PORT", "8000")),
        reload=os.getenv("OPENBALANCER_RELOAD", "").lower() in {"1", "true", "yes"},
    )
