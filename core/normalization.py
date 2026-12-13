import re
import unicodedata


def normalize(value: str) -> str:
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', value).casefold()).strip()
