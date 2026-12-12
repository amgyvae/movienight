MAX_ID_LENGTH = 18  # fits into a signed 64-bit integer


def is_valid_id(value: object) -> bool:
    """Return True for a plain ASCII number that fits into a database id.

    ``str.isdigit()`` alone accepts characters such as "²" and has no limit
    on the length, so both would end in a 500 error inside the ORM.
    """
    text = str(value)
    return text.isascii() and text.isdigit() and len(text) <= MAX_ID_LENGTH
