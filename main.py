"""Entry point.  Run:  uvicorn main:app --host 0.0.0.0 --port 8000"""

from smart_life.web.app import create_app

app = create_app()

if __name__ == "__main__":
    import os

    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
