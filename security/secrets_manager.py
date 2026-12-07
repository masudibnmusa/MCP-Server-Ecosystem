"""Credentials come from the environment (.env locally). Never hardcode, never log.

To use a vault later (HashiCorp Vault, AWS Secrets Manager, ...), change get_secret() only.
"""
import os

from dotenv import load_dotenv

load_dotenv()

class MissingSecretError(RuntimeError):
    pass


def get_secret(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.getenv(name, default)
    if required and not value:
        raise MissingSecretError(f"{name} is not set. Add it to .env (see .env.example).")
    return value
