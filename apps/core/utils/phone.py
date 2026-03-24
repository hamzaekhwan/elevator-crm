def get_phone_number(phone_number: str) -> str:
    """Return phone number as-is (already stored as string)."""
    return phone_number.strip() if phone_number else ""
