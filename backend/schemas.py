from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime
from decimal import Decimal
from enum import Enum

# User Role schemas
class UserRoleBase(BaseModel):
    user_id: int
    system_id: int
    role: str = Field(..., min_length=1, max_length=50)

class UserRoleCreate(UserRoleBase):
    pass

class UserRoleUpdate(BaseModel):
    role: Optional[str] = Field(None, min_length=1, max_length=50)

class UserRoleInDB(UserRoleBase):
    id: int

    class Config:
        from_attributes = True

class UserRole(UserRoleInDB):
    pass

# Enums
class WarehouseType(str, Enum):
    FABRIC = "Fabric"
    RMG = "RMG"
    ACCESSORY = "Accessory"

class LogicalLocationType(str, Enum):
    SUPPLIER = "supplier"
    INTERNAL = "internal"
    PRODUCTION_LINE = "production_line"

class SingleTransactionType(str, Enum):
    EXTERNAL = "external"
    INTERNAL = "internal"

class ItemType(str, Enum):
    FABRIC = "Fabric"
    RMG = "RMG"
    ACCESSORY = "Accessory"

# User schemas
class UserBase(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)

class UserCreate(UserBase):
    password: str

class UserUpdate(BaseModel):
    username: Optional[str] = Field(None, min_length=1, max_length=50)
    password: Optional[str] = None

class UserInDB(UserBase):
    id: int

    class Config:
        from_attributes = True

class User(UserInDB):
    pass

class UserWithRoles(User):
    user_roles: List[UserRole] = []

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenPayload(BaseModel):
    sub: Optional[str] = None
    exp: Optional[datetime] = None

# Warehouse schemas
class WarehouseBase(BaseModel):
    name: str
    type: WarehouseType

class WarehouseCreate(WarehouseBase):
    pass

class WarehouseUpdate(BaseModel):
    name: Optional[str] = None
    type: Optional[WarehouseType] = None

class WarehouseInDB(WarehouseBase):
    id: int

    class Config:
        from_attributes = True

class Warehouse(WarehouseInDB):
    pass


class WarehouseAdminRow(WarehouseInDB):
    """Management page: a warehouse with what uses it. `usage` = kind -> rows
    (racks, dyed_rolls, packs, ...); in use = it can't be deleted or change type."""
    racks: int
    usage: Dict[str, int]
    in_use: bool

# Warehouse Rack schemas
class WarehouseRackBase(BaseModel):
    warehouse_id: int
    rack_code: str = Field(..., min_length=1, max_length=50)

class WarehouseRackCreate(WarehouseRackBase):
    pass

class WarehouseRackUpdate(BaseModel):
    warehouse_id: Optional[int] = None
    rack_code: Optional[str] = Field(None, min_length=1, max_length=50)

class WarehouseRackInDB(WarehouseRackBase):
    id: int

    class Config:
        from_attributes = True

class WarehouseRack(WarehouseRackInDB):
    pass

class WarehouseRackWithWarehouse(WarehouseRack):
    warehouse: Warehouse

# Core schema models
class ClientBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)

class ClientCreate(ClientBase):
    pass

class ClientUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)

class ClientInDB(ClientBase):
    id: int

    class Config:
        from_attributes = True

class Client(ClientInDB):
    pass

class ModelBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)

class ModelCreate(ModelBase):
    pass

class ModelUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)

class ModelInDB(ModelBase):
    id: int

    class Config:
        from_attributes = True

class Model(ModelInDB):
    pass

class ColorBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)

class ColorCreate(ColorBase):
    pass

class ColorUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)

class ColorInDB(ColorBase):
    id: int

    class Config:
        from_attributes = True

class Color(ColorInDB):
    pass

class SizeBase(BaseModel):
    value: str = Field(..., min_length=1, max_length=100)

class SizeCreate(SizeBase):
    pass

class SizeUpdate(BaseModel):
    value: Optional[str] = Field(None, min_length=1, max_length=100)

class SizeInDB(SizeBase):
    id: int

    class Config:
        from_attributes = True

class Size(SizeInDB):
    pass

# Accessory units, conversions, categories (item 7). Codes are stored upper-case
# and can't be changed after creation (category codes are part of item codes).
def _upper_code(v: str) -> str:
    return v.strip().upper() if isinstance(v, str) else v

def _strip(v):
    return v.strip() if isinstance(v, str) else v

class UomCreate(BaseModel):
    code: str = Field(..., pattern=r"^[A-Z0-9]{1,10}$")
    name_en: str = Field(..., min_length=1, max_length=50)
    name_ar: str = Field(..., min_length=1, max_length=50)
    allows_decimals: bool = False

    _norm_code = field_validator("code", mode="before")(_upper_code)
    _norm_names = field_validator("name_en", "name_ar", mode="before")(_strip)

class UomUpdate(BaseModel):
    name_en: Optional[str] = Field(None, min_length=1, max_length=50)
    name_ar: Optional[str] = Field(None, min_length=1, max_length=50)
    allows_decimals: Optional[bool] = None
    active: Optional[bool] = None

    _norm_names = field_validator("name_en", "name_ar", mode="before")(_strip)

class Uom(BaseModel):
    id: int
    code: str
    name_en: str
    name_ar: str
    allows_decimals: bool
    active: bool

    class Config:
        from_attributes = True

class UomConversionCreate(BaseModel):
    from_uom_id: int
    to_uom_id: int
    factor: float = Field(..., gt=0, lt=100_000_000)

class UomConversionUpdate(BaseModel):
    factor: float = Field(..., gt=0, lt=100_000_000)

class UomConversion(BaseModel):
    id: int
    from_uom_id: int
    to_uom_id: int
    factor: float
    accessory_item_id: Optional[int] = None  # None = global

    class Config:
        from_attributes = True

class AccessoryCategoryCreate(BaseModel):
    code: str = Field(..., pattern=r"^[A-Z]{2,5}$")
    name_en: str = Field(..., min_length=1, max_length=100)
    name_ar: str = Field(..., min_length=1, max_length=100)
    default_uom_id: int
    default_client_specific: bool = False
    # Returnable tools (item 33): tracked = in / out, individual = one label per piece.
    tracked: bool = False
    individual: bool = False
    # Item 32: new items of this category start counted by weight.
    default_count_by_weight: bool = False

    _norm_code = field_validator("code", mode="before")(_upper_code)
    _norm_names = field_validator("name_en", "name_ar", mode="before")(_strip)

class AccessoryCategoryUpdate(BaseModel):
    name_en: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, min_length=1, max_length=100)
    default_uom_id: Optional[int] = None
    default_client_specific: Optional[bool] = None
    tracked: Optional[bool] = None
    individual: Optional[bool] = None
    default_count_by_weight: Optional[bool] = None
    active: Optional[bool] = None

    _norm_names = field_validator("name_en", "name_ar", mode="before")(_strip)

class AccessoryCategory(BaseModel):
    id: int
    code: str
    name_en: str
    name_ar: str
    default_uom_id: int
    default_client_specific: bool
    tracked: bool = False
    individual: bool = False
    default_count_by_weight: bool = False
    active: bool

    class Config:
        from_attributes = True

# Accessory items (item 8). The code is generated by the server; category and
# client are part of it, so they're only accepted on create.
def _blank_to_none(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v

class AccessoryItemRefIn(BaseModel):
    """A client's or supplier's code for the item: set exactly one of client_id / supplier_id."""
    client_id: Optional[int] = None
    supplier_id: Optional[int] = None
    ref_code: str = Field(..., min_length=1, max_length=100)
    ref_description: Optional[str] = Field(None, max_length=255)

    _norm_code = field_validator("ref_code", mode="before")(_strip)
    _norm_desc = field_validator("ref_description", mode="before")(_blank_to_none)

    @model_validator(mode="after")
    def _one_party(self):
        if (self.client_id is None) == (self.supplier_id is None):
            raise ValueError("Set either client_id or supplier_id")
        return self

class AccessoryItemRefUpdate(BaseModel):
    """Fix a typo in the code or description; the party can't change."""
    ref_code: Optional[str] = Field(None, min_length=1, max_length=100)
    ref_description: Optional[str] = Field(None, max_length=255)

    _norm_code = field_validator("ref_code", mode="before")(_strip)
    _norm_desc = field_validator("ref_description", mode="before")(_blank_to_none)

class AccessoryItemRef(BaseModel):
    id: int
    accessory_item_id: int
    client_id: Optional[int] = None
    supplier_id: Optional[int] = None
    ref_code: str
    ref_description: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

class AccessoryClientRef(BaseModel):
    """A client's own code for an item, with the client's short code for display."""
    client_id: int
    client_code: Optional[str] = None
    client_name: Optional[str] = None
    ref_code: str


class AccessorySupplierRef(BaseModel):
    """A supplier's code for an item, with the supplier's name for display."""
    supplier_id: int
    supplier_name: Optional[str] = None
    ref_code: str


class AccessoryItemCreate(BaseModel):
    category_id: int
    client_id: Optional[int] = None  # None = generic
    description: str = Field(..., min_length=1, max_length=255)
    color: Optional[str] = Field(None, max_length=100)
    size: Optional[str] = Field(None, max_length=50)
    base_uom_id: int
    # A new item needs at least one client or supplier code (item 9).
    refs: List[AccessoryItemRefIn] = Field(..., min_length=1)
    # Item 32: None = the category's default. The tolerance is admin only.
    count_by_weight: Optional[bool] = None
    weight_tolerance_pct: Optional[Decimal] = Field(None, gt=0, le=100)
    # Item 39: minimum stock in the base unit; None = no minimum.
    min_stock: Optional[Decimal] = Field(None, gt=0, max_digits=14, decimal_places=4)

    _norm_desc = field_validator("description", mode="before")(_strip)
    _norm_opt = field_validator("color", "size", mode="before")(_blank_to_none)

class AccessoryItemUpdate(BaseModel):
    """Only the fields sent are changed; send color/size as null or "" to clear them."""
    description: Optional[str] = Field(None, min_length=1, max_length=255)
    color: Optional[str] = Field(None, max_length=100)
    size: Optional[str] = Field(None, max_length=50)
    base_uom_id: Optional[int] = None
    active: Optional[bool] = None
    # Variants only: the full new set of values (blank = leave a line empty).
    variable_values: Optional[Dict[str, Optional[str]]] = None
    # Item 32. Tolerance: admin only; send null to go back to the default (3%).
    count_by_weight: Optional[bool] = None
    weight_tolerance_pct: Optional[Decimal] = Field(None, gt=0, le=100)
    # Item 39: send null to remove the minimum.
    min_stock: Optional[Decimal] = Field(None, gt=0, max_digits=14, decimal_places=4)

    _norm_desc = field_validator("description", mode="before")(_strip)
    _norm_opt = field_validator("color", "size", mode="before")(_blank_to_none)

# Templates + variants (item 10)
FieldType = Literal["text", "number", "money", "date"]

class AccessoryItemFieldCreate(BaseModel):
    """A variable line on a template. The key is made from the English label."""
    label_en: str = Field(..., min_length=1, max_length=100)
    label_ar: str = Field(..., min_length=1, max_length=100)
    field_type: FieldType
    required: bool = False
    print_order: int = 0

    _norm = field_validator("label_en", "label_ar", mode="before")(_strip)

class AccessoryItemFieldUpdate(BaseModel):
    label_en: Optional[str] = Field(None, min_length=1, max_length=100)
    label_ar: Optional[str] = Field(None, min_length=1, max_length=100)
    field_type: Optional[FieldType] = None
    required: Optional[bool] = None
    print_order: Optional[int] = None

    _norm = field_validator("label_en", "label_ar", mode="before")(_strip)

class AccessoryItemField(BaseModel):
    id: int
    accessory_item_id: int
    field_key: str
    label_en: str
    label_ar: str
    field_type: str
    required: bool
    print_order: int

    class Config:
        from_attributes = True

class AccessoryValueLine(BaseModel):
    field_key: str
    label_en: str
    label_ar: str
    value: str

class AccessoryVariantCreate(BaseModel):
    """One combination of values for a template. Category, client, base unit
    and (unless given) description come from the template; references are
    optional (the template's apply)."""
    values: Dict[str, Optional[str]] = {}
    color: Optional[str] = Field(None, max_length=100)
    size: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = Field(None, max_length=255)
    refs: List[AccessoryItemRefIn] = []

    _norm_opt = field_validator("color", "size", "description", mode="before")(_blank_to_none)

class AccessoryItem(BaseModel):
    id: int
    code: str
    category_id: int
    client_id: Optional[int] = None
    description: str
    color: Optional[str] = None
    size: Optional[str] = None
    base_uom_id: int
    active: bool
    created_by: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    refs: List[AccessoryItemRef] = []
    # Item 10
    is_template: bool = False
    # Item 33: a returnable tool (category `tracked`), counted per piece or not
    is_tool: bool = False
    is_individual_tool: bool = False
    variant_count: int = 0
    fields: List[AccessoryItemField] = []  # a template's variable lines
    parent_template_id: Optional[int] = None
    template_code: Optional[str] = None
    variable_values: Optional[Dict[str, str]] = None
    value_lines: List[AccessoryValueLine] = []  # a variant's values, labelled, in print order
    client_refs: List[AccessoryClientRef] = []  # own, or the template's for a variant
    supplier_refs: List[AccessorySupplierRef] = []  # same rule
    # Item 23: set when this item was a duplicate merged into another one
    merged_into_id: Optional[int] = None
    merged_into_code: Optional[str] = None
    # Item 32: own switch / tolerance; `weighs` / `tolerance_pct` = what applies
    # (a variant: its template's; tolerance None = the default 3%)
    count_by_weight: bool = False
    weight_tolerance_pct: Optional[Decimal] = None
    weighs: bool = False
    tolerance_pct: Optional[Decimal] = None
    min_stock: Optional[Decimal] = None  # item 39

    class Config:
        from_attributes = True


class AccessoryWeightSampleIn(BaseModel):
    """Item 32: a reference sample: `sample_qty` (base unit) weighs `sample_weight_kg`."""
    sample_qty: Decimal = Field(..., gt=0)
    sample_weight_kg: Decimal = Field(..., gt=0)
    note: Optional[str] = Field(None, max_length=200)


class AccessoryWeightSample(BaseModel):
    id: int
    accessory_item_id: int
    sample_qty: Decimal
    sample_weight_kg: Decimal
    weight_per_piece_kg: Decimal
    measured_by: int
    measured_by_name: Optional[str] = None
    measured_at: datetime
    note: Optional[str] = None

    class Config:
        from_attributes = True

class AccessoryItemUnit(BaseModel):
    """A unit a quantity of this item can be typed in (item 15): the base unit
    (factor 1) and every unit with a direct conversion to it.
    1 of this unit = `factor` base units."""
    uom_id: int
    code: str
    name_en: str
    name_ar: str
    allows_decimals: bool
    factor: Decimal
    is_base: bool

class AccessoryItemSearch(BaseModel):
    """Filters of the Accessory Items list (item 11). Every one given must match.

    q: quick search, each word found in any field. Text filters are "contains",
    ignoring case. ref_client_id / ref_supplier_id narrow the reference filter
    to one party. line: "key:text" entries, one template line each (e.g.
    "po_number:451" = that line contains 451). Read from the query string.
    """
    q: Optional[str] = None
    code: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    ref_code: Optional[str] = None
    ref_client_id: Optional[int] = None
    ref_supplier_id: Optional[int] = None
    base_uom_id: Optional[int] = None
    line_value: Optional[str] = None
    line: List[str] = Field(default_factory=list)
    category_id: Optional[int] = None
    client_id: Optional[int] = None
    generic_only: bool = False
    active_only: bool = True
    kind: Optional[Literal["plain", "template", "variant"]] = None
    template_id: Optional[int] = None
    # Item 33: true = returnable tools only, false = trims only, none = both.
    tracked: Optional[bool] = None
    sort: Literal["code", "newest"] = "code"
    # Variants folded under their base: list only plain items and bases; a
    # base is listed when it or one of its variants matches (item 11).
    group_variants: bool = False
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0)

    @property
    def lines(self) -> Dict[str, str]:
        """`line` as {line key: text}; entries without a colon are ignored."""
        return dict(entry.split(":", 1) for entry in self.line if ":" in entry)


class AccessoryItemPage(BaseModel):
    items: List[AccessoryItem]
    total: int


# Accessory packs (item 12). Packs are created by receiving (item 17) together
# with their ledger row, so there is no create schema for the API.
class AccessoryPack(BaseModel):
    id: int
    accessory_item_id: int
    item_code: str
    item_description: str
    warehouse_id: int
    rack_id: Optional[int] = None  # None = waiting for put-away
    rack_code: Optional[str] = None
    expected_delivery_item_id: Optional[int] = None
    supplier_type: Optional[Literal["client", "logical_location"]] = None
    client_supplier_id: Optional[int] = None
    status: Literal["active", "empty"]
    quantity: Decimal  # on hand, base unit: the sum of the pack's ledger rows (item 13)
    created_by: int
    created_at: datetime
    # Item 14 (Accessory Inventory page): the item's color / size / values, unit, client
    item_color: Optional[str] = None
    item_size: Optional[str] = None
    value_lines: List[AccessoryValueLine] = []
    uom_code: str
    client_id: Optional[int] = None
    item_weighs: bool = False  # item 32: its item is counted by weight
    # Item 17: the delivery the pack was received on, and its batch ("B-12",
    # = the delivery number; None for a pack on no delivery)
    delivery_id: Optional[int] = None
    batch_no: Optional[str] = None

    class Config:
        from_attributes = True


class AccessoryLedgerEntry(BaseModel):
    """One ledger row. `balance` (pack history only) = the pack's quantity
    after this row. who / when / why come from its posting."""
    id: int
    posting_id: int
    pack_id: int
    accessory_item_id: int
    entry_type: str
    qty_delta: Decimal
    balance: Optional[Decimal] = None
    job_order_id: Optional[int] = None
    accessory_receipt_item_id: Optional[int] = None
    reversal_of: Optional[int] = None
    jo_requirement_id: Optional[int] = None  # item 19
    weighed_kg: Optional[Decimal] = None  # item 32: counted by weight
    weight_sample_id: Optional[int] = None
    needle_exchange_id: Optional[int] = None  # item 29
    internal_receipt_id: Optional[int] = None  # item 20: the issue receipt
    over_issue_reason: Optional[str] = None  # item 20
    is_reversed: bool
    reason: Optional[str] = None
    created_by: int
    created_by_name: Optional[str] = None  # item 14
    created_at: datetime
    job_order_number: Optional[str] = None  # item 14
    location_name: Optional[str] = None  # item 21: issued to / returned from

    class Config:
        from_attributes = True


class AccessoryRequirement(BaseModel):
    """A job order's accessory requirement line (item 19, read only: written by
    the planning system). Quantities in the item's base unit; issued /
    returned / used / remaining come from the ledger."""
    id: int
    job_order_id: int
    job_order_number: str
    job_order_client_id: Optional[int] = None
    job_order_client_name: Optional[str] = None
    accessory_item_id: int
    item_code: str
    item_description: str
    item_color: Optional[str] = None
    item_size: Optional[str] = None
    value_lines: List[AccessoryValueLine] = []
    uom_code: str
    other_client: bool
    qty_needed: Decimal
    issued: Decimal
    returned: Decimal
    used: Decimal
    remaining: Decimal
    # Item 20: on issue receipts not confirmed yet (not in issued / remaining)
    pending: Decimal = Decimal(0)
    status: str
    remarks: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class AccessoryRequirementJobOrder(BaseModel):
    """A job order not archived (issue / return: pick the JO). Item 42:
    `lines` = 0 means no requirement list yet (tracked only)."""
    job_order_id: int
    job_order_number: str
    client_name: Optional[str] = None
    lines: int


class AccessoryOpenJobOrder(BaseModel):
    """Item 24 dashboard: an open job order with requirement lines still to issue."""
    job_order_id: int
    job_order_number: str
    priority: Optional[int] = None
    client_name: Optional[str] = None
    lines: int
    lines_to_issue: int
    lines_over_issued: int
    items_out: int = 0  # item 42: tracked-only items with stock still out


class AccessoryTrackedItem(BaseModel):
    """Item 42: an item issued to a job order with no requirement line
    (tracked only), base unit. out = issued - returned."""
    job_order_id: int
    job_order_number: str
    client_name: Optional[str] = None
    accessory_item_id: int
    item_code: str
    item_description: str
    uom_code: str
    issued: Decimal
    returned: Decimal
    out: Decimal
    pending: Decimal  # on issues not confirmed yet


class AccessoryShortage(BaseModel):
    """Item 20 shortage report, one row per item, base unit: what open job
    orders still need vs what this warehouse has. short = remaining - on_hand."""
    accessory_item_id: int
    item_code: str
    item_description: str
    uom_code: str
    job_orders: int
    remaining: Decimal
    on_hand: Decimal
    short: Decimal


class AccessoryRequirementPage(BaseModel):
    items: List[AccessoryRequirement]
    total: int


class AccessoryPosting(BaseModel):
    id: int
    supplier_receipt_id: Optional[int] = None
    internal_receipt_id: Optional[int] = None
    external_receipt_id: Optional[int] = None
    reason: Optional[str] = None
    reverses_posting_id: Optional[int] = None
    reversed_by_posting_id: Optional[int] = None
    created_by: int
    created_at: datetime
    entries: List[AccessoryLedgerEntry]

    class Config:
        from_attributes = True


class AccessoryReverseIn(BaseModel):
    """Why the posting is being cancelled (required)."""
    reason: str = Field(..., min_length=1, max_length=500)


class AccessoryReceiveIn(BaseModel):
    """Receive Packs (item 17): `pack_count` packs of one item, each holding
    `qty_per_pack` in `uom_id` (default: the item's base unit). With
    `expected_delivery_item_id` (the line picked in "load a delivery" mode)
    every pack goes to that line; without it each pack is matched to the
    oldest open line for the item from this supplier. `opening_stock` (item
    25): stock already on the shelves before the system: no supplier, no
    delivery line, posted as the opening balance. The acting user is the
    logged-in one."""
    warehouse_id: int
    accessory_item_id: int
    opening_stock: bool = False
    supplier_type: Optional[Literal["client", "logical_location"]] = None
    client_supplier_id: Optional[int] = None
    rack_id: Optional[int] = None  # None = put away later
    expected_delivery_item_id: Optional[int] = None
    pack_count: int = Field(1, ge=1, le=200)
    # Counted items: the quantity per pack (required). Count-by-weight items
    # (item 32): leave it out and send `pack_weights_kg` (one per pack; the
    # number of packs is its length) + a sample: `new_sample`, or
    # `weight_sample_id` of a sample of this item taken today.
    qty_per_pack: Optional[Decimal] = Field(None, gt=0)
    uom_id: Optional[int] = None
    pack_weights_kg: Optional[List[Decimal]] = Field(None, min_length=1, max_length=200)
    new_sample: Optional[AccessoryWeightSampleIn] = None
    weight_sample_id: Optional[int] = None


class AccessoryToleranceWarning(BaseModel):
    """Item 32: the weighed estimate is more than the tolerance away from what
    the delivery line(s) still expected. A warning only; nothing is blocked."""
    expected: Decimal
    estimated: Decimal
    difference: Decimal
    difference_pct: Decimal
    tolerance_pct: Decimal


class AccessoryReceiveOut(BaseModel):
    posting_id: int  # one posting per Add; Undo cancels it
    packs: List[AccessoryPack]
    weight_sample: Optional[AccessoryWeightSample] = None  # item 32: the sample used
    tolerance_warning: Optional[AccessoryToleranceWarning] = None


# ── Pack operations (item 21): returns, split, merge, reclassify ────────────
# Quantities are typed in `uom_id` (None = the item's base unit). The acting
# user is the logged-in one. Rules: domains/accessories/pack_ops.py.

class AccessoryReturnLocation(BaseModel):
    """A place a requirement line's stock was issued to (a "returned from" choice)."""
    id: int
    name: str


class AccessoryReturnableLine(BaseModel):
    """A JO requirement line, or (item 42) a tracked-only item
    (`jo_requirement_id` None), with stock still out from this warehouse."""
    jo_requirement_id: Optional[int] = None
    job_order_id: int
    accessory_item_id: int
    item_code: str
    item_description: str
    uom_code: str
    issued: Decimal
    returned: Decimal
    out: Decimal  # issued - returned = the most that can come back
    last_location_id: Optional[int] = None  # where the latest issue went (default "returned from")
    # Where this line's stock was issued to, latest first: the only choices for "returned from".
    locations: List[AccessoryReturnLocation] = []


class AccessoryReturnIn(BaseModel):
    warehouse_id: int
    job_order_id: int
    jo_requirement_id: Optional[int] = None
    accessory_item_id: Optional[int] = None  # item 42: a tracked-only item (no requirement line)
    qty: Decimal = Field(..., gt=0)
    uom_id: Optional[int] = None
    from_location_id: int  # the internal location / production line it came back from
    pack_id: Optional[int] = None  # None = a new pack (its source = from_location_id)
    rack_id: Optional[int] = None  # new pack only; None = put away later
    reason: Optional[str] = Field(None, max_length=500)


class AccessoryReturnOut(BaseModel):
    posting_id: int
    pack: AccessoryPack
    created: bool  # True = a new pack (print its label)


class AccessorySplitIn(BaseModel):
    """`pack_count` new packs, each with `qty`. Same rack as the source unless
    `keep_rack` is false (then `rack_id`, None = no rack)."""
    pack_count: int = Field(1, ge=1, le=100)
    qty: Decimal = Field(..., gt=0)
    uom_id: Optional[int] = None
    keep_rack: bool = True
    rack_id: Optional[int] = None


class AccessorySplitOut(BaseModel):
    posting_id: int
    source: AccessoryPack
    packs: List[AccessoryPack]


class AccessoryMergeIn(BaseModel):
    """Empty every pack of `from_pack_ids` into the kept pack (path)."""
    from_pack_ids: List[int] = Field(..., min_length=1, max_length=100)


class AccessoryMergeOut(BaseModel):
    posting_id: int
    pack: AccessoryPack


class AccessoryReclassifyIn(BaseModel):
    """Admin only. `qty` None = everything free in the pack."""
    target_item_id: int
    qty: Optional[Decimal] = Field(None, gt=0)
    uom_id: Optional[int] = None
    reason: str = Field(..., min_length=1, max_length=500)
    keep_rack: bool = True
    rack_id: Optional[int] = None


class AccessoryReclassifyOut(BaseModel):
    posting_id: int
    source: AccessoryPack
    pack: AccessoryPack


class AccessoryAdjustIn(BaseModel):
    """Admin (item 22): what was actually counted in the pack, in `uom_id`
    (None = base unit); 0 = nothing left. The difference is posted."""
    counted: Decimal = Field(..., ge=0)
    uom_id: Optional[int] = None
    reason: str = Field(..., min_length=1, max_length=500)


class AccessoryWriteOffIn(BaseModel):
    """Admin (item 22): damaged / obsolete stock out. `qty` None = everything free."""
    qty: Optional[Decimal] = Field(None, gt=0)
    uom_id: Optional[int] = None
    reason: str = Field(..., min_length=1, max_length=500)


class AccessoryPackPostingOut(BaseModel):
    """One posting on one pack (adjustment, write-off) and the pack after it."""
    posting_id: int
    pack: AccessoryPack


class AccessoryItemMergeIn(BaseModel):
    """Admin (item 23): merge this item (the duplicate) into `keep_item_id`."""
    keep_item_id: int
    reason: str = Field(..., min_length=1, max_length=400)


class AccessoryItemMergePreview(BaseModel):
    """What a merge would do, and what stops it (`blockers`, empty = ready)."""
    duplicate: AccessoryItem
    keep: AccessoryItem
    packs: List[AccessoryPack]  # packs with stock that get a new pack of the kept item
    total: Decimal  # their stock together, base unit
    refs: int
    delivery_lines: int  # on open deliveries
    conversions: int  # copied to the kept item
    category_differs: bool
    blockers: List[str]


class AccessoryItemMergeOut(BaseModel):
    posting_id: Optional[int] = None  # None when the duplicate had no stock
    item: AccessoryItem  # the duplicate, now switched off
    new_packs: List[AccessoryPack]


# ── Item import from Excel (item 35) ────────────────────────────────────────

class AccessoryImportMessage(BaseModel):
    """One problem on a row, as a code the screen translates. `field` is a
    column key (category, client, base_unit, description, color, size,
    ref_owner, ref_code, ref_description, min_stock)."""
    code: Literal[
        "required", "too_long", "unknown", "switched_off", "no_client_code",
        "other_client", "ref_taken", "ref_twice", "similar_item", "similar_row",
        "bad_number", "whole_number",
    ]
    field: Optional[str] = None
    value: Optional[str] = None
    max: Optional[int] = None
    row: Optional[int] = None  # the other row (ref_twice, similar_row)
    item_code: Optional[str] = None  # the existing item (ref_taken, similar_item)


class AccessoryImportRow(BaseModel):
    row: int  # row number in the sheet
    values: Dict[str, Optional[str]]
    errors: List[AccessoryImportMessage]  # any error blocks the whole import
    warnings: List[AccessoryImportMessage]  # allowed


class AccessoryImportPreview(BaseModel):
    rows: List[AccessoryImportRow]
    ok_count: int
    error_count: int


class AccessoryImportCreated(BaseModel):
    row: int
    id: int
    code: str


class AccessoryPackFree(BaseModel):
    pack_id: int
    quantity: Decimal  # on hand
    held: Decimal  # on open lines (issues not confirmed, supplier returns not sent)
    free: Decimal  # quantity - held


class AccessoryPackPage(BaseModel):
    items: List[AccessoryPack]
    total: int


class StockItemFilters(BaseModel):
    """Which items, for the pack list and the stock roll-ups (item 14): the
    Items page quick search `q` and its advanced fields, same meaning (see
    `AccessoryItemSearch`). client_id = that client's items; generic = items
    for no client (client_id ignored). Inactive items with stock still count."""
    q: Optional[str] = None
    code: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    ref_code: Optional[str] = None
    ref_client_id: Optional[int] = None
    ref_supplier_id: Optional[int] = None
    base_uom_id: Optional[int] = None
    category_id: Optional[int] = None
    line_value: Optional[str] = None
    template_id: Optional[int] = None
    line: List[str] = Field(default_factory=list)  # "key:text", one template line each
    client_id: Optional[int] = None
    generic: bool = False

    def item_search(self) -> "AccessoryItemSearch":
        fields = self.model_dump(include=set(StockItemFilters.model_fields) - {"generic"})
        return AccessoryItemSearch(**fields, generic_only=self.generic, active_only=False)


class AccessoryPackSearch(StockItemFilters):
    """Filters of the pack list; all given must match. `unracked=true` = only
    packs waiting for put-away (rack_id given at the same time is ignored)."""
    warehouse_id: Optional[int] = None
    accessory_item_id: Optional[int] = None
    rack_id: Optional[int] = None
    unracked: bool = False
    status: Optional[Literal["active", "empty"]] = None
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0)


class AccessoryStockSearch(StockItemFilters):
    """Accessory Inventory roll-up (item 14): stock grouped by item, client or
    rack, with the same filters as the pack list. Empty packs are left out
    unless include_empty. Read from the query string."""
    group_by: Literal["item", "client", "rack"] = "item"
    # By item only: one row per template holding all its variants' stock
    # (like the Items page). Off when a template is chosen (its variants list)
    group_variants: bool = False
    warehouse_id: Optional[int] = None
    rack_id: Optional[int] = None
    unracked: bool = False
    include_empty: bool = False
    # Item 39: only items below their minimum stock in this warehouse.
    below_min: bool = False
    limit: int = Field(50, ge=1, le=500)
    offset: int = Field(0, ge=0)


class AccessoryStockLevel(BaseModel):
    """Item 39: an item with a minimum, against its free stock in one
    warehouse (base unit). status red < minimum <= amber < 1.5 x minimum <= green."""
    accessory_item_id: int
    code: str
    description: str
    template_id: Optional[int] = None
    uom_code: Optional[str] = None
    min_stock: Decimal
    on_hand: Decimal
    held: Decimal
    free: Decimal
    level_pct: Decimal
    status: Literal["red", "amber", "green"]


class AccessoryLookupRef(BaseModel):
    """Item 24: a client's or supplier's code for the item, with whose it is."""
    ref_code: str
    party: Literal["client", "supplier"]
    party_name: Optional[str] = None


class AccessoryLookupRow(BaseModel):
    """Item 24 Trim Code Lookup: an item found by our code or a reference
    code, and its stock in one warehouse (base unit; a template = the sum of
    its variants). unracked = the part waiting for put-away."""
    accessory_item_id: int
    code: str
    description: str
    color: Optional[str] = None
    size: Optional[str] = None
    value_lines: List[AccessoryValueLine] = []
    uom_code: str
    client_name: Optional[str] = None
    is_template: bool
    active: bool
    merged_into_code: Optional[str] = None
    refs: List[AccessoryLookupRef] = []
    on_hand: Decimal
    pack_count: int
    unracked: Decimal


class AccessoryAttention(BaseModel):
    """Item 24 Needs Attention counts for one warehouse. Deliveries count
    while open or for `days` days after closing."""
    unracked_packs: int
    over_received: int
    closed_short: int
    over_issue_receipts: int
    days: int


class AccessoryStockTotal(BaseModel):
    """How much, in one unit. A client or rack holding items in several units
    gets one total per unit (pieces and metres are never added together)."""
    uom_id: int
    uom_code: str
    qty: Decimal


class AccessoryStockRow(BaseModel):
    """One row of a roll-up. key = item / client / rack id; None = generic
    items (by client) or packs waiting for put-away (by rack). code = item
    code / client code / rack code; name = item description / client name."""
    key: Optional[int] = None
    code: Optional[str] = None
    name: Optional[str] = None
    color: Optional[str] = None  # item rows only, down to client_name
    size: Optional[str] = None
    value_lines: List[AccessoryValueLine] = []
    client_name: Optional[str] = None
    item_count: int
    pack_count: int
    totals: List[AccessoryStockTotal]
    # By item + group_variants: > 0 = a template row, summing this many
    # variants in stock (open them with template_id=key)
    variant_count: int = 0


class AccessoryStockPage(BaseModel):
    items: List[AccessoryStockRow]
    total: int


class AccessoryPackMoveIn(BaseModel):
    """Put a pack on a rack, or take it off one (`rack_id: null`)."""
    rack_id: Optional[int] = None


class AccessoryPackMove(BaseModel):
    id: int
    pack_id: int
    from_rack_id: Optional[int] = None
    from_rack_code: Optional[str] = None
    to_rack_id: Optional[int] = None
    to_rack_code: Optional[str] = None
    moved_by: int
    moved_by_name: Optional[str] = None  # item 14
    moved_at: datetime

    class Config:
        from_attributes = True

# Box schemas
class BoxBase(BaseModel):
    rack_id: Optional[int] = None
    client_id: int
    barcode: str = Field(..., min_length=1, max_length=100)
    weight: Optional[float] = Field(None, ge=0)
    received: bool = Field(default=False)
    carton_number: Optional[int] = None
    shipment_id: Optional[int] = None

class BoxCreate(BoxBase):
    pass

class BoxUpdate(BaseModel):
    rack_id: Optional[int] = None
    client_id: Optional[int] = None
    barcode: Optional[str] = Field(None, min_length=1, max_length=100)
    weight: Optional[float] = Field(None, ge=0)
    received: Optional[bool] = None
    carton_number: Optional[int] = None
    shipment_id: Optional[int] = None

class BoxInDB(BoxBase):
    id: int

    class Config:
        from_attributes = True

class Box(BoxInDB):
    pass

class BoxWithRack(Box):
    rack: Optional[WarehouseRack] = None

class BoxWithClient(Box):
    client: Optional[Client] = None

class BoxWithDetails(Box):
    client: Optional[Client] = None
    rack: Optional[WarehouseRack] = None

class BoxAggregationBase(BaseModel):
    box_id: int
    barcode: str
    rack_id: Optional[int] = None
    client_id: int
    box_weight: Optional[float] = None
    received: bool = False
    carton_number: Optional[int] = None
    shipment_id: Optional[int] = None
    rack_code: Optional[str] = None
    client_name: Optional[str] = None
    total_pieces: int = 0
    distinct_items: int = 0
    distinct_models: int = 0
    distinct_colors: int = 0
    distinct_sizes: int = 0
    model_names: List[str] = []
    color_names: List[str] = []
    size_values: List[str] = []
    job_order_item_ids: Optional[List[int]] = []
    total_content_weight: float = 0.0
    max_piece_count: Optional[int] = None
    min_piece_count: Optional[int] = None
    avg_piece_count: Optional[float] = None

    @field_validator('job_order_item_ids', 'model_names', 'color_names', 'size_values', mode='before')
    @classmethod
    def handle_none_lists(cls, v):
        return v if v is not None else []

    class Config:
        from_attributes = True

class BoxAggregation(BoxAggregationBase):
    pass

# Box Content schemas
class BoxContentBase(BaseModel):
    box_id: int
    job_order_item_id: Optional[int] = None
    model_id: Optional[int] = None
    color_id: Optional[int] = None
    size_id: Optional[int] = None
    piece_count: int = Field(..., ge=0)
    weight: Optional[float] = Field(None, ge=0)

class BoxContentCreate(BoxContentBase):
    pass

class BoxContentUpdate(BaseModel):
    job_order_item_id: Optional[int] = None
    model_id: Optional[int] = None
    color_id: Optional[int] = None
    size_id: Optional[int] = None
    piece_count: Optional[int] = Field(None, ge=0)
    weight: Optional[float] = Field(None, ge=0)

class BoxContentInDB(BoxContentBase):
    id: int

    class Config:
        from_attributes = True

class BoxContent(BoxContentInDB):
    pass

class BoxContentWithDetails(BoxContent):
    job_order_item: Optional[Dict[str, Any]] = None
    model: Optional[Model] = None
    color: Optional[Color] = None
    size: Optional[Size] = None

# Job Order Item schemas
class JobOrderItemBase(BaseModel):
    job_order_id: int
    color_id: int
    size_id: int
    quantity: int
    weight: Optional[float] = None

class JobOrderItemCreate(JobOrderItemBase):
    pass

class JobOrderItemUpdate(BaseModel):
    job_order_id: Optional[int] = None
    color_id: Optional[int] = None
    size_id: Optional[int] = None
    quantity: Optional[int] = None
    weight: Optional[float] = None

class JobOrderItemInDB(JobOrderItemBase):
    id: int

    class Config:
        from_attributes = True

class JobOrderItem(JobOrderItemInDB):
    pass

class JobOrderItemWithDetails(JobOrderItem):
    job_order: Optional[Dict[str, Any]] = None
    color: Optional[Color] = None
    size: Optional[Size] = None

# Logical Location schemas
class LogicalLocationBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    contact_name: Optional[str] = Field(None, max_length=100)
    contact_number: Optional[str] = Field(None, max_length=20)
    location_type: LogicalLocationType = LogicalLocationType.INTERNAL
    supplier_type: Optional[str] = Field(None, max_length=100)

class LogicalLocationCreate(LogicalLocationBase):
    pass

class LogicalLocationUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    contact_name: Optional[str] = Field(None, max_length=100)
    contact_number: Optional[str] = Field(None, max_length=20)
    location_type: Optional[LogicalLocationType] = None
    supplier_type: Optional[str] = Field(None, max_length=100)

class LogicalLocationInDB(LogicalLocationBase):
    id: int

    class Config:
        from_attributes = True

class LogicalLocation(LogicalLocationInDB):
    pass

# ── Supplier Receipt schemas ────────────────────────────────────────────────

class SupplierReceiptBase(BaseModel):
    source_warehouse_id: int
    target_logical_location_id: int
    remarks: Optional[str] = None

class SupplierReceiptCreate(SupplierReceiptBase):
    pass

class SupplierReceiptUpdate(BaseModel):
    source_warehouse_id: Optional[int] = None
    target_logical_location_id: Optional[int] = None
    remarks: Optional[str] = None

class SupplierReceiptInDB(SupplierReceiptBase):
    id: int
    closed: bool
    status: str
    issued_by: Optional[int] = None
    closed_by: Optional[int] = None
    issued_at: datetime
    closed_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class SupplierReceipt(SupplierReceiptInDB):
    pass

# ── Internal Receipt schemas ────────────────────────────────────────────────

class InternalReceiptBase(BaseModel):
    source_warehouse_id: int
    target_logical_location_id: int
    # Accessory issues (item 20): required there, not allowed on fabric
    job_order_id: Optional[int] = None

class InternalReceiptCreate(InternalReceiptBase):
    pass

class InternalReceiptUpdate(BaseModel):
    source_warehouse_id: Optional[int] = None
    target_logical_location_id: Optional[int] = None
    job_order_id: Optional[int] = None

class InternalReceiptInDB(InternalReceiptBase):
    id: int
    closed: bool
    status: str
    issued_by: Optional[int] = None
    closed_by: Optional[int] = None
    issued_at: datetime
    confirmed_by: Optional[int] = None
    job_order_number: Optional[str] = None
    # Accessory issues: lines past their requirement's remaining (D-2)
    over_issue_count: int = 0

    class Config:
        from_attributes = True

class InternalReceipt(InternalReceiptInDB):
    pass

# ── External Receipt schemas ────────────────────────────────────────────────

class ExternalReceiptBase(BaseModel):
    source_warehouse_id: int
    receiver: str = Field(..., min_length=1, max_length=255)

class ExternalReceiptCreate(ExternalReceiptBase):
    pass

class ExternalReceiptUpdate(BaseModel):
    source_warehouse_id: Optional[int] = None
    receiver: Optional[str] = Field(None, min_length=1, max_length=255)

class ExternalReceiptInDB(ExternalReceiptBase):
    id: int
    closed: bool
    status: str
    issued_by: Optional[int] = None
    closed_by: Optional[int] = None
    issued_at: datetime
    closed_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class ExternalReceipt(ExternalReceiptInDB):
    pass

# ── Fabric Receipt Item schemas ─────────────────────────────────────────────

_FABRIC_ITEM_TYPES = ("FabricRoll", "UndyedFabricRoll")

class FabricReceiptItemBase(BaseModel):
    item_type: str = Field(..., description="FabricRoll | UndyedFabricRoll")
    dyed_roll_id: Optional[int] = None
    undyed_roll_id: Optional[int] = None

    @field_validator("item_type")
    @classmethod
    def validate_item_type(cls, v: str) -> str:
        if v not in _FABRIC_ITEM_TYPES:
            raise ValueError(f"item_type must be one of {_FABRIC_ITEM_TYPES}")
        return v

class FabricReceiptItemCreate(FabricReceiptItemBase):
    pass

class FabricReceiptItemInDB(FabricReceiptItemBase):
    id: int
    supplier_receipt_id: Optional[int] = None
    internal_receipt_id: Optional[int] = None
    external_receipt_id: Optional[int] = None

    class Config:
        from_attributes = True

class FabricReceiptItem(FabricReceiptItemInDB):
    pass

# ── Box Receipt Item schemas ─────────────────────────────────────────────────

class BoxReceiptItemBase(BaseModel):
    box_id: Optional[int] = None

class BoxReceiptItemCreate(BoxReceiptItemBase):
    pass

class BoxReceiptItemInDB(BoxReceiptItemBase):
    id: int
    supplier_receipt_id: Optional[int] = None
    internal_receipt_id: Optional[int] = None
    external_receipt_id: Optional[int] = None

    class Config:
        from_attributes = True

class BoxReceiptItem(BoxReceiptItemInDB):
    pass

# ── Accessory Receipt Item schemas ───────────────────────────────────────────

class AccessoryReceiptItemCreate(BaseModel):
    """Scan a pack onto an issue receipt (item 20). Give the scanned `barcode`
    (`1042*ACC`) or the `pack_id`. `qty` is in `uom_id` (None = the item's
    base unit). The job order comes from the receipt and the requirement line
    from the pack's item. `over_issue_reason` is required when the line takes
    the requirement past its remaining quantity, and ignored otherwise."""
    barcode: Optional[str] = Field(None, max_length=50)
    pack_id: Optional[int] = None
    qty: Decimal = Field(..., gt=0)
    uom_id: Optional[int] = None
    over_issue_reason: Optional[str] = Field(None, max_length=500)


class AccessoryReceiptItem(BaseModel):
    """A pack line of an accessory receipt; `qty` in the item's base unit.
    `posted` = taken out of stock (the issue is confirmed / the supplier
    return is sent); `reversed` = an admin reversed it since (item 22)."""
    id: int
    supplier_receipt_id: Optional[int] = None
    internal_receipt_id: Optional[int] = None
    external_receipt_id: Optional[int] = None
    pack_id: int
    accessory_item_id: int
    item_code: str
    item_description: str
    item_color: Optional[str] = None
    item_size: Optional[str] = None
    value_lines: List[AccessoryValueLine] = []
    uom_code: str
    qty: Decimal
    job_order_id: Optional[int] = None
    job_order_number: Optional[str] = None
    jo_requirement_id: Optional[int] = None
    over_issue: bool
    over_issue_reason: Optional[str] = None
    posted: bool
    reversed: bool = False
    created_by: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True

# ── Single Transaction schemas ──────────────────────────────────────────────

class SingleTransactionBase(BaseModel):
    type: SingleTransactionType
    warehouse_id: int
    logical_location_id: Optional[int] = None
    receiver_name: Optional[str] = Field(None, max_length=255)
    item_type: ItemType
    item_id: int
    remarks: Optional[str] = None

class SingleTransactionCreate(SingleTransactionBase):
    pass

class SingleTransactionUpdate(BaseModel):
    type: Optional[SingleTransactionType] = None
    warehouse_id: Optional[int] = None
    logical_location_id: Optional[int] = None
    receiver_name: Optional[str] = Field(None, max_length=255)
    item_type: Optional[ItemType] = None
    item_id: Optional[int] = None
    remarks: Optional[str] = None

class SingleTransactionInDB(SingleTransactionBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

class SingleTransaction(SingleTransactionInDB):
    pass

# ── Material schemas ────────────────────────────────────────────────────────

class MaterialBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)

class MaterialCreate(MaterialBase):
    pass

class MaterialInDB(MaterialBase):
    id: int

    class Config:
        from_attributes = True

class Material(MaterialInDB):
    pass

# ── Client Fabric Code schemas ──────────────────────────────────────────────

class ClientFabricCodeBase(BaseModel):
    client_id: int
    color_id: int
    material_id: int
    fabric_code: Optional[str] = Field(None, max_length=100)

class ClientFabricCodeCreate(ClientFabricCodeBase):
    pass

class ClientFabricCodeUpdate(BaseModel):
    client_id: Optional[int] = None
    color_id: Optional[int] = None
    material_id: Optional[int] = None
    fabric_code: Optional[str] = Field(None, max_length=100)

class ClientFabricCodeInDB(ClientFabricCodeBase):
    id: int

    class Config:
        from_attributes = True

class ClientFabricCode(ClientFabricCodeInDB):
    pass


class FabricCodeLookupResult(BaseModel):
    client_fabric_code_id: int
    fabric_code: Optional[str] = None
    client_id: int
    client_name: str
    material_id: int
    material_name: str
    color_id: int
    color_name: str
    # Currently in-stock dyed rolls for this fabric code (status 'in')
    in_stock_weight: float
    in_stock_length: Optional[float] = None
    in_stock_rolls: int

# ── Lot schemas ─────────────────────────────────────────────────────────────

class LotBase(BaseModel):
    client_fabric_code_id: int
    lot_number: str = Field(..., min_length=1, max_length=50)

class LotCreate(LotBase):
    pass

class LotUpdate(BaseModel):
    client_fabric_code_id: Optional[int] = None
    lot_number: Optional[str] = Field(None, min_length=1, max_length=50)

class LotInDB(LotBase):
    id: int

    class Config:
        from_attributes = True

class Lot(LotInDB):
    pass

class LotWithDetails(Lot):
    client_fabric_code: Optional[ClientFabricCode] = None

_ROLL_STATUS_PATTERN = "^(in|out)$"

# ── Dyed Fabric Roll schemas ────────────────────────────────────────────────

class DyedFabricRollBase(BaseModel):
    client_fabric_code_id: int
    lot_id: Optional[int] = None
    gsm: Optional[float] = Field(None, ge=0)
    fabric_width: Optional[float] = Field(None, ge=0)
    weight: float = Field(..., ge=0)
    length: Optional[float] = Field(None, ge=0)
    status: str = Field(default="in", pattern=_ROLL_STATUS_PATTERN)
    rack_id: Optional[int] = None
    # The warehouse the roll is in (item 31). On create: required when no rack
    # is given; with a rack it is the rack's warehouse.
    warehouse_id: Optional[int] = None
    defect_points: Optional[int] = Field(None, ge=0)
    quality_grade: Optional[str] = Field(None, max_length=20)
    received_date: Optional[datetime] = None
    issued_date: Optional[datetime] = None
    supplier: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None
    # Roll lineage: this roll was split/re-ingested from another dyed roll.
    # Optional — not yet surfaced in the ingestion UI.
    original_roll_id: Optional[int] = None

class DyedFabricRollCreate(DyedFabricRollBase):
    pass

class DyedFabricRollUpdate(BaseModel):
    client_fabric_code_id: Optional[int] = None
    lot_id: Optional[int] = None
    gsm: Optional[float] = Field(None, ge=0)
    fabric_width: Optional[float] = Field(None, ge=0)
    weight: Optional[float] = Field(None, ge=0)
    length: Optional[float] = Field(None, ge=0)
    status: Optional[str] = Field(None, pattern=_ROLL_STATUS_PATTERN)
    rack_id: Optional[int] = None
    defect_points: Optional[int] = Field(None, ge=0)
    quality_grade: Optional[str] = Field(None, max_length=20)
    received_date: Optional[datetime] = None
    issued_date: Optional[datetime] = None
    supplier: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None
    original_roll_id: Optional[int] = None

class DyedFabricRollInDB(DyedFabricRollBase):
    id: int
    expected_delivery_item_id: Optional[int] = None
    # Set server-side from the authenticated user at creation — never client-supplied.
    ingested_by: Optional[int] = None

    class Config:
        from_attributes = True

class DyedFabricRoll(DyedFabricRollInDB):
    # Set transiently by CRUD when the roll was auto-matched to an expected
    # delivery on creation; never stored on the roll itself.
    matched_delivery_id: Optional[int] = None

class DyedFabricRollWithDetails(DyedFabricRoll):
    client_fabric_code: Optional[ClientFabricCode] = None
    lot: Optional[Lot] = None

class FabricRollDetail(BaseModel):
    id: int
    weight: float
    length: Optional[float] = None
    status: str
    material_name: str
    color_name: str
    lot_number: Optional[str] = None
    client_fabric_code_id: int
    fabric_code: Optional[str] = None
    client_name: Optional[str] = None
    gsm: Optional[float] = None
    fabric_width: Optional[float] = None
    rack_code: Optional[str] = None
    supplier: Optional[str] = None
    received_date: Optional[datetime] = None

# ── Undyed Fabric Roll schemas ──────────────────────────────────────────────

class UndyedFabricRollBase(BaseModel):
    client_id: int
    material_id: int
    lot_number: Optional[str] = Field(None, max_length=50)
    gsm: Optional[float] = Field(None, ge=0)
    fabric_width: Optional[float] = Field(None, ge=0)
    weight: float = Field(..., ge=0)
    length: Optional[float] = Field(None, ge=0)
    status: str = Field(default="in", pattern=_ROLL_STATUS_PATTERN)
    rack_id: Optional[int] = None
    # The warehouse the roll is in (item 31). On create: required when no rack
    # is given; with a rack it is the rack's warehouse.
    warehouse_id: Optional[int] = None
    defect_points: Optional[int] = Field(None, ge=0)
    quality_grade: Optional[str] = Field(None, max_length=20)
    received_date: Optional[datetime] = None
    issued_date: Optional[datetime] = None
    supplier: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None

class UndyedFabricRollCreate(UndyedFabricRollBase):
    pass

class UndyedFabricRollUpdate(BaseModel):
    client_id: Optional[int] = None
    material_id: Optional[int] = None
    lot_number: Optional[str] = Field(None, max_length=50)
    gsm: Optional[float] = Field(None, ge=0)
    fabric_width: Optional[float] = Field(None, ge=0)
    weight: Optional[float] = Field(None, ge=0)
    length: Optional[float] = Field(None, ge=0)
    status: Optional[str] = Field(None, pattern=_ROLL_STATUS_PATTERN)
    rack_id: Optional[int] = None
    defect_points: Optional[int] = Field(None, ge=0)
    quality_grade: Optional[str] = Field(None, max_length=20)
    received_date: Optional[datetime] = None
    issued_date: Optional[datetime] = None
    supplier: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None

class UndyedFabricRollInDB(UndyedFabricRollBase):
    id: int
    expected_delivery_item_id: Optional[int] = None
    # Set server-side from the authenticated user at creation — never client-supplied.
    ingested_by: Optional[int] = None

    class Config:
        from_attributes = True

class UndyedFabricRoll(UndyedFabricRollInDB):
    # Set transiently by CRUD when the roll was auto-matched to an expected
    # delivery on creation; never stored on the roll itself.
    matched_delivery_id: Optional[int] = None

class UndyedFabricRollWithDetails(UndyedFabricRoll):
    client: Optional[Client] = None
    material: Optional[Material] = None

class UndyedFabricRollDetail(BaseModel):
    """Scan-lookup projection mirroring FabricRollDetail (no color/fabric code)."""
    id: int
    weight: float
    length: Optional[float] = None
    status: str
    material_name: str
    lot_number: Optional[str] = None
    client_id: int
    material_id: int
    client_name: Optional[str] = None
    gsm: Optional[float] = None
    fabric_width: Optional[float] = None
    rack_code: Optional[str] = None
    supplier: Optional[str] = None
    received_date: Optional[datetime] = None


# ── Rack contents (scan quick-view) schemas ─────────────────────────────────

class RackDyedGroup(BaseModel):
    """Dyed rolls in a rack, grouped by fabric code + lot."""
    client_fabric_code_id: int
    fabric_code: Optional[str] = None
    client_name: str
    material_name: str
    color_name: str
    lot_number: Optional[str] = None
    roll_count: int
    total_weight: float
    total_length: Optional[float] = None


class RackUndyedGroup(BaseModel):
    """Undyed rolls in a rack, grouped by client + material + lot."""
    client_id: int
    client_name: str
    material_id: int
    material_name: str
    lot_number: Optional[str] = None
    roll_count: int
    total_weight: float
    total_length: Optional[float] = None


class RackContents(BaseModel):
    rack_id: int
    rack_code: str
    warehouse_id: int
    roll_count: int
    total_weight: float
    dyed_groups: List[RackDyedGroup]
    undyed_groups: List[RackUndyedGroup]

# ── Inventory view schemas ──────────────────────────────────────────────────

class InventoryRollDetail(BaseModel):
    id: int
    weight: float
    length: Optional[float] = None
    gsm: Optional[float] = None
    fabric_width: Optional[float] = None
    status: str
    received_date: Optional[datetime] = None
    issued_date: Optional[datetime] = None
    rack_id: Optional[int] = None
    rack_code: Optional[str] = None
    quality_grade: Optional[str] = None
    defect_points: Optional[int] = None
    remarks: Optional[str] = None
    original_roll_id: Optional[int] = None

    class Config:
        from_attributes = True


class InventoryLotGroup(BaseModel):
    lot_id: Optional[int] = None
    lot_number: Optional[str] = None
    supplier: Optional[str] = None
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    rolls: List["InventoryRollDetail"]


class FabricCodeInventory(BaseModel):
    client_fabric_code_id: int
    fabric_code: Optional[str] = None
    color_id: int
    color_name: str
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    lot_groups: List[InventoryLotGroup]


class MaterialInventoryGroup(BaseModel):
    material_id: int
    material_name: str
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    fabric_codes: List[FabricCodeInventory]


class ClientInventoryGroup(BaseModel):
    client_id: int
    client_name: str
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    materials: List[MaterialInventoryGroup]


class UndyedInventoryRollDetail(BaseModel):
    id: int
    weight: float
    length: Optional[float] = None
    gsm: Optional[float] = None
    fabric_width: Optional[float] = None
    status: str
    received_date: Optional[datetime] = None
    issued_date: Optional[datetime] = None
    rack_id: Optional[int] = None
    rack_code: Optional[str] = None
    quality_grade: Optional[str] = None
    defect_points: Optional[int] = None
    remarks: Optional[str] = None

    class Config:
        from_attributes = True


class UndyedInventoryLotGroup(BaseModel):
    lot_number: Optional[str] = None
    supplier: Optional[str] = None
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    rolls: List["UndyedInventoryRollDetail"]


class UndyedMaterialInventory(BaseModel):
    material_id: int
    material_name: str
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    lot_groups: List[UndyedInventoryLotGroup]


class UndyedClientInventoryGroup(BaseModel):
    client_id: int
    client_name: str
    total_weight: float
    total_length: Optional[float] = None
    roll_count: int
    materials: List[UndyedMaterialInventory]


# ── Roll flow analytics schemas (per day, direction, counterparty, identity) ──

class RollFlowEntryBase(BaseModel):
    # ISO day (YYYY-MM-DD); null when the roll is missing the relevant date
    date: Optional[str] = None
    direction: str  # 'ingested' | 'digested'
    # Ingested: the roll's supplier (a client or an actual supplier);
    # digested: who received the roll. Null when unknown.
    counterparty: Optional[str] = None
    client_id: int
    client_name: str
    material_id: int
    material_name: str
    total_weight: float
    total_length: float
    roll_count: int


class DyedRollFlowEntry(RollFlowEntryBase):
    client_fabric_code_id: int
    fabric_code: Optional[str] = None
    color_id: int
    color_name: str


class UndyedRollFlowEntry(RollFlowEntryBase):
    pass


# ── Account flow analytics schemas (per logical location) ────────────────────

class FlowAccount(BaseModel):
    # Null for 'external' accounts — external receivers are identified by name
    id: Optional[int] = None
    name: str
    account_type: str  # 'location' | 'client' | 'external'


class AccountFlowRoll(BaseModel):
    roll_id: int
    roll_type: str  # 'dyed' | 'undyed'
    # ISO day (YYYY-MM-DD); null when the source timestamp is missing
    date: Optional[str] = None
    receipt_kind: Optional[str] = None  # 'supplier' | 'internal' (digested only)
    receipt_id: Optional[int] = None
    fabric_code: Optional[str] = None
    client_fabric_code_id: Optional[int] = None
    client_name: str
    material_name: str
    color_name: Optional[str] = None
    weight: float
    length: Optional[float] = None


class AccountFlow(BaseModel):
    account_id: Optional[int] = None  # null for 'external' accounts
    account_name: str
    account_type: str  # 'location' | 'client' | 'external'
    ingested: List[AccountFlowRoll]
    digested: List[AccountFlowRoll]


# ── Expected Delivery schemas ────────────────────────────────────────────────

class ExpectedDeliveryItemBase(BaseModel):
    # Exactly one of client_fabric_code_id / material_id / accessory_item_id
    # must be set (enforced by DB check constraint)
    client_fabric_code_id: Optional[int] = None  # dyed fabric path
    client_id: Optional[int] = None              # undyed fabric path (with material_id)
    material_id: Optional[int] = None            # undyed fabric path
    expected_weight_kg: Optional[float] = Field(None, ge=0)
    expected_length_m: Optional[float] = Field(None, ge=0)
    # Accessory path (item 15): the item + how much, in the item's base unit
    # (on create/update it may be typed in another unit, see `uom_id` below)
    accessory_item_id: Optional[int] = None
    expected_qty: Optional[Decimal] = Field(None, gt=0, max_digits=14, decimal_places=4)
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_exactly_one_type(self) -> "ExpectedDeliveryItemBase":
        has_cfc = self.client_fabric_code_id is not None
        has_mat = self.material_id is not None
        has_acc = self.accessory_item_id is not None
        if has_cfc + has_mat + has_acc != 1:
            raise ValueError(
                "Exactly one of client_fabric_code_id (dyed), material_id (undyed) "
                "or accessory_item_id (accessory) must be set"
            )
        if has_acc:
            if self.expected_qty is None:
                raise ValueError("expected_qty is required for accessory items")
            if self.client_id is not None or self.expected_weight_kg is not None or self.expected_length_m is not None:
                raise ValueError("Accessory items take expected_qty only (no client, weight or length)")
            return self
        if self.expected_qty is not None:
            raise ValueError("expected_qty is for accessory items only")
        if has_mat and self.client_id is None:
            raise ValueError("client_id is required for undyed items (material_id set)")
        if has_cfc and self.client_id is not None:
            raise ValueError("client_id must not be set for dyed items (the fabric code already carries the client)")
        return self


class ExpectedDeliveryItemCreate(ExpectedDeliveryItemBase):
    # Accessory lines: the unit expected_qty was typed in (default: the item's
    # base unit). Converted to the base unit on save; not stored.
    uom_id: Optional[int] = None


class ExpectedDeliveryItemUpdate(BaseModel):
    # received_weight_kg / received_length_m are deliberately absent: they are
    # derived from the roll ledger (rolls.expected_delivery_item_id) and can
    # only change by linking/unlinking/editing rolls. Accessory lines have no
    # received column at all (computed from the pack ledger).
    client_fabric_code_id: Optional[int] = None
    client_id: Optional[int] = None
    material_id: Optional[int] = None
    expected_weight_kg: Optional[float] = Field(None, ge=0)
    expected_length_m: Optional[float] = Field(None, ge=0)
    accessory_item_id: Optional[int] = None
    expected_qty: Optional[Decimal] = Field(None, gt=0, max_digits=14, decimal_places=4)
    uom_id: Optional[int] = None  # unit of expected_qty, as on create
    notes: Optional[str] = None


class ExpectedDeliveryItemInDB(ExpectedDeliveryItemBase):
    id: int
    delivery_id: int
    received_weight_kg: float
    received_length_m: float
    client_fabric_code: Optional[ClientFabricCode] = None
    client: Optional[Client] = None
    material: Optional[Material] = None
    # Accessory lines (item 15): received = sum of the `receipt` ledger rows
    # on the packs linked to the line (reversals net out), base unit
    received_qty: Optional[Decimal] = None
    # Item 18: waiting | partial | complete | over (over-receipts are allowed, flagged)
    receive_state: Optional[Literal["waiting", "partial", "complete", "over"]] = None
    # Item 22: sent back to the supplier from this line's packs (base unit)
    returned_qty: Optional[Decimal] = None
    item_code: Optional[str] = None
    item_description: Optional[str] = None
    item_color: Optional[str] = None
    item_size: Optional[str] = None
    value_lines: List[AccessoryValueLine] = []
    client_refs: List[AccessoryClientRef] = []
    uom_code: Optional[str] = None
    template_id: Optional[int] = None  # set = a variant of this template
    template_code: Optional[str] = None
    template_description: Optional[str] = None

    class Config:
        from_attributes = True


class ExpectedDeliveryItem(ExpectedDeliveryItemInDB):
    pass


SupplierType = Literal["client", "logical_location"]


class ExpectedDeliveryBase(BaseModel):
    # Polymorphic supplier reference: id into core.clients or
    # wms.logical_locations depending on supplier_type. Both set or both null;
    # existence is validated in CRUD (no DB-level FK possible).
    client_supplier_id: Optional[int] = None
    supplier_type: Optional[SupplierType] = None
    warehouse_id: Optional[int] = None
    expected_date: Optional[datetime] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_supplier_pair(self) -> "ExpectedDeliveryBase":
        if (self.client_supplier_id is None) != (self.supplier_type is None):
            raise ValueError("client_supplier_id and supplier_type must both be set or both be null")
        return self


class ExpectedDeliveryCreate(ExpectedDeliveryBase):
    pass


class ExpectedDeliveryUpdate(BaseModel):
    client_supplier_id: Optional[int] = None
    supplier_type: Optional[SupplierType] = None
    warehouse_id: Optional[int] = None
    expected_date: Optional[datetime] = None
    status: Optional[str] = Field(None, pattern="^(pending|partial|received|cancelled)$")
    notes: Optional[str] = None


class ExpectedDeliveryInDB(ExpectedDeliveryBase):
    id: int
    status: str
    # Display name resolved at read time from the supplier reference
    supplier_name: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    closed_at: Optional[datetime] = None
    closed_by: Optional[int] = None
    items: List[ExpectedDeliveryItem] = []
    # Item 18, accessory deliveries only (None on fabric): lines complete
    # (or over) out of all lines; any line over expected; closed as
    # received while a line is still short
    lines_total: Optional[int] = None
    lines_complete: Optional[int] = None
    over_received: Optional[bool] = None
    closed_short: Optional[bool] = None

    class Config:
        from_attributes = True


class DeliveryLinePack(BaseModel):
    """Item 18: one pack received on a delivery line. received_qty = its
    receipt rows (0 after an undo); quantity = on hand now. Base unit."""
    id: int
    status: Literal["active", "empty"]
    received_qty: Decimal
    returned_qty: Decimal = Decimal(0)  # item 22: sent back to the supplier
    quantity: Decimal
    rack_code: Optional[str] = None
    created_at: datetime
    received_by: Optional[str] = None


class ExpectedDelivery(ExpectedDeliveryInDB):
    pass


# ── Job Order Material Request schemas ───────────────────────────────────────

MeasurementScale = Literal["KG", "M"]


class MaterialRequestFabricCode(BaseModel):
    """Fabric code with the display details the material requests page needs."""

    id: int
    fabric_code: Optional[str] = None
    material_id: int
    color_id: int
    client_id: int
    material: Optional[Material] = None
    color: Optional[Color] = None
    client: Optional[Client] = None

    class Config:
        from_attributes = True


class MaterialRequestJobOrder(BaseModel):
    id: int
    job_order_number: str
    client_id: int
    client: Optional[Client] = None
    notes: Optional[str] = None
    date_created: Optional[datetime] = None
    priority: Optional[int] = None

    class Config:
        from_attributes = True


class JobOrderMaterialRequestBase(BaseModel):
    job_order_id: int
    panel_type: str = Field(..., min_length=1, max_length=100)
    consumption: float = Field(..., ge=0)
    quantity: Optional[float] = Field(None, ge=0)
    measurement_scale: MeasurementScale = "KG"
    fabric_code_id: int


class JobOrderMaterialRequestCreate(JobOrderMaterialRequestBase):
    pass


class JobOrderMaterialRequestInDB(JobOrderMaterialRequestBase):
    id: int
    fulfilled: bool
    fabric_code: Optional[MaterialRequestFabricCode] = None
    job_order: Optional[MaterialRequestJobOrder] = None

    class Config:
        from_attributes = True


class JobOrderMaterialRequest(JobOrderMaterialRequestInDB):
    pass


class MaterialRequestForceFulfill(BaseModel):
    fulfilled: bool


# ── Material Request Fulfillment schemas ─────────────────────────────────────

class MRFNestedReceipt(BaseModel):
    """Slim receipt reference embedded in a fulfillment for display."""

    id: int
    source_warehouse_id: int
    target_logical_location_id: Optional[int] = None
    status: str
    issued_at: datetime

    class Config:
        from_attributes = True


class MaterialRequestFulfillmentBase(BaseModel):
    material_request_id: int
    internal_receipt_id: Optional[int] = None
    supplier_receipt_id: Optional[int] = None
    external_receipt_id: Optional[int] = None
    quantity_issued: Optional[float] = Field(None, ge=0)
    measurement_scale: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_at_most_one_receipt(self) -> "MaterialRequestFulfillmentBase":
        refs = [self.internal_receipt_id, self.supplier_receipt_id, self.external_receipt_id]
        if sum(r is not None for r in refs) > 1:
            raise ValueError("A fulfillment may reference at most one receipt")
        return self


class MaterialRequestFulfillmentCreate(MaterialRequestFulfillmentBase):
    pass


class MaterialRequestFulfillmentUpdate(BaseModel):
    quantity_issued: Optional[float] = Field(None, ge=0)
    measurement_scale: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None


class MaterialRequestFulfillmentInDB(MaterialRequestFulfillmentBase):
    id: int
    created_at: datetime
    internal_receipt: Optional[MRFNestedReceipt] = None

    class Config:
        from_attributes = True


class MaterialRequestFulfillment(MaterialRequestFulfillmentInDB):
    pass


# ── Accessory Analytics (item 26) ───────────────────────────────────────────
# Read-only report rows (crud/accessory_analytics.py). Quantities are in the
# item's base unit (`uom_code`).

class AccessoryReportItem(BaseModel):
    accessory_item_id: int
    item_code: str
    description: str
    color: Optional[str] = None
    size: Optional[str] = None
    template_code: Optional[str] = None
    client_id: Optional[int] = None
    client_name: Optional[str] = None
    category_name_en: Optional[str] = None
    category_name_ar: Optional[str] = None
    uom_code: str
    supplier_refs: List[AccessorySupplierRef] = []


class AccessoryReceivedBySupplier(BaseModel):
    """Received in the range from one supplier (both None = no supplier)."""
    supplier_type: Optional[str] = None
    client_supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    qty: Decimal


class AccessoryReportSupplier(BaseModel):
    """A Supplier filter choice: a supplier location or a client."""
    supplier_type: str
    client_supplier_id: int
    name: str


class AccessoryFlowEntry(AccessoryLedgerEntry):
    """A drill-down ledger row, with the supplier that delivered its pack."""
    supplier_name: Optional[str] = None


class AccessoryFlowRow(AccessoryReportItem):
    """Opening + the movements = closing. Issued, supplier returns and
    written off are shown as positive (out-going) quantities."""
    opening: Decimal
    received: Decimal
    issued: Decimal
    returned: Decimal
    supplier_returns: Decimal
    written_off: Decimal
    adjusted: Decimal
    reclassified: Decimal
    closing: Decimal
    entries: int
    received_by_supplier: List[AccessoryReceivedBySupplier] = []


class AccessoryJoIssueLine(AccessoryReportItem):
    issued: Decimal
    returned: Decimal
    net: Decimal


class AccessoryJoIssueTotal(BaseModel):
    uom_code: str
    issued: Decimal
    returned: Decimal
    net: Decimal


class AccessoryJoIssues(BaseModel):
    job_order_id: int
    job_order_number: str
    client_id: Optional[int] = None
    client_name: Optional[str] = None
    lines: List[AccessoryJoIssueLine]
    totals: List[AccessoryJoIssueTotal]


class AccessorySlowMovingRow(AccessoryReportItem):
    on_hand: Decimal
    pack_count: int
    unracked: Decimal
    racks: List[str]
    last_movement: Optional[datetime] = None
    in_stock_since: datetime
    idle_days: int
    generic: bool


class AccessoryDeliveryReportRow(AccessoryReportItem):
    delivery_id: int
    delivery_status: str
    expected_date: Optional[datetime] = None
    supplier_name: Optional[str] = None
    expected_qty: Decimal
    received_qty: Decimal
    difference: Decimal
    state: str


# ── Returnable tools (item 33): rules in domains/accessories/tools.py ───────

class ReturnableAddIn(BaseModel):
    """Add tools. An individual item (one label per piece): `count` pieces,
    optional `serial_nos` (one per piece, in order; blank = none). A tracked
    pack item: `qty` = how many in the new pack. Quantities are whole pieces
    in the item's base unit. The acting user is the logged-in one."""
    warehouse_id: int
    accessory_item_id: int
    count: Optional[int] = Field(None, ge=1, le=500)
    qty: Optional[Decimal] = Field(None, gt=0)
    serial_nos: List[Optional[str]] = Field(default_factory=list, max_length=500)
    rack_id: Optional[int] = None
    supplier_type: Optional[Literal["client", "logical_location"]] = None
    client_supplier_id: Optional[int] = None
    remarks: Optional[str] = Field(None, max_length=500)

    _blank_remarks = field_validator("remarks", mode="before")(_blank_to_none)

    @field_validator("serial_nos")
    @classmethod
    def _serial_length(cls, v):
        if any(s is not None and len(s.strip()) > 100 for s in v):
            raise ValueError("A serial number is at most 100 characters")
        return v


class ReturnableTopUpIn(BaseModel):
    """More identical tools into an existing tracked pack."""
    qty: Decimal = Field(..., gt=0)


class ReturnableHeld(BaseModel):
    """How much of a tool one sewing line holds, and since when (item 34)."""
    phase_id: int
    phase_name: str
    qty: Decimal
    since: datetime


class ReturnableUnit(BaseModel):
    """One tool (a piece or a tracked pack) with its numbers: owned = added −
    retired, out = on sewing lines, in_stock = owned − out. `held_by` = which
    lines hold it (item 34)."""
    id: int
    barcode: str
    accessory_item_id: int
    item_code: str
    item_description: str
    item_color: Optional[str] = None
    item_size: Optional[str] = None
    uom_code: str
    is_individual: bool
    warehouse_id: int
    rack_id: Optional[int] = None
    rack_code: Optional[str] = None
    supplier_type: Optional[str] = None
    client_supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    serial_no: Optional[str] = None
    remarks: Optional[str] = None
    created_by: int
    created_at: datetime
    owned: Decimal
    in_stock: Decimal
    out: Decimal
    retired: Decimal
    held_by: List[ReturnableHeld] = []


class ReturnableAddedRow(BaseModel):
    """One saved movement and the tool after it (Add, check-out, check-in);
    Undo takes `movement_id`."""
    movement_id: int
    unit: ReturnableUnit


class ReturnableSummaryRow(BaseModel):
    """Returnable Tools page: one row per tool item in the warehouse."""
    accessory_item_id: int
    item_code: str
    item_description: str
    item_color: Optional[str] = None
    item_size: Optional[str] = None
    uom_code: str
    is_individual: bool
    labels: int
    owned: Decimal
    in_stock: Decimal
    out: Decimal
    retired: Decimal


# ── Returnable tools, part 2 (item 34): lines, check-out / in, retire ───────

class ProductionLine(BaseModel):
    """A sewing line tools can go to (`core.production_phases`, type sewing)."""
    phase_id: int
    phase_name: str

    class Config:
        from_attributes = True


class ReturnableCheckOutIn(BaseModel):
    """A sewing line takes a tool: a piece whole (`qty` ignored / 1), a
    tracked pack `qty` of it. `note` = machine no."""
    unit_id: int
    phase_id: int
    qty: Optional[Decimal] = Field(None, gt=0)
    note: Optional[str] = Field(None, max_length=200)


class ReturnableCheckInIn(BaseModel):
    """Tools back. A piece: no line needed (it's known). A pack: the line and
    `qty` (≤ what that line holds). `rack_id` = put it on that rack."""
    unit_id: int
    phase_id: Optional[int] = None
    qty: Optional[Decimal] = Field(None, gt=0)
    rack_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=200)


class ReturnableRetireIn(BaseModel):
    """Admin: take tools off the books. `lost_on_phase_id` = lost on that
    line (≤ what it holds); none = from stock (≤ in). Reason required."""
    reason: str = Field(..., min_length=1, max_length=500)
    qty: Optional[Decimal] = Field(None, gt=0)
    lost_on_phase_id: Optional[int] = None


class ReturnableMovementRow(BaseModel):
    """One movement of a tool (history, Lost & retired). `lost` = retired
    on a line; `phase_name` = the line it went to / came from / was lost on."""
    id: int
    unit_id: int
    barcode: str
    movement_type: str
    qty: Decimal
    phase_id: Optional[int] = None
    phase_name: Optional[str] = None
    lost: bool = False
    note: Optional[str] = None
    reason: Optional[str] = None
    created_by: int
    created_by_name: Optional[str] = None
    created_at: datetime


class ReturnableRetiredRow(ReturnableMovementRow):
    item_code: str
    item_description: str
    uom_code: str
    serial_no: Optional[str] = None


class ReturnableLineTool(BaseModel):
    unit_id: int
    barcode: str
    item_code: str
    item_description: str
    uom_code: str
    is_individual: bool
    serial_no: Optional[str] = None
    qty: Decimal
    since: datetime


class ReturnableLineHoldings(BaseModel):
    """By line: what one sewing line holds now, oldest first."""
    phase_id: int
    phase_name: str
    tools: List[ReturnableLineTool]


class ReturnableOverdueRow(ReturnableLineTool):
    phase_id: int
    phase_name: str
    days_out: int


# ── Assign to Rack (item 31) ────────────────────────────────────────────────

class RackAssignmentIn(BaseModel):
    """One scan on the Assign to Rack page: put `barcode` on `rack_id`, or
    take it off its rack (`rack_id: null`, used by Undo)."""
    warehouse_id: int
    rack_id: Optional[int] = None
    barcode: str = Field(..., min_length=1, max_length=50)


class RackPlaced(BaseModel):
    """A roll, pack or tool as the page shows it."""
    kind: str  # dyed_roll | undyed_roll | pack | tool
    id: int
    barcode: str
    label: str
    detail: Optional[str] = None
    rack_id: Optional[int] = None
    rack_code: Optional[str] = None


class RackAssignmentOut(RackPlaced):
    previous_rack_id: Optional[int] = None
    previous_rack_code: Optional[str] = None


class RackUnracked(BaseModel):
    total: int
    rows: List[RackPlaced]


# ── Needle exchanges (item 29) ──────────────────────────────────────────────

class NeedleExchangeIn(BaseModel):
    """One exchange. `whole_pack` = everything left in the pack (`qty_issued`
    ignored). Returned counts: a replacement's add up to the needles issued,
    a machine set-up's are all 0. issued_by comes from the login."""
    warehouse_id: int
    phase_id: int
    exchange_type: Literal["replacement", "machine_setup"] = "replacement"
    received_by: str = Field(..., min_length=1, max_length=50)
    pack_id: int
    whole_pack: bool = False
    qty_issued: Optional[int] = Field(None, ge=1)
    returned_whole: int = Field(0, ge=0)
    returned_broken_complete: int = Field(0, ge=0)
    returned_broken_missing: int = Field(0, ge=0)
    note: Optional[str] = Field(None, max_length=200)


class NeedleExchange(BaseModel):
    id: int
    warehouse_id: int
    phase_id: int
    phase_name: Optional[str] = None
    exchange_type: str
    received_by: str
    pack_id: int
    accessory_item_id: int
    item_code: Optional[str] = None
    item_description: Optional[str] = None
    qty_issued: int
    whole_pack: bool
    returned_whole: int
    returned_broken_complete: int
    returned_broken_missing: int
    fragments_missing: bool
    note: Optional[str] = None
    issued_by: int
    issued_by_name: Optional[str] = None
    issued_at: datetime
    posting_id: Optional[int] = None
    is_reversed: bool = False

    class Config:
        from_attributes = True


class NeedleStock(BaseModel):
    """One needle item with stock in a warehouse (item 30)."""
    accessory_item_id: int
    item_code: str
    item_description: Optional[str] = None
    on_hand: Decimal
    packs: int


# ── Stock counts (item 36) ──────────────────────────────────────────────────

class StockCountVariable(BaseModel):
    """One variable value of a template, e.g. PO number = 45127."""
    template_id: int
    field_key: str = Field(..., min_length=1, max_length=40)
    value: str = Field(..., min_length=1, max_length=200)


class StockCountFilters(BaseModel):
    """What to count (empty = everything). Different filters must all match;
    choices inside one are alternatives. A rack count uses `rack_ids` only."""
    rack_ids: List[int] = Field(default_factory=list, max_length=500)
    category_ids: List[int] = Field(default_factory=list, max_length=200)
    client_ids: List[int] = Field(default_factory=list, max_length=200)
    generic: bool = False  # also items with no client
    item_ids: List[int] = Field(default_factory=list, max_length=500)  # items or templates (= all variants)
    sizes: List[str] = Field(default_factory=list, max_length=200)
    colors: List[str] = Field(default_factory=list, max_length=200)
    variables: List[StockCountVariable] = Field(default_factory=list, max_length=100)


class StockCountIn(BaseModel):
    """Start one count, or one per rack / category / client (`split_by`).
    sample = the share of matching packs (100 = full count); rack = every
    pack on the chosen racks."""
    warehouse_id: int
    mode: Literal["sample", "rack"] = "sample"
    sample_pct: Decimal = Field(Decimal(10), gt=0, le=100)
    threshold_pct: Decimal = Field(Decimal(2), ge=0, le=100)
    filters: StockCountFilters = Field(default_factory=StockCountFilters)
    split_by: Literal["none", "rack", "category", "client"] = "none"
    default_checker: Optional[str] = Field(None, max_length=50)
    note: Optional[str] = Field(None, max_length=500)


class StockCountCheckerIn(BaseModel):
    default_checker: Optional[str] = Field(None, max_length=50)


class StockCountCancelIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=300)


class StockCountRecordIn(BaseModel):
    """What was counted, in the item's base unit (0 = not there). The weight
    is kept for the record when the item is counted by weight."""
    counted_qty: Decimal = Field(..., ge=0, max_digits=14, decimal_places=4)
    checker: str = Field(..., min_length=1, max_length=50)
    counted_weight_kg: Optional[Decimal] = Field(None, gt=0, max_digits=10, decimal_places=3)
    found_rack_id: Optional[int] = None  # rack count: the rack it was found on (scanned first)
    # Re-rack as it's saved (needs assign_racks): rack count = the scanned rack; sample count = any rack here.
    move_to_rack_id: Optional[int] = None


class StockCountFoundIn(StockCountRecordIn):
    """Rack count: a pack found on the rack that wasn't listed."""
    pack_id: int


class StockCountSummary(BaseModel):
    """Progress for everyone; the result fields only for people who see
    results (None for counters: blind count)."""
    total: int
    counted: int
    off: Optional[int] = None
    off_pct: Optional[Decimal] = None
    needs_recount: Optional[bool] = None
    to_fix: Optional[int] = None
    wrong_rack: Optional[int] = None
    unplanned: Optional[int] = None


class StockCountOut(BaseModel):
    id: int
    warehouse_id: int
    sample_pct: Decimal
    threshold_pct: Decimal
    scope: Optional[str] = None
    status: str
    note: Optional[str] = None
    mode: str = "sample"
    filters: Optional[dict] = None
    default_checker: Optional[str] = None
    cancel_reason: Optional[str] = None
    created_by: int
    created_by_name: Optional[str] = None
    created_at: datetime
    closed_by: Optional[int] = None
    closed_by_name: Optional[str] = None
    closed_at: Optional[datetime] = None
    summary: StockCountSummary


class StockCountLineOut(BaseModel):
    """One pack of a count. `system_qty`, `difference`, `off` and the fix are
    only sent to people who see results (blind count for counters). A pack
    scanned in a rack count that isn't listed comes back unsaved (no id)."""
    id: Optional[int] = None
    count_id: Optional[int] = None
    unplanned: bool = False
    found_rack_id: Optional[int] = None
    found_rack_code: Optional[str] = None
    pack_id: Optional[int] = None
    accessory_item_id: Optional[int] = None
    item_code: Optional[str] = None
    item_description: Optional[str] = None
    uom_code: Optional[str] = None
    whole_units: bool = True
    weighs: bool = False
    rack_id: Optional[int] = None
    rack_code: Optional[str] = None
    counted_qty: Optional[Decimal] = None
    counted_weight_kg: Optional[Decimal] = None
    counted_by_name: Optional[str] = None
    checker: Optional[str] = None
    counted_at: Optional[datetime] = None
    system_qty: Optional[Decimal] = None
    difference: Optional[Decimal] = None
    off: Optional[bool] = None
    adjustment_posting_id: Optional[int] = None
    fix_reversed: Optional[bool] = None
    wrong_rack: Optional[bool] = None
    pack_move_id: Optional[int] = None
    needs_fix: Optional[bool] = None
    moved_during_count: bool = False
    moved_from_rack_code: Optional[str] = None  # where it was before a move during the count
    moved_now: bool = False  # this save put it on the rack
    moved_from_none: bool = False  # ... and it was on no rack before


class StockCountRackOut(BaseModel):
    id: int
    rack_code: str


class StockCountOptions(BaseModel):
    """What the New count filters can offer: one row per item with stock here
    (category, client, size, color, template, variable values, racks), the
    templates among them and the clients. The page narrows the filters."""
    items: List[dict]
    templates: List[dict]
    clients: List[dict]


class StockCountDetail(StockCountOut):
    lines: List[StockCountLineOut]
    can_see_results: bool


class StockCountFixAllOut(BaseModel):
    fixed: int


class StockCountStartOut(BaseModel):
    counts: List[StockCountOut]
    skipped: int  # packs left out: already in an open count


# ── RMG data: UPCs, pack ratios, client settings (RMG item 5) ───────────────
# "style" = a row of core.models.

VerificationMethod = Literal["piece_scan", "size_count", "carton_total"]


class RmgOption(BaseModel):
    id: int
    name: str


class RmgClientSettings(RmgOption):
    verification_method: Optional[VerificationMethod] = None


class RmgClientSettingsIn(BaseModel):
    verification_method: Optional[VerificationMethod]  # null = not set


class RmgLists(BaseModel):
    """What the pickers offer. Sizes come in garment order."""
    styles: List[RmgOption]
    colors: List[RmgOption]
    sizes: List[RmgOption]


class SkuUpcIn(BaseModel):
    client_id: int
    style_id: int
    color_id: int
    size_id: int
    upc: str = Field(..., max_length=50)


class SkuUpcUpdate(BaseModel):
    """Correct a typing mistake. The client can't change."""
    style_id: int
    color_id: int
    size_id: int
    upc: str = Field(..., max_length=50)


class SkuUpcOut(BaseModel):
    id: int
    client_id: int
    client_name: str
    style_id: int
    style_name: str
    color_id: int
    color_name: str
    size_id: int
    size_name: str
    upc: str
    active: bool
    check_digit_ok: bool


class SkuUpcPage(BaseModel):
    items: List[SkuUpcOut]
    total: int


class PackRatioLineIn(BaseModel):
    color_id: Optional[int] = None  # null on every line = one color, any color
    size_id: int
    qty: int = Field(..., gt=0, le=10000)


class PackRatioUpdate(BaseModel):
    ratio_code: str = Field(..., max_length=50)
    active: bool = True
    lines: List[PackRatioLineIn] = Field(..., max_length=500)


class PackRatioIn(PackRatioUpdate):
    client_id: int
    style_id: int


class PackRatioLineOut(PackRatioLineIn):
    color_name: Optional[str] = None
    size_name: str


class PackRatioOut(BaseModel):
    id: int
    client_id: int
    client_name: str
    style_id: int
    style_name: str
    ratio_code: str
    active: bool
    pieces_per_set: int
    lines: List[PackRatioLineOut]


class UpcImportRow(BaseModel):
    """One row as read from the sheet."""
    row: int
    style: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    upc: Optional[str] = None


class UpcImportIn(BaseModel):
    """The rows read from the sheet, plus the names the user matched by hand:
    `{"color": {"NAVY": 12}}`. Checked from scratch every time."""
    client_id: int
    rows: List[UpcImportRow] = Field(..., min_length=1, max_length=2000)
    matches: Dict[Literal["style", "color", "size"], Dict[str, int]] = {}


class UpcImportMessage(BaseModel):
    """`row` = the other row (repeated); `value` = the unknown name, or the UPC
    that will be replaced (replaces)."""
    code: Literal["required", "unknown", "bad_upc", "upc_taken", "repeated",
                  "zero_restored", "check_digit", "replaces"]
    field: Optional[Literal["style", "color", "size", "upc"]] = None
    value: Optional[str] = None
    row: Optional[int] = None


class UpcImportCheckedRow(UpcImportRow):
    errors: List[UpcImportMessage]  # any error blocks the whole import
    warnings: List[UpcImportMessage]


class UpcImportResult(BaseModel):
    rows: List[UpcImportCheckedRow]
    ok_count: int
    error_count: int


class UpcImportDone(BaseModel):
    imported: int
