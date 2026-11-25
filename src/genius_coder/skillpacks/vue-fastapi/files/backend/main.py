from fastapi import FastAPI

app = FastAPI(title="天才程序员模板")


@app.get("/api/health")
def health():
    return {"ok": True, "name": "天才程序员"}
