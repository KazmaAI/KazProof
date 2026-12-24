def save(report, key):
    """Encrypt the report, then store it."""
    return put(encrypt(report, key))
