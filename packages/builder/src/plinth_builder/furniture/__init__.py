"""Furniture catalogue (parametric low-poly items) and the rule-based furnisher."""

from .catalog import CATALOG, DEFAULT_SIZE, place
from .layout import Placement, furnish

__all__ = ["CATALOG", "DEFAULT_SIZE", "Placement", "furnish", "place"]
