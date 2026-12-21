from collections.abc import Iterable

from email_validator import validate_email


def normalize_email(value: object) -> str:
    return validate_email(str(value).strip(), check_deliverability=False).normalized


def normalize_recipients(values: Iterable[object]) -> list[str]:
    return list(dict.fromkeys(normalize_email(value) for value in values))
