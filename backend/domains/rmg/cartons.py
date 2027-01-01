"""Carton values and the scan rule (RMG item 6).

The database checks the same values (`ck_boxes_*`); these names are for the
code of the later items (verification, moves, shipping).
"""
from backend.models import Box

OWNER_CLIENT, OWNER_COMPANY = "client", "company"

EXPECTED = "expected"    # announced, not arrived; also after going back to packing
ON_HOLD = "on_hold"      # arrived, the check found a problem
IN_STOCK = "in_stock"
SHIPPED = "shipped"
EMPTY = "empty"
CANCELLED = "cancelled"

SCAN_UID = "uid_only"             # the carton
SCAN_UPC_QTY = "uid_upc_qty"      # the carton, then each UPC with its quantity
SCAN_EVERY_PIECE = "every_piece"  # the carton, then every piece


def scan_rule(carton: Box) -> str:
    """What must be scanned for this carton: its own rule (from the PLM), else
    its client's setting, else UID + UPC + quantity, so that no carton gets in
    unchecked because nobody set a rule."""
    client_rule = carton.client.verification_method if carton.client else None
    return carton.scan_requirement or client_rule or SCAN_UPC_QTY
