from decimal import Decimal

from sqlalchemy import (
    Column,
    Integer,
    BigInteger,
    String,
    ForeignKey,
    ForeignKeyConstraint,
    Boolean,
    DateTime,
    TIMESTAMP,
    Text,
    UniqueConstraint,
    CheckConstraint,
    Index,
    Table,
    exists,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import NUMERIC, ENUM, JSONB
from sqlalchemy.orm import column_property, relationship, synonym
from sqlalchemy.sql import func
from sqlalchemy.ext.declarative import declarative_base
from typing import TYPE_CHECKING
import enum

Base = declarative_base()

_CASCADE_DELETE = "all, delete-orphan"
_ON_DELETE_SET_NULL = "SET NULL"
_ON_DELETE_CASCADE = "CASCADE"
_ON_DELETE_RESTRICT = "RESTRICT"

# Frequently referenced FK targets
_FK_CLIENTS       = "core.clients.client_id"
_FK_COLORS        = "core.colors.color_id"
_FK_USERS         = "core.users.id"
_FK_WAREHOUSES    = "wms.warehouses.id"
_FK_RACKS         = "wms.warehouse_racks.id"
_FK_LOG_LOCATIONS    = "wms.logical_locations.id"
_FK_CLIENT_FABRIC_CODES = "core.client_fabric_codes.id"
_FK_SUPPLIER_RECEIPTS  = "wms.supplier_receipts.id"
_FK_INTERNAL_RECEIPTS = "wms.internal_receipts.id"
_FK_EXTERNAL_RECEIPTS = "wms.external_receipts.id"

_CK_ONE_RECEIPT = (
    "CASE WHEN supplier_receipt_id IS NOT NULL THEN 1 ELSE 0 END + "
    "CASE WHEN internal_receipt_id IS NOT NULL THEN 1 ELSE 0 END + "
    "CASE WHEN external_receipt_id IS NOT NULL THEN 1 ELSE 0 END = 1"
)

# Create PostgreSQL ENUM types with explicit schema
warehouse_type_enum = ENUM('Fabric', 'RMG', 'Accessory', name='warehouse_type', schema='wms', create_type=False)
logical_location_type_enum = ENUM(
    'supplier', 'internal', 'production_line', name='logical_location_type', schema='wms', create_type=False
)

class WarehouseType(str, enum.Enum):
    FABRIC = "Fabric"
    RMG = "RMG"
    ACCESSORY = "Accessory"

class LogicalLocationType(str, enum.Enum):
    SUPPLIER = "supplier"
    INTERNAL = "internal"
    # Cutting, sewing lines, packing: where issued accessories (and needles) go.
    PRODUCTION_LINE = "production_line"

# Note: System model removed

# Core schema models — column names match live DB (CPC_INTEGRATED_SYSTEM): PKs are client_id, color_id, etc.
class Client(Base):
    __tablename__ = "clients"
    __table_args__ = {'schema': 'core'}

    client_id = Column(Integer, primary_key=True, index=True)
    client_name = Column(String(100), unique=True, nullable=False)
    # Short prefix (UR, CO...) used in fabric and accessory item codes.
    client_code = Column(String(32), nullable=False)
    # RMG item 5: how this client's cartons are checked: uid_only | uid_upc_qty |
    # every_piece. Used when the PLM gave the carton no rule (`domains/rmg/cartons.py`).
    verification_method = Column(String(20), nullable=True)

    id = synonym("client_id")
    name = synonym("client_name")

    boxes = relationship("Box", back_populates="client")
    undyed_fabric_rolls = relationship("UndyedFabricRoll", back_populates="client")

    def __repr__(self):
        return f"<Client {self.client_name}>"


class Model(Base):
    __tablename__ = "models"
    __table_args__ = {'schema': 'core'}

    model_id = Column(Integer, primary_key=True, index=True)
    model_name = Column(String(100), unique=True, nullable=False)

    id = synonym("model_id")
    name = synonym("model_name")

    box_contents = relationship("BoxContent", back_populates="model")

    def __repr__(self):
        return f"<Model {self.model_name}>"


class Color(Base):
    __tablename__ = "colors"
    __table_args__ = {'schema': 'core'}

    color_id = Column(Integer, primary_key=True, index=True)
    color_name = Column(String(100), unique=True, nullable=False)

    id = synonym("color_id")
    name = synonym("color_name")

    box_contents = relationship("BoxContent", back_populates="color")

    def __repr__(self):
        return f"<Color {self.color_name}>"


class Size(Base):
    __tablename__ = "sizes"
    __table_args__ = {'schema': 'core'}

    size_id = Column(Integer, primary_key=True, index=True)
    size_value = Column(String(100), unique=True, nullable=False)

    id = synonym("size_id")
    value = synonym("size_value")

    box_contents = relationship("BoxContent", back_populates="size")

    def __repr__(self):
        return f"<Size {self.size_value}>"


class SkuUpc(Base):
    """A buyer's UPC for one style + color + size (RMG item 5). Only one is
    `active` per item; the replaced ones stay, so pieces already in the
    warehouse are still recognized (they can't be received any more).
    `gtin` = `upc` padded to 14 digits, unique per client, old ones included."""
    __tablename__ = "sku_upcs"
    __table_args__ = (
        CheckConstraint("upc ~ '^[0-9]{8,14}$'", name="ck_sku_upcs_upc"),
        CheckConstraint("gtin = lpad(upc, 14, '0')", name="ck_sku_upcs_gtin"),
        Index("uq_sku_upcs_client_gtin", "client_id", "gtin", unique=True),
        Index(
            "uq_sku_upcs_active_sku", "client_id", "model_id", "color_id", "size_id",
            unique=True, postgresql_where=text("active"),
        ),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    client_id = Column(
        Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    model_id = Column(Integer, ForeignKey("core.models.model_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    color_id = Column(Integer, ForeignKey(_FK_COLORS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    size_id = Column(Integer, ForeignKey("core.sizes.size_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    upc = Column(String(14), nullable=False)
    gtin = Column(String(14), nullable=False)
    active = Column(Boolean, nullable=False, server_default="true")
    # NULL = written by another system (the PLM, later).
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<SkuUpc {self.upc} active={self.active}>"


class PackRatio(Base):
    """What one pack (set) of a style holds, e.g. 1 S, 2 M, 2 L (RMG item 5).
    A carton holds a number of packs; that number is on the carton (item 6).
    Pieces per set = the sum of the lines, never stored."""
    __tablename__ = "pack_ratios"
    __table_args__ = (
        CheckConstraint("btrim(ratio_code) <> ''", name="ck_pack_ratios_code"),
        Index("uq_pack_ratios_code", "client_id", "model_id", "ratio_code", unique=True),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    client_id = Column(
        Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    model_id = Column(Integer, ForeignKey("core.models.model_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    ratio_code = Column(String(50), nullable=False)
    active = Column(Boolean, nullable=False, server_default="true")
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    lines = relationship("PackRatioLine", cascade=_CASCADE_DELETE, passive_deletes=True, lazy="selectin")
    client = relationship("Client")
    model = relationship("Model")

    def __repr__(self):
        return f"<PackRatio {self.ratio_code}>"


class PackRatioLine(Base):
    """Pieces of one size (and color) in a pack. `color_id` NULL on every line
    = the pack is one color, any color of the style."""
    __tablename__ = "pack_ratio_lines"
    __table_args__ = (
        CheckConstraint("qty > 0", name="ck_pack_ratio_lines_qty"),
        Index(
            "uq_pack_ratio_lines_color_size", "pack_ratio_id", "color_id", "size_id",
            unique=True, postgresql_nulls_not_distinct=True,
        ),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    pack_ratio_id = Column(
        BigInteger, ForeignKey("core.pack_ratios.id", ondelete=_ON_DELETE_CASCADE), nullable=False
    )
    color_id = Column(Integer, ForeignKey(_FK_COLORS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    size_id = Column(Integer, ForeignKey("core.sizes.size_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    qty = Column(Integer, nullable=False)

    color = relationship("Color", lazy="selectin")
    size = relationship("Size", lazy="selectin")


class JobOrder(Base):
    __tablename__ = "job_orders"
    __table_args__ = {'schema': 'core'}

    job_order_id = Column(Integer, primary_key=True, index=True)
    model_id = Column(Integer, ForeignKey("core.models.model_id"), nullable=False)
    job_order_number = Column(String(100), nullable=False)
    client_id = Column(Integer, ForeignKey(_FK_CLIENTS), nullable=True)
    image_url = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    print_config = Column(JSONB, nullable=True)
    date_created = Column(TIMESTAMP, nullable=False, server_default=func.now())
    priority = Column(Integer, nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)

    id = synonym("job_order_id")
    order_number = synonym("job_order_number")

    client = relationship("Client", foreign_keys=[client_id])
    model = relationship("Model", foreign_keys=[model_id])
    job_order_items = relationship("JobOrderItem", back_populates="job_order")
    material_requests = relationship("JobOrderMaterialRequest", back_populates="job_order")

    def __repr__(self):
        return f"<JobOrder {self.job_order_number}>"


class JobOrderItem(Base):
    __tablename__ = "job_order_items"
    __table_args__ = {'schema': 'core'}

    item_id = Column(Integer, primary_key=True, index=True)
    job_order_id = Column(Integer, ForeignKey("core.job_orders.job_order_id"), nullable=False)
    color_id = Column(Integer, ForeignKey(_FK_COLORS), nullable=False)
    size_id = Column(Integer, ForeignKey("core.sizes.size_id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    weight = Column(NUMERIC(10, 2), nullable=True)
    notes = Column(Text, nullable=True)

    id = synonym("item_id")

    job_order = relationship("JobOrder", back_populates="job_order_items", foreign_keys=[job_order_id])
    color = relationship("Color", foreign_keys=[color_id])
    size = relationship("Size", foreign_keys=[size_id])

    def __repr__(self):
        return f"<JobOrderItem {self.item_id} for job order {self.job_order_id}>"


class Material(Base):
    __tablename__ = "materials"
    __table_args__ = {"schema": "core"}

    material_id = Column(Integer, primary_key=True, index=True)
    material_name = Column(String(100), unique=True, nullable=False)

    id = synonym("material_id")
    name = synonym("material_name")

    client_fabric_codes = relationship("ClientFabricCode", back_populates="material")
    undyed_fabric_rolls = relationship("UndyedFabricRoll", back_populates="material")

    def __repr__(self):
        return f"<Material {self.material_name}>"


class ClientFabricCode(Base):
    __tablename__ = "client_fabric_codes"
    __table_args__ = {"schema": "core"}

    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    color_id = Column(Integer, ForeignKey(_FK_COLORS, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    material_id = Column(Integer, ForeignKey("core.materials.material_id", onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    fabric_code = Column(String(100), nullable=True)

    client = relationship("Client", foreign_keys=[client_id])
    color = relationship("Color", foreign_keys=[color_id])
    material = relationship("Material", back_populates="client_fabric_codes", foreign_keys=[material_id])
    lots = relationship("Lot", back_populates="client_fabric_code")
    dyed_fabric_rolls = relationship("DyedFabricRoll", back_populates="client_fabric_code")

    def __repr__(self):
        return f"<ClientFabricCode {self.fabric_code} client={self.client_id}>"


# Accessory item master: units, unit conversions, trim categories (item 7).
# Stock is always kept in an item's base unit; conversions are only used where
# people type or read quantities (receiving, issuing).
# New tables use bigint ids and timestamptz (cpc-db lint rules, 2026-11-10).
_FK_UOMS = "core.uoms.id"


class Uom(Base):
    __tablename__ = "uoms"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9]{1,10}$'", name="ck_uoms_code"),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    code = Column(String(10), unique=True, nullable=False)
    name_en = Column(String(50), nullable=False)
    name_ar = Column(String(50), nullable=False)  # printed on pack labels
    allows_decimals = Column(Boolean, nullable=False, server_default="false")
    active = Column(Boolean, nullable=False, server_default="true")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    def __repr__(self):
        return f"<Uom {self.code}>"


class UomConversion(Base):
    """1 `from_uom` = `factor` × `to_uom` (e.g. 1 DOZ = 12 PCS). Stored one way;
    the other direction is 1 / factor. `accessory_item_id` NULL = a global
    conversion; set = that item only (1 CONE = 5000 M for one thread), which
    wins over a global pair."""
    __tablename__ = "uom_conversions"
    __table_args__ = (
        Index(
            "uq_uom_conversions_global_pair", "from_uom_id", "to_uom_id",
            unique=True, postgresql_where=text("accessory_item_id IS NULL"),
        ),
        Index(
            "uq_uom_conversions_item_pair", "accessory_item_id", "from_uom_id", "to_uom_id",
            unique=True, postgresql_where=text("accessory_item_id IS NOT NULL"),
        ),
        CheckConstraint("factor > 0", name="ck_uom_conversions_factor"),
        CheckConstraint("from_uom_id <> to_uom_id", name="ck_uom_conversions_distinct"),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    from_uom_id = Column(BigInteger, ForeignKey(_FK_UOMS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    to_uom_id = Column(BigInteger, ForeignKey(_FK_UOMS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    factor = Column(NUMERIC(14, 6), nullable=False)
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    from_uom = relationship("Uom", foreign_keys=[from_uom_id])
    to_uom = relationship("Uom", foreign_keys=[to_uom_id])

    def __repr__(self):
        return f"<UomConversion {self.from_uom_id}->{self.to_uom_id} x{self.factor}>"


class AccessoryCategory(Base):
    """Trim type (BTN, ZIP, LBL...). The code goes into item codes
    (`UA-ELS-0007`), so it never changes once created. Default UOM and
    client-specific flag only pre-fill the item form.

    `tracked` (item 33) = a returnable-tools category (folders, presser feet):
    its items are never trims, they live in `wms.returnable_units` and go in
    and out. `individual` = one barcode per piece (off = a tracked pack with a
    quantity); it needs `tracked`."""
    __tablename__ = "accessory_categories"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z]{2,5}$'", name="ck_accessory_categories_code"),
        CheckConstraint("NOT individual OR tracked", name="ck_accessory_categories_individual_tracked"),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    code = Column(String(5), unique=True, nullable=False)
    name_en = Column(String(100), nullable=False)
    name_ar = Column(String(100), nullable=False)
    default_uom_id = Column(BigInteger, ForeignKey(_FK_UOMS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    default_client_specific = Column(Boolean, nullable=False, server_default="false")
    tracked = Column(Boolean, nullable=False, server_default="false")
    individual = Column(Boolean, nullable=False, server_default="false")
    # Item 32: new items of this category start with "count by weight" on
    # (only pre-fills the item form; PKG is seeded on).
    default_count_by_weight = Column(Boolean, nullable=False, server_default="false")
    active = Column(Boolean, nullable=False, server_default="true")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    default_uom = relationship("Uom", foreign_keys=[default_uom_id])

    def __repr__(self):
        return f"<AccessoryCategory {self.code}>"


class AccessoryItem(Base):
    """One accessory/trim we stock (item 8). `code` = [client code | GEN]-[category]-[number],
    e.g. `UR-ELS-0007`, generated on create (`domains/accessories/item_codes.py`)
    and never changed or reused. Category and client are part of the code, so
    they're fixed after creation: a wrong one = switch the item off, make a new
    one. Items are switched off (`active`), never deleted."""
    __tablename__ = "accessory_items"
    __table_args__ = (
        CheckConstraint("btrim(description) <> ''", name="ck_accessory_items_description"),
        # Item 10: a variant has all three, any other item none of them.
        CheckConstraint(
            "((parent_template_id IS NULL) = (variant_key IS NULL)) "
            "AND ((parent_template_id IS NULL) = (variable_values IS NULL))",
            name="ck_accessory_items_variant",
        ),
        # Item 23: a merged duplicate is switched off for good.
        CheckConstraint(
            "merged_into_id IS NULL OR (merged_into_id <> id AND NOT active)", name="ck_accessory_items_merged"
        ),
        # Item 32: NULL = the default (3%).
        CheckConstraint(
            "weight_tolerance_pct IS NULL OR (weight_tolerance_pct > 0 AND weight_tolerance_pct <= 100)",
            name="ck_accessory_items_weight_tolerance",
        ),
        # Item 39: NULL = no minimum.
        CheckConstraint("min_stock IS NULL OR min_stock > 0", name="ck_accessory_items_min_stock"),
        Index("ix_accessory_items_parent_template", "parent_template_id"),
        Index("ix_accessory_items_merged_into", "merged_into_id"),
        Index(
            "uq_accessory_items_variant", "parent_template_id", "variant_key",
            unique=True, postgresql_where=text("parent_template_id IS NOT NULL"),
        ),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    code = Column(String(30), nullable=False, unique=True)
    category_id = Column(
        BigInteger, ForeignKey("core.accessory_categories.id", ondelete=_ON_DELETE_RESTRICT),
        nullable=False, index=True,
    )
    # NULL = generic (any client may use it).
    client_id = Column(
        Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete=_ON_DELETE_RESTRICT),
        nullable=True, index=True,
    )
    description = Column(String(255), nullable=False)
    color = Column(String(100), nullable=True)
    size = Column(String(50), nullable=True)
    base_uom_id = Column(BigInteger, ForeignKey(_FK_UOMS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    active = Column(Boolean, nullable=False, server_default="true")
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=True)
    # Item 10 (templates + variants). An item with variable lines (`fields`) is
    # a template: never stocked. A variant points at its template and holds one
    # combination of values, e.g. {"price": "34.99", "po_number": "45127"}.
    # `variant_key` = color + size + values in comparison form
    # (`domains/accessories/variants.py`), unique per template.
    parent_template_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    variable_values = Column(JSONB, nullable=True)
    variant_key = Column(String(1000), nullable=True)
    # Item 23: this item was a duplicate, merged into that one (stock,
    # references and open delivery lines moved there; `domains/accessories/item_merge.py`).
    merged_into_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    # Item 32: counted by weight (weight -> pieces through a reference sample,
    # `domains/accessories/weighing.py`). Stock stays in the base unit. A
    # variant follows its template's switch and tolerance (see `weighs`).
    count_by_weight = Column(Boolean, nullable=False, server_default="false")
    weight_tolerance_pct = Column(NUMERIC(5, 2), nullable=True)
    # Item 39: minimum stock in the base unit (plain items and variants only,
    # never a template; `domains/accessories/stock_levels.py`). NULL = none.
    min_stock = Column(NUMERIC(14, 4), nullable=True)

    category = relationship("AccessoryCategory", foreign_keys=[category_id])
    client = relationship("Client", foreign_keys=[client_id])
    base_uom = relationship("Uom", foreign_keys=[base_uom_id])
    refs = relationship(
        "AccessoryItemRef", back_populates="item", order_by="AccessoryItemRef.id", lazy="selectin"
    )
    fields = relationship(
        "AccessoryItemField", back_populates="item",
        order_by="[AccessoryItemField.print_order, AccessoryItemField.id]", lazy="selectin",
    )
    parent_template = relationship(
        "AccessoryItem", remote_side=[id], foreign_keys=[parent_template_id], lazy="selectin"
    )
    merged_into = relationship("AccessoryItem", remote_side=[id], foreign_keys=[merged_into_id])

    @property
    def merged_into_code(self):
        return self.merged_into.code if self.merged_into_id is not None else None

    @property
    def is_template(self) -> bool:
        """A base item: has variable lines (a ticket template) or variants (e.g.
        one client button code in black, olive, white; item 11). Never stocked."""
        return bool(self.fields) or bool(self.has_variants)

    @property
    def is_tool(self) -> bool:
        """A returnable tool (item 33): its category is `tracked`. Never a trim."""
        return bool(self.category is not None and self.category.tracked)

    @property
    def is_individual_tool(self) -> bool:
        """A tool counted piece by piece (one label each) rather than in packs."""
        return bool(self.is_tool and self.category.individual)

    @property
    def template_code(self):
        return self.parent_template.code if self.parent_template is not None else None

    @property
    def weighs(self) -> bool:
        """Item 32: counted by weight (a variant: its template's switch)."""
        owner = self.parent_template if self.parent_template is not None else self
        return bool(owner.count_by_weight)

    @property
    def tolerance_pct(self):
        """Item 32: the tolerance that applies (a variant: its template's; None = default)."""
        owner = self.parent_template if self.parent_template is not None else self
        return owner.weight_tolerance_pct

    @property
    def client_refs(self):
        """Clients' own codes for this item, for display next to our code. A
        variant usually has none of its own and shows its template's."""
        refs = [r for r in self.refs if r.client_id is not None]
        if not refs and self.parent_template is not None:
            refs = [r for r in self.parent_template.refs if r.client_id is not None]
        return [
            {
                "client_id": r.client_id,
                "client_code": r.client.client_code if r.client is not None else None,
                "client_name": r.client.client_name if r.client is not None else None,
                "ref_code": r.ref_code,
            }
            for r in refs
        ]

    @property
    def supplier_refs(self):
        """Suppliers' codes for this item (e.g. "YKK · 5-ZIP-BLK"), so the same
        trim from different suppliers can be told apart. A variant usually has
        none of its own and shows its template's."""
        refs = [r for r in self.refs if r.supplier_id is not None]
        if not refs and self.parent_template is not None:
            refs = [r for r in self.parent_template.refs if r.supplier_id is not None]
        return [
            {
                "supplier_id": r.supplier_id,
                "supplier_name": r.supplier.name if r.supplier is not None else None,
                "ref_code": r.ref_code,
            }
            for r in refs
        ]

    @property
    def value_lines(self):
        """A variant's values in its template's print order, with the line labels."""
        if self.parent_template is None:
            return []
        values = self.variable_values or {}
        return [
            {"field_key": f.field_key, "label_en": f.label_en, "label_ar": f.label_ar, "value": values[f.field_key]}
            for f in self.parent_template.fields
            if f.field_key in values
        ]

    def __repr__(self):
        return f"<AccessoryItem {self.code}>"


# Does any variant point at this item, and how many? Loaded with the row, so
# `is_template` and the list's "3 variants" button need no extra query.
_variant = AccessoryItem.__table__.alias("variant")
AccessoryItem.has_variants = column_property(
    exists().where(_variant.c.parent_template_id == AccessoryItem.__table__.c.id).correlate_except(_variant)
)
AccessoryItem.variant_count = column_property(
    select(func.count(_variant.c.id))
    .where(_variant.c.parent_template_id == AccessoryItem.__table__.c.id)
    .correlate_except(_variant)
    .scalar_subquery()
)


class AccessoryWeightSample(Base):
    """Item 32: a reference sample of a count-by-weight item, e.g. 100 PCS
    weigh 1.85 kg. The newest one is the reference; older ones stay as
    history. Weight per piece = sample_weight_kg / sample_qty (not stored)."""
    __tablename__ = "accessory_weight_samples"
    __table_args__ = (
        CheckConstraint("sample_qty > 0", name="ck_accessory_weight_samples_qty"),
        CheckConstraint("sample_weight_kg > 0", name="ck_accessory_weight_samples_weight"),
        Index("ix_accessory_weight_samples_item", "accessory_item_id", "measured_at"),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    sample_qty = Column(NUMERIC(14, 4), nullable=False)  # in the item's base unit
    sample_weight_kg = Column(NUMERIC(14, 4), nullable=False)
    measured_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    measured_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    note = Column(String(200), nullable=True)

    measurer = relationship("User", foreign_keys=[measured_by], lazy="selectin")

    @property
    def measured_by_name(self):
        return self.measurer.username if self.measurer is not None else None

    @property
    def weight_per_piece_kg(self):
        return (self.sample_weight_kg / self.sample_qty).quantize(Decimal("0.000001"))

    def __repr__(self):
        return f"<AccessoryWeightSample item={self.accessory_item_id} {self.sample_qty}={self.sample_weight_kg}kg>"


class AccessoryItemField(Base):
    """One variable line of a template (item 10), e.g. "Price" (money) or
    "PO number" (text). `field_key` is made from the English label and never
    changes: variants store their values under it."""
    __tablename__ = "accessory_item_fields"
    __table_args__ = (
        CheckConstraint("field_key ~ '^[a-z][a-z0-9_]*$'", name="ck_accessory_item_fields_key"),
        CheckConstraint("btrim(label_en) <> '' AND btrim(label_ar) <> ''", name="ck_accessory_item_fields_labels"),
        CheckConstraint(
            "field_type IN ('text', 'number', 'money', 'date')", name="ck_accessory_item_fields_type"
        ),
        Index("uq_accessory_item_fields_key", "accessory_item_id", "field_key", unique=True),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    field_key = Column(String(40), nullable=False)
    label_en = Column(String(100), nullable=False)
    label_ar = Column(String(100), nullable=False)
    field_type = Column(String(10), nullable=False)
    required = Column(Boolean, nullable=False, server_default="false")
    print_order = Column(Integer, nullable=False, server_default="0")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    item = relationship("AccessoryItem", back_populates="fields")

    def __repr__(self):
        return f"<AccessoryItemField {self.field_key} item={self.accessory_item_id}>"


class AccessoryItemRef(Base):
    """A client's or supplier's own code for one of our items (item 9), e.g.
    supplier A calls GEN-THR-0001 `01`. Exactly one of client_id / supplier_id
    is set. A code is unique per party, compared in its normalized form
    (`domains/accessories/normalize.py`: no case, spaces or - . / _), so
    supplier A's `01` and supplier B's `01` are different references."""
    __tablename__ = "accessory_item_refs"
    __table_args__ = (
        CheckConstraint("(client_id IS NULL) <> (supplier_id IS NULL)", name="ck_accessory_item_refs_one_party"),
        CheckConstraint("btrim(ref_code) <> '' AND ref_code_norm <> ''", name="ck_accessory_item_refs_code"),
        Index("ix_accessory_item_refs_item", "accessory_item_id"),
        Index(
            "uq_accessory_item_refs_client_code", "client_id", "ref_code_norm",
            unique=True, postgresql_where=text("client_id IS NOT NULL"),
        ),
        Index(
            "uq_accessory_item_refs_supplier_code", "supplier_id", "ref_code_norm",
            unique=True, postgresql_where=text("supplier_id IS NOT NULL"),
        ),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    client_id = Column(
        Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    # A supplier = a logical location of type supplier.
    supplier_id = Column(Integer, ForeignKey("wms.logical_locations.id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    ref_code = Column(String(100), nullable=False)  # exactly as they write it
    ref_code_norm = Column(String(100), nullable=False)  # for duplicate checks and search
    ref_description = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    item = relationship("AccessoryItem", back_populates="refs")
    client = relationship("Client", foreign_keys=[client_id], lazy="selectin")
    supplier = relationship("LogicalLocation", foreign_keys=[supplier_id], lazy="selectin")

    def __repr__(self):
        return f"<AccessoryItemRef {self.ref_code} item={self.accessory_item_id}>"


class AccessorySeq(Base):
    """Last number used per code prefix (client code or GEN) + category.
    Keyed by the prefix text, not the client, so two clients that share a
    client code can never produce the same item code."""
    __tablename__ = "accessory_seq"
    __table_args__ = (
        CheckConstraint("last_seq >= 1", name="ck_accessory_seq_last_seq"),
        {"schema": "core"},
    )

    prefix = Column(String(32), primary_key=True)
    category_id = Column(
        BigInteger, ForeignKey("core.accessory_categories.id", ondelete=_ON_DELETE_RESTRICT), primary_key=True
    )
    last_seq = Column(BigInteger, nullable=False)


# Job Order Material Request — fabric a job order needs, fulfilled from stock
class JobOrderMaterialRequest(Base):
    __tablename__ = "job_order_material_requests"
    __table_args__ = (
        UniqueConstraint("job_order_id", "fabric_code_id", "panel_type", name="uq_job_material_request"),
        CheckConstraint(
            "measurement_scale IN ('KG', 'M')",
            name="ck_job_material_request_measurement_scale",
        ),
        {"schema": "core"},
    )

    id = Column(Integer, primary_key=True, index=True)
    job_order_id = Column(Integer, ForeignKey("core.job_orders.job_order_id", ondelete=_ON_DELETE_CASCADE), nullable=False)
    panel_type = Column(String(100), nullable=False)
    consumption = Column(NUMERIC(10, 3), nullable=False)
    quantity = Column(NUMERIC(10, 3), nullable=True)
    measurement_scale = Column(String(10), nullable=False, default="KG")
    fabric_code_id = Column(Integer, ForeignKey(_FK_CLIENT_FABRIC_CODES, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    fulfilled = Column(Boolean, nullable=False, default=False)

    job_order = relationship("JobOrder", back_populates="material_requests", foreign_keys=[job_order_id])
    fabric_code = relationship("ClientFabricCode", foreign_keys=[fabric_code_id])
    fulfillments = relationship("MaterialRequestFulfillment", back_populates="material_request", cascade=_CASCADE_DELETE)

    def __repr__(self):
        return f"<JobOrderMaterialRequest {self.id} job_order={self.job_order_id}>"


_CK_MRF_AT_MOST_ONE_RECEIPT = (
    "CASE WHEN internal_receipt_id IS NOT NULL THEN 1 ELSE 0 END + "
    "CASE WHEN supplier_receipt_id IS NOT NULL THEN 1 ELSE 0 END + "
    "CASE WHEN external_receipt_id IS NOT NULL THEN 1 ELSE 0 END <= 1"
)


# Material Request Fulfillment — ledger of quantities issued against a request.
# Linked to at most one receipt (any type); rows with no receipt are manual.
class MaterialRequestFulfillment(Base):
    __tablename__ = "material_request_fulfillments"
    __table_args__ = (
        CheckConstraint(_CK_MRF_AT_MOST_ONE_RECEIPT, name="ck_mrf_at_most_one_receipt"),
        {"schema": "core"},
    )

    id = Column(Integer, primary_key=True, index=True)
    material_request_id = Column(Integer, ForeignKey("core.job_order_material_requests.id", ondelete=_ON_DELETE_CASCADE), nullable=False, index=True)
    internal_receipt_id = Column(Integer, ForeignKey(_FK_INTERNAL_RECEIPTS, ondelete=_ON_DELETE_RESTRICT), nullable=True, index=True)
    supplier_receipt_id = Column(Integer, ForeignKey(_FK_SUPPLIER_RECEIPTS, ondelete=_ON_DELETE_RESTRICT), nullable=True, index=True)
    external_receipt_id = Column(Integer, ForeignKey(_FK_EXTERNAL_RECEIPTS, ondelete=_ON_DELETE_RESTRICT), nullable=True, index=True)
    quantity_issued = Column(NUMERIC(10, 4), nullable=True)
    measurement_scale = Column(String(50), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP, nullable=False, default=func.current_timestamp())

    material_request = relationship("JobOrderMaterialRequest", back_populates="fulfillments", foreign_keys=[material_request_id])
    internal_receipt = relationship("InternalReceipt", foreign_keys=[internal_receipt_id])
    supplier_receipt = relationship("SupplierReceipt", foreign_keys=[supplier_receipt_id])
    external_receipt = relationship("ExternalReceipt", foreign_keys=[external_receipt_id])

    def __repr__(self):
        return f"<MaterialRequestFulfillment {self.id} request={self.material_request_id}>"


class JobOrderAccessoryRequirement(Base):
    """What one job order needs of one accessory item (item 19), in the item's
    base unit. **Written by the planning system (POMS), never by WMS**: WMS
    only reads these rows and issues against them (item 20). Issued /
    returned / remaining come from the accessory ledger rows that name the
    requirement (`crud/accessory_requirements.py`); nothing is stored here.
    One line per item per job order; the item is the exact item (a variant,
    never a template), so the ledger's FK can check JO + item together."""
    __tablename__ = "job_order_accessory_requirements"
    __table_args__ = (
        CheckConstraint("qty_needed > 0", name="ck_jo_acc_req_qty"),
        UniqueConstraint("job_order_id", "accessory_item_id", name="uq_jo_acc_req_item"),
        # Target of the ledger's composite FK (requirement + JO + item agree)
        UniqueConstraint("id", "job_order_id", "accessory_item_id", name="uq_jo_acc_req_id_jo_item"),
        Index("ix_jo_acc_req_item", "accessory_item_id"),
        {"schema": "core"},
    )

    id = Column(BigInteger, primary_key=True)
    job_order_id = Column(
        Integer, ForeignKey("core.job_orders.job_order_id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    qty_needed = Column(NUMERIC(14, 4), nullable=False)
    remarks = Column(String(500), nullable=True)
    # NULL allowed: the planning system may not write as a WMS user
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=True)

    job_order = relationship("JobOrder", foreign_keys=[job_order_id], lazy="joined")
    accessory_item = relationship("AccessoryItem", foreign_keys=[accessory_item_id], lazy="joined")

    # Filled in by crud.accessory_requirements (never stored)
    issued = None
    returned = None
    pending = 0  # item 20: on issue receipts not confirmed yet

    @property
    def used(self):
        """Issued minus returned (what production kept)."""
        if self.issued is None:
            return None
        return self.issued - (self.returned or 0)

    @property
    def remaining(self):
        """Still to issue; below 0 = over-issued."""
        used = self.used
        return None if used is None else self.qty_needed - used

    @property
    def status(self):
        """not_started | partly_issued | fully_issued | over_issued (same rule as the list filter)."""
        if self.issued is None:
            return None
        if self.issued == 0:
            return "not_started"
        if self.used < self.qty_needed:
            return "partly_issued"
        return "fully_issued" if self.used == self.qty_needed else "over_issued"

    @property
    def job_order_number(self):
        return self.job_order.job_order_number

    @property
    def job_order_client_id(self):
        return self.job_order.client_id

    @property
    def job_order_client_name(self):
        client = self.job_order.client
        return client.client_name if client is not None else None

    @property
    def other_client(self) -> bool:
        """The item belongs to a client that isn't the job order's (item 20
        refuses issuing it; here it is only flagged)."""
        item_client = self.accessory_item.client_id
        return item_client is not None and item_client != self.job_order.client_id

    @property
    def item_code(self):
        return self.accessory_item.code

    @property
    def item_description(self):
        return self.accessory_item.description

    @property
    def item_color(self):
        return self.accessory_item.color

    @property
    def item_size(self):
        return self.accessory_item.size

    @property
    def value_lines(self):
        return self.accessory_item.value_lines

    @property
    def uom_code(self):
        return self.accessory_item.base_uom.code

    def __repr__(self):
        return f"<JobOrderAccessoryRequirement {self.id} jo={self.job_order_id} item={self.accessory_item_id}>"


# User model (matches new core.users table structure)
class User(Base):
    __tablename__ = "users"
    __table_args__ = {'schema': 'core'}

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)

    user_roles = relationship("UserRole", back_populates="user")

    def __repr__(self):
        return f"<User {self.username}>"

# Shared systems table (WMS, OPS, PLAN, ...) owned outside this app; declared
# here only so SQLAlchemy can resolve UserRole.system_id's FK when sorting
# insert order on flush. This app never writes to it.
class System(Base):
    __tablename__ = "systems"
    __table_args__ = {'schema': 'core'}

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)

    def __repr__(self):
        return f"<System {self.name}>"

# User Role model (matches new core.user_roles table structure)
class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = {'schema': 'core'}

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey(_FK_USERS), nullable=False)
    system_id = Column(Integer, ForeignKey("core.systems.id"), nullable=False)
    role = Column(String(50), nullable=False)

    user = relationship("User", back_populates="user_roles")

    def __repr__(self):
        return f"<UserRole user_id={self.user_id} system_id={self.system_id} role={self.role}>"

# Warehouse model (matches provided SQL schema)
class Warehouse(Base):
    __tablename__ = "warehouses"
    __table_args__ = {'schema': 'wms'}

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    type = Column(warehouse_type_enum, nullable=False)

    racks = relationship("WarehouseRack", back_populates="warehouse")

    def __repr__(self):
        return f"<Warehouse {self.name}>"

# Warehouse Rack model (matches provided SQL schema)
class WarehouseRack(Base):
    __tablename__ = "warehouse_racks"
    __table_args__ = {'schema': 'wms'}

    id = Column(Integer, primary_key=True, index=True)
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES), nullable=False)
    rack_code = Column(String(50), nullable=False)

    warehouse = relationship("Warehouse", back_populates="racks")
    boxes = relationship("Box", back_populates="rack")
    dyed_fabric_rolls = relationship("DyedFabricRoll", back_populates="rack")
    undyed_fabric_rolls = relationship("UndyedFabricRoll", back_populates="rack")

    def __repr__(self):
        return f"<WarehouseRack {self.rack_code} in warehouse {self.warehouse_id}>"


class Lot(Base):
    __tablename__ = "lots"
    __table_args__ = {"schema": "wms"}

    id = Column(Integer, primary_key=True, index=True)
    client_fabric_code_id = Column(Integer, ForeignKey(_FK_CLIENT_FABRIC_CODES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    lot_number = Column(String(50), nullable=False)

    client_fabric_code = relationship("ClientFabricCode", back_populates="lots", foreign_keys=[client_fabric_code_id])
    dyed_fabric_rolls = relationship("DyedFabricRoll", back_populates="lot")

    def __repr__(self):
        return f"<Lot {self.lot_number} fabric_code={self.client_fabric_code_id}>"


class DyedFabricRoll(Base):
    __tablename__ = "dyed_fabric_rolls"
    __table_args__ = (
        CheckConstraint("status IN ('in', 'out')", name="ck_dyed_fabric_rolls_status"),
        Index("ix_dyed_fabric_rolls_warehouse_rack", "warehouse_id", "rack_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    client_fabric_code_id = Column(Integer, ForeignKey(_FK_CLIENT_FABRIC_CODES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    lot_id = Column(Integer, ForeignKey("wms.lots.id", onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True)
    gsm = Column(NUMERIC(6, 2), nullable=True)
    fabric_width = Column(NUMERIC(6, 2), nullable=True)
    weight = Column(NUMERIC(8, 3), nullable=False)
    length = Column(NUMERIC(8, 2), nullable=True)
    status = Column(String(3), nullable=False, default="in")
    rack_id = Column(Integer, ForeignKey(_FK_RACKS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True)
    # The warehouse the roll is in (item 31). Set at ingestion, also when no
    # rack is picked yet; the rack's warehouse once it is on a rack. NULL is
    # allowed: old rolls may have none (Assign to Rack fills it in).
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, ondelete="RESTRICT"), nullable=True)
    defect_points = Column(Integer, nullable=True, default=0)
    quality_grade = Column(String(20), nullable=True)
    received_date = Column(TIMESTAMP, nullable=True)
    issued_date = Column(TIMESTAMP, nullable=True)
    supplier = Column(String(100), nullable=True)
    remarks = Column(Text, nullable=True)
    expected_delivery_item_id = Column(Integer, ForeignKey("wms.expected_delivery_items.id", onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True)
    ingested_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    # Self-reference for roll lineage (e.g. this roll was split/re-ingested
    # from another dyed roll). Not yet surfaced in the ingestion UI.
    original_roll_id = Column(BigInteger, ForeignKey("wms.dyed_fabric_rolls.id"), nullable=True)

    client_fabric_code = relationship("ClientFabricCode", back_populates="dyed_fabric_rolls", foreign_keys=[client_fabric_code_id])
    lot = relationship("Lot", back_populates="dyed_fabric_rolls", foreign_keys=[lot_id])
    rack = relationship("WarehouseRack", back_populates="dyed_fabric_rolls", foreign_keys=[rack_id])
    receipt_items = relationship("FabricReceiptItem", back_populates="dyed_roll", foreign_keys="FabricReceiptItem.dyed_roll_id")
    ingestor = relationship("User", foreign_keys=[ingested_by])
    original_roll = relationship("DyedFabricRoll", remote_side=[id], foreign_keys=[original_roll_id])

    def __repr__(self):
        return f"<DyedFabricRoll {self.id}>"


class UndyedFabricRoll(Base):
    __tablename__ = "undyed_fabric_rolls"
    __table_args__ = (
        CheckConstraint("status IN ('in', 'out')", name="ck_undyed_fabric_rolls_status"),
        Index("ix_undyed_fabric_rolls_warehouse_rack", "warehouse_id", "rack_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    client_id = Column(Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    material_id = Column(Integer, ForeignKey("core.materials.material_id", onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    lot_number = Column(String(50), nullable=True)
    gsm = Column(NUMERIC(6, 2), nullable=True)
    fabric_width = Column(NUMERIC(6, 2), nullable=True)
    weight = Column(NUMERIC(8, 3), nullable=False)
    length = Column(NUMERIC(8, 2), nullable=True)
    status = Column(String(3), nullable=False, default="in")
    rack_id = Column(Integer, ForeignKey(_FK_RACKS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True)
    # The warehouse the roll is in (item 31). Set at ingestion, also when no
    # rack is picked yet; the rack's warehouse once it is on a rack. NULL is
    # allowed: old rolls may have none (Assign to Rack fills it in).
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, ondelete="RESTRICT"), nullable=True)
    defect_points = Column(Integer, nullable=True, default=0)
    quality_grade = Column(String(20), nullable=True)
    received_date = Column(TIMESTAMP, nullable=True)
    issued_date = Column(TIMESTAMP, nullable=True)
    supplier = Column(String(100), nullable=True)
    remarks = Column(Text, nullable=True)
    expected_delivery_item_id = Column(Integer, ForeignKey("wms.expected_delivery_items.id", onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True)
    ingested_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)

    client = relationship("Client", foreign_keys=[client_id])
    material = relationship("Material", foreign_keys=[material_id])
    rack = relationship("WarehouseRack", back_populates="undyed_fabric_rolls", foreign_keys=[rack_id])
    receipt_items = relationship("FabricReceiptItem", back_populates="undyed_roll", foreign_keys="FabricReceiptItem.undyed_roll_id")
    ingestor = relationship("User", foreign_keys=[ingested_by])

    def __repr__(self):
        return f"<UndyedFabricRoll {self.id}>"


# Carton (RMG item 6)
class Box(Base):
    """One carton. The PLM writes what it is (UID, client, job order, packing,
    scan rule); RMG checks it and changes its status, category, owner and place.

    `barcode` = the UID: unique, never reused. `buyer_carton_number` is the
    buyer's own number and may repeat. `client_id` = who the goods were made
    for; `owner` = who owns them now. Allowed values: `domains/rmg/cartons.py`.

    The table still has `received`, `carton_number`, `shipment_id` and
    `weight`: unused since item 6, dropped once this version is on prod."""
    __tablename__ = "boxes"
    __table_args__ = (
        CheckConstraint("btrim(barcode) <> ''", name="ck_boxes_barcode"),
        CheckConstraint("owner IN ('client', 'company')", name="ck_boxes_owner"),
        CheckConstraint("client_id IS NOT NULL OR owner = 'company'", name="ck_boxes_client"),
        CheckConstraint(
            "status IN ('expected', 'on_hold', 'in_stock', 'shipped', 'empty', 'cancelled')", name="ck_boxes_status"
        ),
        CheckConstraint("warehouse_id IS NOT NULL OR status NOT IN ('on_hold', 'in_stock')", name="ck_boxes_arrived"),
        CheckConstraint("rack_id IS NULL OR warehouse_id IS NOT NULL", name="ck_boxes_rack"),
        CheckConstraint("stock_category IN ('first', 'second', 'reject')", name="ck_boxes_stock_category"),
        CheckConstraint("origin IN ('packing', 'warehouse')", name="ck_boxes_origin"),
        CheckConstraint("packing_mode IN ('solid', 'ratio', 'mixed')", name="ck_boxes_packing_mode"),
        CheckConstraint(
            "(packing_mode = 'ratio') = (pack_ratio_id IS NOT NULL) "
            "AND (packing_mode = 'ratio') = (sets_count IS NOT NULL)", name="ck_boxes_ratio",
        ),
        CheckConstraint("sets_count > 0", name="ck_boxes_sets_count"),
        CheckConstraint(
            "scan_requirement IN ('uid_only', 'uid_upc_qty', 'every_piece')", name="ck_boxes_scan_requirement"
        ),
        CheckConstraint(
            "gross_weight > 0 AND net_weight > 0 AND length > 0 AND width > 0 AND height > 0", name="ck_boxes_measures"
        ),
        Index("ix_boxes_warehouse_status", "warehouse_id", "status"),
        Index("ix_boxes_job_order", "job_order_id"),
        Index("ix_boxes_rack", "rack_id"),
        Index("ix_boxes_pack_ratio", "pack_ratio_id"),
        {"schema": "wms"},
    )

    id = Column(Integer, primary_key=True)
    barcode = Column(String(100), unique=True, nullable=False)
    buyer_carton_number = Column(String(50), nullable=True)
    owner = Column(String(10), nullable=False, server_default="client")
    client_id = Column(
        Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    job_order_id = Column(
        Integer, ForeignKey("core.job_orders.job_order_id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    # Empty until the carton arrives.
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    rack_id = Column(Integer, ForeignKey(_FK_RACKS), nullable=True)
    status = Column(String(20), nullable=False, server_default="expected")
    stock_category = Column(String(10), nullable=False, server_default="first")
    origin = Column(String(10), nullable=False, server_default="packing")
    packing_mode = Column(String(10), nullable=False)
    # Both set on a ratio carton, both empty on any other.
    pack_ratio_id = Column(BigInteger, ForeignKey("core.pack_ratios.id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    sets_count = Column(Integer, nullable=True)
    scan_requirement = Column(String(20), nullable=True)
    # kg and cm
    gross_weight = Column(NUMERIC(10, 3), nullable=True)
    net_weight = Column(NUMERIC(10, 3), nullable=True)
    length = Column(NUMERIC(10, 2), nullable=True)
    width = Column(NUMERIC(10, 2), nullable=True)
    height = Column(NUMERIC(10, 2), nullable=True)
    # NULL = written by another system (the PLM).
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    rack = relationship("WarehouseRack", back_populates="boxes")
    contents = relationship("BoxContent", back_populates="box")
    client = relationship("Client", back_populates="boxes", foreign_keys=[client_id])
    job_order = relationship("JobOrder")
    receipt_items = relationship("BoxReceiptItem", back_populates="box", foreign_keys="BoxReceiptItem.box_id")

    def __repr__(self):
        return f"<Box {self.barcode} {self.status}>"

class BoxContent(Base):
    """One item (style + color + size) in a carton and the pieces packing says
    are there (RMG item 7). Written only by `domains/rmg/contents.py`. What is
    really there after checks and pulls comes from the stock ledger.

    `upc` is optional. The same item has one line per UPC only in cartons the
    company owns.

    The table still has `job_order_item_id` and `weight`: unused since item 7,
    dropped once this version is on prod."""
    __tablename__ = "box_contents"
    __table_args__ = (
        CheckConstraint("piece_count > 0", name="ck_box_contents_piece_count"),
        CheckConstraint("upc ~ '^[0-9]{8,14}$'", name="ck_box_contents_upc"),
        Index(
            "uq_box_contents_item_upc", "box_id", "model_id", "color_id", "size_id", "upc",
            unique=True, postgresql_nulls_not_distinct=True,
        ),
        {"schema": "wms"},
    )

    id = Column(Integer, primary_key=True)
    box_id = Column(Integer, ForeignKey("wms.boxes.id"), nullable=False)
    model_id = Column(Integer, ForeignKey("core.models.model_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    color_id = Column(Integer, ForeignKey(_FK_COLORS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    size_id = Column(Integer, ForeignKey("core.sizes.size_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    upc = Column(String(14), nullable=True)
    piece_count = Column(Integer, nullable=False)

    box = relationship("Box", back_populates="contents")
    model = relationship("Model", back_populates="box_contents", foreign_keys=[model_id])
    color = relationship("Color", back_populates="box_contents", foreign_keys=[color_id])
    size = relationship("Size", back_populates="box_contents", foreign_keys=[size_id])

    def __repr__(self):
        return f"<BoxContent {self.model_id} {self.color_id} {self.size_id} in box {self.box_id}>"


# Logical Location model (matches provided SQL schema)
class LogicalLocation(Base):
    __tablename__ = "logical_locations"
    __table_args__ = {'schema': 'wms'}

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    contact_name = Column(String(100), nullable=True)
    contact_number = Column(String(20), nullable=True)
    location_type = Column(logical_location_type_enum, nullable=False, default=LogicalLocationType.INTERNAL.value)
    supplier_type = Column(String(100), nullable=True)

    def __repr__(self):
        return f"<LogicalLocation {self.name}>"


# Supplier Receipt — fabric rolls sent to/from a supplier logical location
class SupplierReceipt(Base):
    __tablename__ = "supplier_receipts"
    __table_args__ = {'schema': 'wms'}

    id = Column(Integer, primary_key=True, index=True)
    source_warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    target_logical_location_id = Column(Integer, ForeignKey(_FK_LOG_LOCATIONS, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    closed = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default='issued')
    issued_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    closed_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    issued_at = Column(TIMESTAMP, default=func.current_timestamp())
    closed_at = Column(TIMESTAMP, nullable=True)
    remarks = Column(Text, nullable=True)

    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id])
    target_logical_location = relationship("LogicalLocation", foreign_keys=[target_logical_location_id])
    issuer = relationship("User", foreign_keys=[issued_by])
    closer = relationship("User", foreign_keys=[closed_by])
    def __repr__(self):
        return f"<SupplierReceipt {self.id}>"


# Internal Receipt — movement between warehouse and an internal logical location
class InternalReceipt(Base):
    __tablename__ = "internal_receipts"
    __table_args__ = (
        CheckConstraint("status IN ('issued', 'confirmed')", name="ck_internal_receipts_status"),
        {'schema': 'wms'},
    )

    id = Column(Integer, primary_key=True, index=True)
    source_warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    target_logical_location_id = Column(Integer, ForeignKey(_FK_LOG_LOCATIONS, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    closed = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default='issued')
    issued_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    closed_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    issued_at = Column(TIMESTAMP, default=func.current_timestamp())
    confirmed_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    # Accessory issues (item 20): the job order the trims go to. Fabric: NULL
    job_order_id = Column(Integer, ForeignKey("core.job_orders.job_order_id", ondelete=_ON_DELETE_RESTRICT), nullable=True)

    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id])
    target_logical_location = relationship("LogicalLocation", foreign_keys=[target_logical_location_id])
    issuer = relationship("User", foreign_keys=[issued_by])
    closer = relationship("User", foreign_keys=[closed_by])
    confirmer = relationship("User", foreign_keys=[confirmed_by])
    job_order = relationship("JobOrder", foreign_keys=[job_order_id])

    # Filled in by the list/detail endpoints for accessory issues (never stored)
    over_issue_count = 0

    @property
    def job_order_number(self):
        return self.job_order.job_order_number if self.job_order is not None else None

    def __repr__(self):
        return f"<InternalReceipt {self.id}>"


# External Receipt — items issued to an external named receiver
class ExternalReceipt(Base):
    __tablename__ = "external_receipts"
    __table_args__ = {'schema': 'wms'}

    id = Column(Integer, primary_key=True, index=True)
    source_warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    receiver = Column(String(255), nullable=False)
    closed = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default='issued')
    issued_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    closed_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    issued_at = Column(TIMESTAMP, default=func.current_timestamp())
    closed_at = Column(TIMESTAMP, nullable=True)

    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id])
    issuer = relationship("User", foreign_keys=[issued_by])
    closer = relationship("User", foreign_keys=[closed_by])
    def __repr__(self):
        return f"<ExternalReceipt {self.id}>"


# Fabric Receipt Item — dyed or undyed fabric rolls on any receipt type
class FabricReceiptItem(Base):
    __tablename__ = "fabric_receipt_items"
    __table_args__ = (
        CheckConstraint(_CK_ONE_RECEIPT, name="ck_fabric_receipt_items_one_receipt"),
        CheckConstraint(
            "item_type IN ('FabricRoll', 'UndyedFabricRoll')",
            name="ck_fabric_receipt_items_item_type",
        ),
        {'schema': 'wms'},
    )

    id                   = Column(Integer, primary_key=True, index=True)
    supplier_receipt_id  = Column(Integer, ForeignKey(_FK_SUPPLIER_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    internal_receipt_id  = Column(Integer, ForeignKey(_FK_INTERNAL_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    external_receipt_id  = Column(Integer, ForeignKey(_FK_EXTERNAL_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    item_type            = Column(String(20), nullable=False)
    dyed_roll_id         = Column(BigInteger, ForeignKey("wms.dyed_fabric_rolls.id",   ondelete=_ON_DELETE_SET_NULL), nullable=True)
    undyed_roll_id       = Column(BigInteger, ForeignKey("wms.undyed_fabric_rolls.id", ondelete=_ON_DELETE_SET_NULL), nullable=True)

    dyed_roll   = relationship("DyedFabricRoll",   back_populates="receipt_items", foreign_keys=[dyed_roll_id])
    undyed_roll = relationship("UndyedFabricRoll", back_populates="receipt_items", foreign_keys=[undyed_roll_id])

    def __repr__(self):
        return f"<FabricReceiptItem {self.id} {self.item_type}>"


# Box Receipt Item — boxes on any receipt type
class BoxReceiptItem(Base):
    __tablename__ = "box_receipt_items"
    __table_args__ = (
        CheckConstraint(_CK_ONE_RECEIPT, name="ck_box_receipt_items_one_receipt"),
        {'schema': 'wms'},
    )

    id                   = Column(Integer, primary_key=True, index=True)
    supplier_receipt_id  = Column(Integer, ForeignKey(_FK_SUPPLIER_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    internal_receipt_id  = Column(Integer, ForeignKey(_FK_INTERNAL_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    external_receipt_id  = Column(Integer, ForeignKey(_FK_EXTERNAL_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    box_id               = Column(Integer, ForeignKey("wms.boxes.id", ondelete=_ON_DELETE_SET_NULL), nullable=True)

    box = relationship("Box", back_populates="receipt_items", foreign_keys=[box_id])

    def __repr__(self):
        return f"<BoxReceiptItem {self.id}>"


# Accessory Receipt Item — accessory items on any receipt type
class AccessoryReceiptItem(Base):
    """One pack line on an accessory receipt (item 20): which pack, how much
    (item's base unit) and, on an issue, for which job order and requirement
    line. Stock moves only when the receipt is confirmed (one `issue` ledger
    row per line); until then the line only holds the quantity back from
    other issues. `over_issue_reason` set = the line takes the requirement
    past its remaining quantity (D-2: allowed with a reason, flagged)."""
    __tablename__ = "accessory_receipt_items"
    __table_args__ = (
        CheckConstraint(_CK_ONE_RECEIPT, name="ck_accessory_receipt_items_one_receipt"),
        CheckConstraint("qty > 0", name="ck_accessory_receipt_items_qty"),
        CheckConstraint(
            "jo_requirement_id IS NULL OR job_order_id IS NOT NULL", name="ck_accessory_receipt_items_jo_requirement"
        ),
        ForeignKeyConstraint(
            ["pack_id", "accessory_item_id"],
            ["wms.accessory_packs.id", "wms.accessory_packs.accessory_item_id"],
            name="fk_accessory_receipt_items_pack_item",
            ondelete=_ON_DELETE_RESTRICT,
        ),
        ForeignKeyConstraint(
            ["jo_requirement_id", "job_order_id", "accessory_item_id"],
            [
                "core.job_order_accessory_requirements.id",
                "core.job_order_accessory_requirements.job_order_id",
                "core.job_order_accessory_requirements.accessory_item_id",
            ],
            name="fk_accessory_receipt_items_jo_requirement",
            ondelete=_ON_DELETE_RESTRICT,
        ),
        Index("ix_accessory_receipt_items_internal", "internal_receipt_id"),
        Index("ix_accessory_receipt_items_pack", "pack_id"),
        Index("ix_accessory_receipt_items_jo_requirement", "jo_requirement_id"),
        {'schema': 'wms'},
    )

    id                   = Column(Integer, primary_key=True)
    supplier_receipt_id  = Column(Integer, ForeignKey(_FK_SUPPLIER_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    internal_receipt_id  = Column(Integer, ForeignKey(_FK_INTERNAL_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    external_receipt_id  = Column(Integer, ForeignKey(_FK_EXTERNAL_RECEIPTS,  ondelete=_ON_DELETE_CASCADE), nullable=True)
    pack_id              = Column(BigInteger, nullable=False)
    accessory_item_id    = Column(BigInteger, nullable=False)
    qty                  = Column(NUMERIC(14, 4), nullable=False)
    job_order_id         = Column(Integer, ForeignKey("core.job_orders.job_order_id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    jo_requirement_id    = Column(BigInteger, nullable=True)
    over_issue_reason    = Column(String(500), nullable=True)
    created_by           = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    created_at           = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    pack = relationship(
        "AccessoryPack", primaryjoin="AccessoryReceiptItem.pack_id == AccessoryPack.id",
        foreign_keys=[pack_id], lazy="joined", viewonly=True,
    )
    job_order = relationship("JobOrder", foreign_keys=[job_order_id])

    # Filled in by domains.accessories.issuing (never stored): the line's
    # `issue` ledger row exists (= the receipt was confirmed)
    posted = False
    # ... and an admin reversed it since (item 22, shown as "Reversed")
    reversed = False

    @property
    def over_issue(self) -> bool:
        return self.over_issue_reason is not None

    @property
    def item_code(self):
        return self.pack.item_code

    @property
    def item_description(self):
        return self.pack.item_description

    @property
    def item_color(self):
        return self.pack.item_color

    @property
    def item_size(self):
        return self.pack.item_size

    @property
    def value_lines(self):
        return self.pack.value_lines

    @property
    def uom_code(self):
        return self.pack.item.base_uom.code

    @property
    def job_order_number(self):
        return self.job_order.job_order_number if self.job_order is not None else None

    def __repr__(self):
        return f"<AccessoryReceiptItem {self.id}>"


# Single Transaction — mini receipt for a single item movement
class SingleTransaction(Base):
    __tablename__ = "single_transactions"
    __table_args__ = (
        CheckConstraint("type IN ('external', 'internal')", name="ck_single_transactions_type"),
        CheckConstraint("item_type IN ('Fabric', 'RMG', 'Accessory')", name="ck_single_transactions_item_type"),
        {'schema': 'wms'},
    )

    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(20), nullable=False)
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=False)
    logical_location_id = Column(Integer, ForeignKey(_FK_LOG_LOCATIONS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True)
    receiver_name = Column(String(255), nullable=True)
    item_type = Column(String(20), nullable=False)
    item_id = Column(Integer, nullable=False)
    remarks = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP, default=func.current_timestamp())

    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id])
    logical_location = relationship("LogicalLocation", foreign_keys=[logical_location_id])

    def __repr__(self):
        return f"<SingleTransaction {self.id} {self.type} {self.item_type}>"


_CK_DELIVERY_ITEM_ONE_TYPE = (
    "CASE WHEN client_fabric_code_id IS NOT NULL THEN 1 ELSE 0 END + "
    "CASE WHEN material_id IS NOT NULL THEN 1 ELSE 0 END + "
    "CASE WHEN accessory_item_id IS NOT NULL THEN 1 ELSE 0 END = 1"
)

# Accessory lines (item 15) always carry an expected quantity in the item's
# base unit, and never the fabric fields; fabric lines never carry one.
_CK_DELIVERY_ITEM_ACCESSORY_QTY = "(accessory_item_id IS NULL) = (expected_qty IS NULL)"
_CK_DELIVERY_ITEM_QTY_POSITIVE = "expected_qty IS NULL OR expected_qty > 0"
_CK_DELIVERY_ITEM_ACCESSORY_NO_FABRIC = (
    "accessory_item_id IS NULL OR "
    "(client_id IS NULL AND expected_weight_kg IS NULL AND expected_length_m IS NULL)"
)

# Undyed lines (material_id set) must also carry the owning client.
_CK_DELIVERY_ITEM_UNDYED_CLIENT = "material_id IS NULL OR client_id IS NOT NULL"

# client_supplier_id is a polymorphic reference (core.clients or
# wms.logical_locations depending on supplier_type), so no DB-level FK is
# possible; both columns must be set together.
_CK_DELIVERY_SUPPLIER_PAIR = "(client_supplier_id IS NULL) = (supplier_type IS NULL)"


class ExpectedDelivery(Base):
    __tablename__ = "expected_deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'partial', 'received', 'cancelled')",
            name="ck_expected_deliveries_status",
        ),
        CheckConstraint(
            "supplier_type IS NULL OR supplier_type IN ('client', 'logical_location')",
            name="ck_expected_deliveries_supplier_type",
        ),
        CheckConstraint(_CK_DELIVERY_SUPPLIER_PAIR, name="ck_expected_deliveries_supplier_pair"),
        {'schema': 'wms'},
    )

    id = Column(Integer, primary_key=True, index=True)
    client_supplier_id = Column(Integer, nullable=True)
    supplier_type = Column(String(20), nullable=True)
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, onupdate="CASCADE", ondelete="SET NULL"), nullable=True)
    expected_date = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False, default='pending')
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)
    created_at = Column(TIMESTAMP, default=func.current_timestamp())
    closed_at = Column(TIMESTAMP, nullable=True)
    closed_by = Column(Integer, ForeignKey(_FK_USERS), nullable=True)

    warehouse = relationship("Warehouse", foreign_keys=[warehouse_id])
    creator = relationship("User", foreign_keys=[created_by])
    closer = relationship("User", foreign_keys=[closed_by])
    items = relationship("ExpectedDeliveryItem", back_populates="delivery", cascade=_CASCADE_DELETE)

    # Item 18 summary of the accessory lines, set by crud.expected_deliveries
    # on load (never stored). None on fabric deliveries.
    lines_total = None
    lines_complete = None
    over_received = None
    closed_short = None

    def __repr__(self):
        return f"<ExpectedDelivery {self.id} supplier={self.supplier_type}:{self.client_supplier_id}>"


class ExpectedDeliveryItem(Base):
    """One expected line on a delivery.

    Exactly one of client_fabric_code_id (dyed fabric), material_id (undyed
    fabric) or accessory_item_id (accessory, item 15) must be set — enforced
    by the DB check constraint. Undyed lines must also set client_id (a fabric
    code already carries its client). Accessory lines carry expected_qty in
    the item's base unit; what was received is not stored: it is the sum of
    the `receipt` ledger rows on the packs linked to the line
    (crud.expected_deliveries.accessory_received).
    """

    __tablename__ = "expected_delivery_items"
    __table_args__ = (
        CheckConstraint(_CK_DELIVERY_ITEM_ONE_TYPE, name="ck_expected_delivery_items_one_type"),
        CheckConstraint(_CK_DELIVERY_ITEM_UNDYED_CLIENT, name="ck_expected_delivery_items_undyed_client"),
        CheckConstraint(_CK_DELIVERY_ITEM_ACCESSORY_QTY, name="ck_expected_delivery_items_accessory_qty"),
        CheckConstraint(_CK_DELIVERY_ITEM_QTY_POSITIVE, name="ck_expected_delivery_items_expected_qty_positive"),
        CheckConstraint(_CK_DELIVERY_ITEM_ACCESSORY_NO_FABRIC, name="ck_expected_delivery_items_accessory_no_fabric"),
        Index("ix_expected_delivery_items_accessory_item", "accessory_item_id"),
        {'schema': 'wms'},
    )

    id = Column(Integer, primary_key=True, index=True)
    delivery_id = Column(Integer, ForeignKey("wms.expected_deliveries.id", ondelete=_ON_DELETE_CASCADE), nullable=False)
    # Dyed fabric: references client_fabric_code (carries client + material + color)
    client_fabric_code_id = Column(Integer, ForeignKey(_FK_CLIENT_FABRIC_CODES, onupdate="CASCADE", ondelete="RESTRICT"), nullable=True)
    # Undyed fabric: references client + material directly
    client_id = Column(Integer, ForeignKey(_FK_CLIENTS, onupdate="CASCADE", ondelete="RESTRICT"), nullable=True)
    material_id = Column(Integer, ForeignKey("core.materials.material_id", onupdate="CASCADE", ondelete="RESTRICT"), nullable=True)
    expected_weight_kg = Column(NUMERIC(10, 2), nullable=True)
    expected_length_m = Column(NUMERIC(10, 2), nullable=True)
    received_weight_kg = Column(NUMERIC(10, 2), nullable=False, default=0)
    received_length_m = Column(NUMERIC(10, 2), nullable=False, default=0)
    # Accessory line (item 15): the item and how much of it, in its base unit
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", onupdate="CASCADE", ondelete=_ON_DELETE_RESTRICT),
        nullable=True,
    )
    expected_qty = Column(NUMERIC(14, 4), nullable=True)
    notes = Column(Text, nullable=True)

    delivery = relationship("ExpectedDelivery", back_populates="items")
    accessory_item = relationship("AccessoryItem", foreign_keys=[accessory_item_id])
    client_fabric_code = relationship("ClientFabricCode", foreign_keys=[client_fabric_code_id])
    client = relationship("Client", foreign_keys=[client_id])
    material = relationship("Material", foreign_keys=[material_id])

    # Received on an accessory line: set by crud.expected_deliveries when the
    # line is loaded (never stored). None on fabric lines.
    received_qty = None
    # Item 18: waiting | partial | complete | over (same rule as received_qty)
    receive_state = None
    # Item 22: what went back to the supplier from this line's packs
    # (-sum of their `supplier_return` rows, reversals net out). Received
    # doesn't change; shown beside it. Accessory lines only.
    returned_qty = None

    # Item 15 display fields for accessory lines (None on fabric lines)
    @property
    def item_code(self):
        return self.accessory_item.code if self.accessory_item is not None else None

    @property
    def item_description(self):
        return self.accessory_item.description if self.accessory_item is not None else None

    @property
    def item_color(self):
        return self.accessory_item.color if self.accessory_item is not None else None

    @property
    def item_size(self):
        return self.accessory_item.size if self.accessory_item is not None else None

    @property
    def value_lines(self):
        return self.accessory_item.value_lines if self.accessory_item is not None else []

    @property
    def client_refs(self):
        return self.accessory_item.client_refs if self.accessory_item is not None else []

    @property
    def uom_code(self):
        return self.accessory_item.base_uom.code if self.accessory_item is not None else None

    # A variant's template, so the page can group variants of one template
    @property
    def template_id(self):
        return self.accessory_item.parent_template_id if self.accessory_item is not None else None

    @property
    def template_code(self):
        return self.accessory_item.template_code if self.accessory_item is not None else None

    @property
    def template_description(self):
        tpl = self.accessory_item.parent_template if self.accessory_item is not None else None
        return tpl.description if tpl is not None else None

    def __repr__(self):
        return f"<ExpectedDeliveryItem {self.id} delivery={self.delivery_id}>"


# ── Accessory stock (item 12) ───────────────────────────────────────────────

class AccessoryPack(Base):
    """One physical pack (bag / box / carton) holding a single accessory item.

    Its label barcode is the id + `*ACC` (`domains/accessories/pack_barcode.py`),
    so nothing extra is stored for it; `*ACC` is only the scan terminator, the
    API and screens show the bare id. How much is inside comes from the
    ledger (item 13), not from this row. A pack belongs to a warehouse even
    when it's on no rack yet (`rack_id` NULL = waiting for put-away). The
    supplier pair is the same as on expected deliveries; item 17 fills it and
    the delivery line it matched."""
    __tablename__ = "accessory_packs"
    __table_args__ = (
        CheckConstraint(
            "supplier_type IS NULL OR supplier_type IN ('client', 'logical_location')",
            name="ck_accessory_packs_supplier_type",
        ),
        CheckConstraint(_CK_DELIVERY_SUPPLIER_PAIR, name="ck_accessory_packs_supplier_pair"),
        CheckConstraint("status IN ('active', 'empty')", name="ck_accessory_packs_status"),
        # Target of the ledger's (pack_id, accessory_item_id) FK: the database
        # itself keeps every ledger row on its pack's item (item 13).
        UniqueConstraint("id", "accessory_item_id", name="uq_accessory_packs_id_item"),
        Index("ix_accessory_packs_item", "accessory_item_id"),
        Index("ix_accessory_packs_warehouse_rack", "warehouse_id", "rack_id"),
        Index("ix_accessory_packs_delivery_item", "expected_delivery_item_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    rack_id = Column(
        Integer, ForeignKey(_FK_RACKS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True
    )
    expected_delivery_item_id = Column(
        Integer,
        ForeignKey("wms.expected_delivery_items.id", onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL),
        nullable=True,
    )
    supplier_type = Column(String(20), nullable=True)
    client_supplier_id = Column(Integer, nullable=True)
    status = Column(String(10), nullable=False, server_default="active")
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    item = relationship("AccessoryItem", foreign_keys=[accessory_item_id], lazy="selectin")
    rack = relationship("WarehouseRack", foreign_keys=[rack_id], lazy="selectin")
    delivery_line = relationship("ExpectedDeliveryItem", foreign_keys=[expected_delivery_item_id], lazy="selectin")
    moves = relationship("AccessoryPackMove", back_populates="pack", order_by="AccessoryPackMove.id")

    @property
    def item_code(self) -> str:
        return self.item.code

    @property
    def item_description(self) -> str:
        return self.item.description

    @property
    def rack_code(self):
        return self.rack.rack_code if self.rack is not None else None

    # Shown on the Accessory Inventory page (item 14).
    @property
    def item_color(self):
        return self.item.color

    @property
    def item_size(self):
        return self.item.size

    @property
    def value_lines(self):
        return self.item.value_lines

    @property
    def uom_code(self) -> str:
        return self.item.base_uom.code

    @property
    def item_weighs(self) -> bool:
        """Item 32: its item is counted by weight (the issue screen offers the calculator)."""
        return self.item.weighs

    @property
    def client_id(self):
        return self.item.client_id

    # Item 17: every pack of one expected delivery shares a batch, so trims of
    # one shipment (one dye lot / shade) can be told apart later. The batch is
    # the delivery number itself ("B-12"); nothing extra is stored.
    @property
    def delivery_id(self):
        return self.delivery_line.delivery_id if self.delivery_line is not None else None

    @property
    def batch_no(self):
        return f"B-{self.delivery_id}" if self.delivery_id is not None else None

    def __repr__(self):
        return f"<AccessoryPack {self.id} item={self.accessory_item_id} rack={self.rack_id}>"


class AccessoryPackMove(Base):
    """Rack history of a pack: one row per move. NULL rack = not on a rack
    (before put-away, or taken off). Creating a pack writes no row; the first
    move's `from_rack_id` says where it started. Moves never touch the ledger."""
    __tablename__ = "accessory_pack_moves"
    __table_args__ = (
        Index("ix_accessory_pack_moves_pack", "pack_id", "moved_at"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    pack_id = Column(
        BigInteger, ForeignKey("wms.accessory_packs.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    from_rack_id = Column(
        Integer, ForeignKey(_FK_RACKS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True
    )
    to_rack_id = Column(
        Integer, ForeignKey(_FK_RACKS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True
    )
    moved_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    moved_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    pack = relationship("AccessoryPack", back_populates="moves")
    from_rack = relationship("WarehouseRack", foreign_keys=[from_rack_id], lazy="selectin")
    to_rack = relationship("WarehouseRack", foreign_keys=[to_rack_id], lazy="selectin")
    mover = relationship("User", foreign_keys=[moved_by], lazy="selectin")

    @property
    def moved_by_name(self):
        return self.mover.username if self.mover is not None else None

    @property
    def from_rack_code(self):
        return self.from_rack.rack_code if self.from_rack is not None else None

    @property
    def to_rack_code(self):
        return self.to_rack.rack_code if self.to_rack is not None else None

    def __repr__(self):
        return f"<AccessoryPackMove pack={self.pack_id} {self.from_rack_id}->{self.to_rack_id}>"


# Ledger entry types (item 13) and the sign each must have. Reversal rows flip
# the sign, so the sign rule skips them.
ACCESSORY_ENTRY_TYPES = (
    "receipt", "issue", "return", "transfer", "adjustment", "supplier_return", "write_off", "reclassify",
)
_SQL_LIST = lambda values: ", ".join(f"'{v}'" for v in values)  # noqa: E731


class AccessoryPosting(Base):
    """One action that changed accessory stock: a receive session, an issue
    receipt's confirm, a split, an adjustment, the opening balance, a
    reversal. Holds who / when / why and the receipt it came from (at most
    one of the three; none for receiving, D-1). Its ledger rows are the
    quantity changes. Written only by `domains/posting/accessory.py`."""
    __tablename__ = "accessory_postings"
    __table_args__ = (
        CheckConstraint(
            "(supplier_receipt_id IS NOT NULL)::int + (internal_receipt_id IS NOT NULL)::int"
            " + (external_receipt_id IS NOT NULL)::int <= 1",
            name="ck_accessory_postings_one_receipt",
        ),
        UniqueConstraint("reverses_posting_id", name="uq_accessory_postings_reverses"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    supplier_receipt_id = Column(Integer, ForeignKey(_FK_SUPPLIER_RECEIPTS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    internal_receipt_id = Column(Integer, ForeignKey(_FK_INTERNAL_RECEIPTS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    external_receipt_id = Column(Integer, ForeignKey(_FK_EXTERNAL_RECEIPTS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    reason = Column(String(500), nullable=True)
    # Set on a reversal: the posting it cancels. UNIQUE = reversed at most once.
    reverses_posting_id = Column(
        BigInteger, ForeignKey("wms.accessory_postings.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    entries = relationship(
        "AccessoryLedgerEntry", back_populates="posting", order_by="AccessoryLedgerEntry.id", lazy="selectin"
    )
    creator = relationship("User", foreign_keys=[created_by], lazy="selectin")
    # An issue's receipt; a return from production links the issue it came back from.
    internal_receipt = relationship("InternalReceipt", foreign_keys=[internal_receipt_id])

    def __repr__(self):
        return f"<AccessoryPosting {self.id}>"


class AccessoryLedgerEntry(Base):
    """One quantity change of one pack, in the item's base unit. Never edited
    or deleted: a mistake is cancelled by an opposite row (`reversal_of`).
    What a pack holds = the sum of its rows (`AccessoryPack.quantity`)."""
    __tablename__ = "accessory_ledger"
    __table_args__ = (
        ForeignKeyConstraint(
            ["pack_id", "accessory_item_id"],
            ["wms.accessory_packs.id", "wms.accessory_packs.accessory_item_id"],
            name="fk_accessory_ledger_pack_item",
            ondelete=_ON_DELETE_RESTRICT,
        ),
        UniqueConstraint("reversal_of", name="uq_accessory_ledger_reversal_of"),
        CheckConstraint(f"entry_type IN ({_SQL_LIST(ACCESSORY_ENTRY_TYPES)})", name="ck_accessory_ledger_entry_type"),
        CheckConstraint("qty_delta <> 0", name="ck_accessory_ledger_qty_nonzero"),
        CheckConstraint(
            "reversal_of IS NOT NULL"
            " OR (entry_type IN ('receipt', 'return') AND qty_delta > 0)"
            " OR (entry_type IN ('issue', 'supplier_return', 'write_off') AND qty_delta < 0)"
            " OR entry_type IN ('transfer', 'adjustment', 'reclassify')",
            name="ck_accessory_ledger_sign",
        ),
        # An issue / return carries a JO; item 29: a needle exchange's issue
        # carries its exchange instead.
        CheckConstraint(
            "entry_type NOT IN ('issue', 'return') OR job_order_id IS NOT NULL"
            " OR (entry_type = 'issue' AND needle_exchange_id IS NOT NULL)",
            name="ck_accessory_ledger_jo",
        ),
        # Item 19: the requirement must be for this row's JO and item. A
        # composite FK skips its check when any column is NULL, hence the CHECK.
        ForeignKeyConstraint(
            ["jo_requirement_id", "job_order_id", "accessory_item_id"],
            [
                "core.job_order_accessory_requirements.id",
                "core.job_order_accessory_requirements.job_order_id",
                "core.job_order_accessory_requirements.accessory_item_id",
            ],
            name="fk_accessory_ledger_jo_requirement",
            ondelete=_ON_DELETE_RESTRICT,
        ),
        CheckConstraint(
            "jo_requirement_id IS NULL OR job_order_id IS NOT NULL", name="ck_accessory_ledger_jo_requirement"
        ),
        # Item 32: a weighed row has both its weight and the sample used.
        CheckConstraint(
            "(weighed_kg IS NULL) = (weight_sample_id IS NULL) AND (weighed_kg IS NULL OR weighed_kg > 0)",
            name="ck_accessory_ledger_weighed",
        ),
        Index("ix_accessory_ledger_weight_sample", "weight_sample_id"),
        Index("ix_accessory_ledger_needle_exchange", "needle_exchange_id"),
        Index("ix_accessory_ledger_jo_requirement", "jo_requirement_id"),
        Index("ix_accessory_ledger_pack", "pack_id", "id"),
        Index("ix_accessory_ledger_posting", "posting_id"),
        Index("ix_accessory_ledger_job_order", "job_order_id"),
        Index("ix_accessory_ledger_item", "accessory_item_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    posting_id = Column(
        BigInteger, ForeignKey("wms.accessory_postings.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    pack_id = Column(BigInteger, nullable=False)
    accessory_item_id = Column(BigInteger, nullable=False)
    entry_type = Column(String(20), nullable=False)
    qty_delta = Column(NUMERIC(14, 4), nullable=False)
    job_order_id = Column(Integer, ForeignKey("core.job_orders.job_order_id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    # The receipt line that caused it. RESTRICT: a posted line can't be
    # deleted, only reversed.
    accessory_receipt_item_id = Column(
        Integer, ForeignKey("wms.accessory_receipt_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    reversal_of = Column(BigInteger, ForeignKey("wms.accessory_ledger.id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    # Item 19: the JO requirement line this issue / return counts against
    jo_requirement_id = Column(BigInteger, nullable=True)
    # Item 32: the quantity was estimated from this weight with this sample.
    weighed_kg = Column(NUMERIC(14, 4), nullable=True)
    weight_sample_id = Column(
        BigInteger, ForeignKey("core.accessory_weight_samples.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    # Item 29: the needle exchange this issue belongs to (no JO then).
    needle_exchange_id = Column(
        BigInteger, ForeignKey("wms.needle_exchanges.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )

    posting = relationship("AccessoryPosting", back_populates="entries")
    needle_exchange = relationship("NeedleExchange", foreign_keys=[needle_exchange_id])
    job_order = relationship("JobOrder", foreign_keys=[job_order_id])
    receipt_line = relationship("AccessoryReceiptItem", foreign_keys=[accessory_receipt_item_id])

    @property
    def internal_receipt_id(self):
        """Item 20: the issue receipt this row came from (issue history)."""
        return self.receipt_line.internal_receipt_id if self.receipt_line is not None else None

    @property
    def over_issue_reason(self):
        return self.receipt_line.over_issue_reason if self.receipt_line is not None else None

    # Filled in by the pack history (quantity after this row); not a column.
    balance = None

    @property
    def created_by(self) -> int:
        return self.posting.created_by

    @property
    def created_at(self):
        return self.posting.created_at

    @property
    def reason(self):
        return self.posting.reason

    @property
    def created_by_name(self):
        return self.posting.creator.username if self.posting.creator is not None else None

    @property
    def job_order_number(self):
        return self.job_order.job_order_number if self.job_order is not None else None

    @property
    def location_name(self):
        """From / To: where an issue went, or where a return came back from
        (the issue receipt's production line / internal location)."""
        receipt = self.posting.internal_receipt
        if receipt is not None:
            return receipt.target_logical_location.name
        if self.needle_exchange is not None:  # item 29: the line the needles went to
            return self.needle_exchange.phase.phase_name
        return None

    def __repr__(self):
        return f"<AccessoryLedgerEntry {self.id} pack={self.pack_id} {self.entry_type} {self.qty_delta}>"


# What a pack holds right now = the sum of its ledger rows (0 for a new pack).
_ledger = AccessoryLedgerEntry.__table__
AccessoryPack.quantity = column_property(
    select(func.coalesce(func.sum(_ledger.c.qty_delta), 0))
    .where(_ledger.c.pack_id == AccessoryPack.__table__.c.id)
    .correlate_except(_ledger)
    .scalar_subquery()
)
# Has someone reversed this row / posting? (Their reversal points back at it.)
_reversal_row = _ledger.alias("reversal_row")
AccessoryLedgerEntry.is_reversed = column_property(
    exists().where(_reversal_row.c.reversal_of == _ledger.c.id).correlate_except(_reversal_row)
)
_reversal_posting = AccessoryPosting.__table__.alias("reversal_posting")
AccessoryPosting.reversed_by_posting_id = column_property(
    select(_reversal_posting.c.id)
    .where(_reversal_posting.c.reverses_posting_id == AccessoryPosting.__table__.c.id)
    .correlate_except(_reversal_posting)
    .scalar_subquery()
)


# ── Needle exchanges (item 29) ──────────────────────────────────────────────

NEEDLE_EXCHANGE_TYPES = ("replacement", "machine_setup")


class NeedleExchange(Base):
    """One needle exchange (`wms.needle_exchanges`): needles from one pack go
    to a sewing line and the old ones come back, counted by condition. A
    `replacement` must get back as many as it issued (one for one); a
    `machine_setup` (manager only) gets none back. Never edited or deleted;
    the stock side is one `issue` ledger row pointing here. A wrong exchange =
    an admin reverses that posting (`is_reversed`)."""
    __tablename__ = "needle_exchanges"
    __table_args__ = (
        CheckConstraint(f"exchange_type IN ({_SQL_LIST(NEEDLE_EXCHANGE_TYPES)})", name="ck_needle_exchanges_type"),
        CheckConstraint("qty_issued > 0", name="ck_needle_exchanges_qty"),
        CheckConstraint(
            "returned_whole >= 0 AND returned_broken_complete >= 0 AND returned_broken_missing >= 0",
            name="ck_needle_exchanges_returned_counts",
        ),
        CheckConstraint(
            "(exchange_type = 'machine_setup'"
            " AND returned_whole + returned_broken_complete + returned_broken_missing = 0)"
            " OR (exchange_type = 'replacement'"
            " AND returned_whole + returned_broken_complete + returned_broken_missing = qty_issued)",
            name="ck_needle_exchanges_one_for_one",
        ),
        CheckConstraint("btrim(received_by) <> ''", name="ck_needle_exchanges_received_by"),
        ForeignKeyConstraint(
            ["pack_id", "accessory_item_id"],
            ["wms.accessory_packs.id", "wms.accessory_packs.accessory_item_id"],
            name="fk_needle_exchanges_pack_item",
            ondelete=_ON_DELETE_RESTRICT,
        ),
        Index("ix_needle_exchanges_warehouse_issued", "warehouse_id", "issued_at"),
        Index("ix_needle_exchanges_phase", "phase_id"),
        Index("ix_needle_exchanges_pack", "pack_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    warehouse_id = Column(Integer, ForeignKey("wms.warehouses.id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    phase_id = Column(Integer, ForeignKey("core.production_phases.phase_id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    exchange_type = Column(String(20), nullable=False, server_default="replacement")
    received_by = Column(String(50), nullable=False)  # the operator's employee ID, as typed / scanned
    pack_id = Column(BigInteger, nullable=False)
    accessory_item_id = Column(BigInteger, nullable=False)
    qty_issued = Column(Integer, nullable=False)
    whole_pack = Column(Boolean, nullable=False, server_default="false")
    returned_whole = Column(Integer, nullable=False, server_default="0")
    returned_broken_complete = Column(Integer, nullable=False, server_default="0")
    returned_broken_missing = Column(Integer, nullable=False, server_default="0")
    note = Column(String(200), nullable=True)
    issued_by = Column(Integer, ForeignKey("core.users.id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    issued_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    phase = relationship("ProductionPhase")
    item = relationship("AccessoryItem", foreign_keys=[accessory_item_id],
                        primaryjoin="NeedleExchange.accessory_item_id == AccessoryItem.id")
    issuer = relationship("User", foreign_keys=[issued_by])
    entries = relationship("AccessoryLedgerEntry", foreign_keys="AccessoryLedgerEntry.needle_exchange_id",
                           viewonly=True)

    @property
    def phase_name(self):
        return self.phase.phase_name if self.phase is not None else None

    @property
    def item_code(self):
        return self.item.code if self.item is not None else None

    @property
    def item_description(self):
        return self.item.description if self.item is not None else None

    @property
    def issued_by_name(self):
        return self.issuer.username if self.issuer is not None else None

    @property
    def posting_id(self):
        return self.entries[0].posting_id if self.entries else None

    @property
    def is_reversed(self) -> bool:
        """An admin reversed its stock posting (the needles went back)."""
        return any(e.is_reversed for e in self.entries)

    @property
    def fragments_missing(self) -> bool:
        return self.returned_broken_missing > 0


# ── Stock counts (item 36) ──────────────────────────────────────────────────

STOCK_COUNT_STATUSES = ("open", "closed", "cancelled")
STOCK_COUNT_MODES = ("sample", "rack")


class StockCount(Base):
    """One spot check / cycle count (`wms.stock_counts`), counted blind, then
    closed (or cancelled, with a reason). `mode` sample = a random share of
    what matches `filters`, picked at the start (its lines); rack = everything
    on the chosen racks (100%), and packs found there that weren't listed are
    added while counting. Warehouse-neutral: Accessory packs now, Fabric rolls
    later (item 41). A count never changes stock; an admin fixes a difference
    with an adjustment and a wrong rack with a move (on the line)."""
    __tablename__ = "stock_counts"
    __table_args__ = (
        CheckConstraint("sample_pct > 0 AND sample_pct <= 100", name="ck_stock_counts_sample"),
        CheckConstraint("threshold_pct >= 0 AND threshold_pct <= 100", name="ck_stock_counts_threshold"),
        CheckConstraint(f"status IN ({_SQL_LIST(STOCK_COUNT_STATUSES)})", name="ck_stock_counts_status"),
        CheckConstraint(f"mode IN ({_SQL_LIST(STOCK_COUNT_MODES)})", name="ck_stock_counts_mode"),
        # closed_by / closed_at = who ended it (closed or cancelled) and when.
        CheckConstraint(
            "(status <> 'open') = (closed_by IS NOT NULL) AND (closed_by IS NULL) = (closed_at IS NULL)"
            " AND (status = 'cancelled') = (cancel_reason IS NOT NULL)",
            name="ck_stock_counts_closed",
        ),
        CheckConstraint("cancel_reason IS NULL OR btrim(cancel_reason) <> ''", name="ck_stock_counts_cancel_reason"),
        CheckConstraint("default_checker IS NULL OR btrim(default_checker) <> ''",
                        name="ck_stock_counts_default_checker"),
        CheckConstraint("mode <> 'rack' OR sample_pct = 100", name="ck_stock_counts_rack_mode"),
        Index("ix_stock_counts_warehouse_created", "warehouse_id", "created_at"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    sample_pct = Column(NUMERIC(5, 2), nullable=False)
    threshold_pct = Column(NUMERIC(5, 2), nullable=False, server_default="2")
    scope = Column(String(300), nullable=True)  # what was chosen, as text (for display)
    status = Column(String(10), nullable=False, server_default="open")
    note = Column(String(500), nullable=True)
    mode = Column(String(10), nullable=False, server_default="sample")
    # What was chosen (`domains/stock_counts.py` CountFilters), to show and repeat.
    filters = Column(JSONB, nullable=True)
    default_checker = Column(String(50), nullable=True)  # employee ID put in the checker box
    cancel_reason = Column(String(300), nullable=True)
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    closed_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)

    creator = relationship("User", foreign_keys=[created_by])
    closer = relationship("User", foreign_keys=[closed_by])
    lines = relationship("StockCountLine", back_populates="count", order_by="StockCountLine.id")

    @property
    def created_by_name(self):
        return self.creator.username if self.creator is not None else None

    @property
    def closed_by_name(self):
        return self.closer.username if self.closer is not None else None


class StockCountLine(Base):
    """One thing picked for a count (`wms.stock_count_lines`): an accessory
    pack (or, item 41, a dyed / undyed roll). Empty until counted; then the
    system quantity and rack at that moment, the counted quantity (and weight,
    for count-by-weight items), who counted and the checker's employee ID.
    Rack counts also keep the rack it was found on (`found_rack_id`); a pack
    found there that wasn't listed is added while counting (`unplanned`)."""
    __tablename__ = "stock_count_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["pack_id", "accessory_item_id"],
            ["wms.accessory_packs.id", "wms.accessory_packs.accessory_item_id"],
            name="fk_stock_count_lines_pack_item",
            ondelete=_ON_DELETE_RESTRICT,
        ),
        CheckConstraint("num_nonnulls(pack_id, dyed_roll_id, undyed_roll_id) = 1", name="ck_stock_count_lines_one_thing"),
        CheckConstraint("(pack_id IS NULL) = (accessory_item_id IS NULL)", name="ck_stock_count_lines_pack_item"),
        CheckConstraint("num_nulls(system_qty, counted_qty, counted_by, checker, counted_at) IN (0, 5)",
                        name="ck_stock_count_lines_counted"),
        CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="ck_stock_count_lines_qty"),
        CheckConstraint("counted_weight_kg IS NULL OR (counted_weight_kg > 0 AND counted_qty IS NOT NULL)",
                        name="ck_stock_count_lines_weight"),
        CheckConstraint("checker IS NULL OR btrim(checker) <> ''", name="ck_stock_count_lines_checker"),
        CheckConstraint("adjustment_posting_id IS NULL OR (pack_id IS NOT NULL AND counted_qty IS NOT NULL)",
                        name="ck_stock_count_lines_fix"),
        UniqueConstraint("count_id", "pack_id", name="uq_stock_count_lines_pack"),
        UniqueConstraint("count_id", "dyed_roll_id", name="uq_stock_count_lines_dyed"),
        UniqueConstraint("count_id", "undyed_roll_id", name="uq_stock_count_lines_undyed"),
        UniqueConstraint("adjustment_posting_id", name="uq_stock_count_lines_posting"),
        CheckConstraint("pack_move_id IS NULL OR (pack_id IS NOT NULL AND found_rack_id IS NOT NULL)",
                        name="ck_stock_count_lines_move"),
        UniqueConstraint("pack_move_id", name="uq_stock_count_lines_move"),
        Index("ix_stock_count_lines_pack", "pack_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    count_id = Column(BigInteger, ForeignKey("wms.stock_counts.id", ondelete=_ON_DELETE_RESTRICT), nullable=False)
    pack_id = Column(BigInteger, nullable=True)
    accessory_item_id = Column(BigInteger, nullable=True)
    dyed_roll_id = Column(BigInteger, ForeignKey("wms.dyed_fabric_rolls.id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    undyed_roll_id = Column(BigInteger, ForeignKey("wms.undyed_fabric_rolls.id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    # The system's rack: when picked, then again when counted.
    rack_id = Column(Integer, ForeignKey(_FK_RACKS, ondelete=_ON_DELETE_SET_NULL), nullable=True)
    system_qty = Column(NUMERIC(14, 4), nullable=True)
    counted_qty = Column(NUMERIC(14, 4), nullable=True)
    counted_weight_kg = Column(NUMERIC(10, 3), nullable=True)
    counted_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=True)
    checker = Column(String(50), nullable=True)  # the checker's employee ID
    counted_at = Column(DateTime(timezone=True), nullable=True)
    adjustment_posting_id = Column(
        BigInteger, ForeignKey("wms.accessory_postings.id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    found_rack_id = Column(Integer, ForeignKey(_FK_RACKS, ondelete=_ON_DELETE_SET_NULL), nullable=True)
    unplanned = Column(Boolean, nullable=False, server_default="false")
    pack_move_id = Column(BigInteger, ForeignKey("wms.accessory_pack_moves.id", ondelete=_ON_DELETE_RESTRICT),
                          nullable=True)

    count = relationship("StockCount", back_populates="lines")
    pack = relationship("AccessoryPack", foreign_keys=[pack_id],
                        primaryjoin="StockCountLine.pack_id == AccessoryPack.id")
    item = relationship("AccessoryItem", foreign_keys=[accessory_item_id],
                        primaryjoin="StockCountLine.accessory_item_id == AccessoryItem.id")
    rack = relationship("WarehouseRack", foreign_keys=[rack_id])
    found_rack = relationship("WarehouseRack", foreign_keys=[found_rack_id])
    counter = relationship("User", foreign_keys=[counted_by])
    adjustment = relationship("AccessoryPosting", foreign_keys=[adjustment_posting_id])
    pack_move = relationship("AccessoryPackMove", foreign_keys=[pack_move_id])

    @property
    def difference(self):
        """counted - system (None until counted)."""
        if self.counted_qty is None or self.system_qty is None:
            return None
        return self.counted_qty - self.system_qty

    @property
    def wrong_rack(self) -> bool:
        """Found (something counted) on another rack than the system's."""
        return (self.found_rack_id is not None and bool(self.counted_qty)
                and self.found_rack_id != self.rack_id)


# ── Returnable tools (items 33–34) ──────────────────────────────────────────

class Worker(Base):
    """A factory worker (`core.workers`, shared with other CPC systems; WMS
    only reads it). Returnable tools are checked out to a worker (item 34)."""
    __tablename__ = "workers"
    __table_args__ = {"schema": "core"}

    worker_id = Column(Integer, primary_key=True)
    worker_name = Column(String(255), nullable=False)
    worker_group_id = Column(Integer, nullable=True)
    active = Column(Boolean, nullable=False, server_default="true")


class ProductionPhase(Base):
    """A production phase / line (`core.production_phases`: Cutting, Sewing,
    Sewing - 1, QC, Packaging; shared with barcode-manage-cpc, WMS only reads
    it). Returnable tools are checked out to a **sewing** phase (item 34)."""
    __tablename__ = "production_phases"
    __table_args__ = {"schema": "core"}

    phase_id = Column(Integer, primary_key=True)
    phase_name = Column(String(100), nullable=False, unique=True)
    type = Column(String(50), nullable=True)
    sequence_order = Column(Integer, nullable=True)


class ReturnableUnit(Base):
    """One returnable tool: a single **piece** (`is_individual`, quantity
    always 1, may have a serial number) or a **tracked pack** of identical
    tools (one label, a quantity). Its label barcode is the id + `*TL`
    (`domains/accessories/tools.py`). How many it holds and how many are out
    come from its movements, not from this row. `is_individual` is copied
    from the category when the row is made, so changing the category later
    doesn't change old tools. Supplier pair = the same as on packs."""
    __tablename__ = "returnable_units"
    __table_args__ = (
        CheckConstraint(
            "supplier_type IS NULL OR supplier_type IN ('client', 'logical_location')",
            name="ck_returnable_units_supplier_type",
        ),
        CheckConstraint(_CK_DELIVERY_SUPPLIER_PAIR, name="ck_returnable_units_supplier_pair"),
        CheckConstraint("serial_no IS NULL OR is_individual", name="ck_returnable_units_serial_piece"),
        Index("ix_returnable_units_item", "accessory_item_id"),
        Index("ix_returnable_units_warehouse_rack", "warehouse_id", "rack_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    accessory_item_id = Column(
        BigInteger, ForeignKey("core.accessory_items.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    is_individual = Column(Boolean, nullable=False)
    warehouse_id = Column(Integer, ForeignKey(_FK_WAREHOUSES, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    rack_id = Column(
        Integer, ForeignKey(_FK_RACKS, onupdate="CASCADE", ondelete=_ON_DELETE_SET_NULL), nullable=True
    )
    supplier_type = Column(String(20), nullable=True)
    client_supplier_id = Column(Integer, nullable=True)
    serial_no = Column(String(100), nullable=True)
    remarks = Column(String(500), nullable=True)
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    item = relationship("AccessoryItem", foreign_keys=[accessory_item_id], lazy="selectin")
    rack = relationship("WarehouseRack", foreign_keys=[rack_id], lazy="selectin")
    movements = relationship("ReturnableMovement", back_populates="unit", order_by="ReturnableMovement.id")

    def __repr__(self):
        return f"<ReturnableUnit {self.id}>"


class ReturnableMovement(Base):
    """What happened to a tool, append-only: `added` (bought / registered),
    `out` (taken by a sewing line), `in` (brought back), `retired` (lost /
    broken, admin only). Owned / in / out are worked out from these rows.

    The holder is a production phase (`phase_id`, item 34: tools go to a
    sewing line, not a person). A `retired` row with a phase = lost on that
    line (it ends the line's custody); without one = retired from stock.
    `worker_id` is kept, unused, for a later per-worker version."""
    __tablename__ = "returnable_movements"
    __table_args__ = (
        CheckConstraint(
            "movement_type IN ('added', 'out', 'in', 'retired')", name="ck_returnable_movements_type"
        ),
        CheckConstraint("qty > 0", name="ck_returnable_movements_qty"),
        CheckConstraint(
            "movement_type NOT IN ('out', 'in') OR phase_id IS NOT NULL", name="ck_returnable_movements_phase"
        ),
        CheckConstraint(
            "movement_type <> 'retired' OR reason IS NOT NULL", name="ck_returnable_movements_reason"
        ),
        Index("ix_returnable_movements_unit", "unit_id"),
        Index("ix_returnable_movements_worker", "worker_id"),
        Index("ix_returnable_movements_phase", "phase_id"),
        {"schema": "wms"},
    )

    id = Column(BigInteger, primary_key=True)
    unit_id = Column(
        BigInteger, ForeignKey("wms.returnable_units.id", ondelete=_ON_DELETE_RESTRICT), nullable=False
    )
    movement_type = Column(String(10), nullable=False)
    qty = Column(NUMERIC(14, 4), nullable=False)
    worker_id = Column(Integer, ForeignKey("core.workers.worker_id", ondelete=_ON_DELETE_RESTRICT), nullable=True)
    phase_id = Column(
        Integer, ForeignKey("core.production_phases.phase_id", ondelete=_ON_DELETE_RESTRICT), nullable=True
    )
    note = Column(String(200), nullable=True)
    reason = Column(String(500), nullable=True)
    created_by = Column(Integer, ForeignKey(_FK_USERS, ondelete=_ON_DELETE_RESTRICT), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    unit = relationship("ReturnableUnit", back_populates="movements")
    worker = relationship("Worker", foreign_keys=[worker_id], lazy="selectin")
    phase = relationship("ProductionPhase", foreign_keys=[phase_id], lazy="selectin")


# On-hand stock per pack (item 14): the **view** `wms.accessory_stock`, made by a
# hand-written cpc-db migration (Atlas doesn't see views). Declared here only so
# queries can use it; it's read-only (never insert into it, never create it).
# One row per pack, empty packs included; on_hand is in the item's base unit
# and equals the sum of the pack's ledger rows (= AccessoryPack.quantity).
accessory_stock = Table(
    "accessory_stock",
    Base.metadata,
    Column("pack_id", BigInteger, primary_key=True),
    Column("accessory_item_id", BigInteger),
    Column("client_id", Integer),
    Column("category_id", BigInteger),
    Column("base_uom_id", BigInteger),
    Column("warehouse_id", Integer),
    Column("rack_id", Integer),
    Column("status", String(10)),
    Column("on_hand", NUMERIC(14, 4)),
    schema="wms",
    info={"is_view": True},
)


# Backward compatibility alias; canonical definition lives in backend.schemas.
if TYPE_CHECKING:
    from .schemas import TokenPayload as TokenPayload
else:
    from .schemas import TokenPayload  # type: ignore
