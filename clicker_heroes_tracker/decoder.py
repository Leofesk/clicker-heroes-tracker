"""Read-only Clicker Heroes save codec."""
import base64
import json
import zlib
from decimal import Decimal

PREFIXES = {"7e8bb5a89f2842ac4af01b3b7e228592": -15,
            "7a990d405d2c6fb93aa8fbb0ec1a3b23": 15}
LIMIT = 32 * 1024 * 1024


def decode(raw: bytes) -> dict:
    try:
        if len(raw) > LIMIT:
            raise ValueError()
        value = raw.decode("utf-8-sig").strip()
        if value[:32] in PREFIXES:
            payload = "".join(value[32:].split())
            compressed = base64.b64decode(payload + "=" * (-len(payload) % 4),
                                          altchars=b"-_", validate=True)
            inflater = zlib.decompressobj(PREFIXES[value[:32]])
            value = inflater.decompress(compressed, LIMIT + 1)
            if len(value) > LIMIT or not inflater.eof or inflater.unused_data:
                raise ValueError()
        result = json.loads(value, parse_float=Decimal)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (ValueError, zlib.error, RecursionError):
        raise ValueError("Неподдерживаемое или неполное сохранение Clicker Heroes") from None
