from fastapi import FastAPI

app = FastAPI(title="Ledger API")


@app.get("/health")
def health_check():
    return {"status": "ok"}