"""Per-reveal invisible watermarking ("canary trap").

Every successful /gate/reveal gets its own unique marker, encoded as a
sequence of zero-width Unicode characters (invisible, but present in any
copy-paste or scrape of the revealed text). The marker is logged against
the requester's IP and timestamp, so if a specific copy later surfaces
somewhere, decode_canary can trace it back to exactly which reveal call
produced it.

Deliberately NOT combined with the DOM-scramble cipher's per-character
shuffle: the marker's bits are meaningful in sequence, and that shuffle
would scramble the bit order into garbage. The caller is responsible for
keeping the encoded marker out of anything that gets order-scrambled —
see frontend/index.html, which appends it as its own untouched span.
"""

import secrets

_ZW0 = chr(0x200B)  # zero-width space -> bit 0
_ZW1 = chr(0x200C)  # zero-width non-joiner -> bit 1
_MARKER_HEX_LEN = 8  # 32 bits


def generate_marker_id() -> str:
    return secrets.token_hex(_MARKER_HEX_LEN // 2)


def encode_marker(marker_id: str) -> str:
    bits = "".join(f"{int(ch, 16):04b}" for ch in marker_id)
    return "".join(_ZW1 if b == "1" else _ZW0 for b in bits)


def extract_marker(text: str) -> str | None:
    """Best-effort recovery of a marker_id from possibly-leaked text —
    scans for zero-width characters anywhere in the text, in order of
    appearance, and decodes the first complete marker found."""
    zw_chars = "".join(ch for ch in text if ch in (_ZW0, _ZW1))
    bit_count = _MARKER_HEX_LEN * 4
    if len(zw_chars) < bit_count:
        return None
    bits = "".join("1" if ch == _ZW1 else "0" for ch in zw_chars[:bit_count])
    nibbles = [bits[i : i + 4] for i in range(0, len(bits), 4)]
    return "".join(f"{int(n, 2):x}" for n in nibbles)
