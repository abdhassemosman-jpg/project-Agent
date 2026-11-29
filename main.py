import os

from smart_life.web.app import create_app

if os.environ.get("AUTO_SEED") == "1":
    import seed

    seed.main()

app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))