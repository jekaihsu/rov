"""How long a silent pilot link stays armed before the vehicle locks.

The page worker may repeat the last packet for two seconds while a tab is
frozen. This server budget starts after that repeat stops. Both numbers are
asserted in tests; do not copy a second literal into a call site.
"""

LINK_LOSS_S = 0.6
