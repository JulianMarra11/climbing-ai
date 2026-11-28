from fastapi import FastAPI

app = FastAPI(title="Climbing AI")


@app.get("/healthz")
def health():
    return {"status": "ok"}