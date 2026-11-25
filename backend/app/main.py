"""FastAPI entry point."""

from fastapi import FastAPI

app = FastAPI(title="Map prototyper")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
