import os
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(dotenv_path=Path(__file__).parent.parent / '.env')


def validate_payment(token: str) -> bool:
    """Very small payment validation simulation.

    Accepts token when it matches `PAYMENT_TOKEN` in .env or if token is 'test-token'.
    """
    if not token:
        return False

    secret = os.getenv("PAYMENT_TOKEN", "test-token")
    return token == secret
