"""Route analysis for any US driving route: terrain, road attributes, weather and surface.

Each stage reuses the Phase 9 modules and returns the same JSON layout as the Stowe
fixtures, so the frontend renders a live analysis and the offline demo with the same code.
"""

from .run import Cancelled, Context, analyze

__all__ = ["Cancelled", "Context", "analyze"]
