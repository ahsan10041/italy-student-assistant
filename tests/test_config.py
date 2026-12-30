from assistant.config import Settings


def test_pasted_secrets_are_cleaned():
    settings = Settings(
        _env_file=None, database_url='"postgresql://db?sslmode=require"\n', gemini_api_key=" key\n"
    )
    assert settings.database_url == "postgresql://db?sslmode=require"
    assert settings.gemini_api_key.get_secret_value() == "key"
