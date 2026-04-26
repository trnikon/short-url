from backend.config.settings import get_settings


def main() -> None:
    settings = get_settings()
    import uvicorn

    uvicorn.run(
        "backend.interfaces.http.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=True,
    )


if __name__ == "__main__":
    main()
