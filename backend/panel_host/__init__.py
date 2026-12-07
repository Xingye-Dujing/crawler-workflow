"""The panel host: the one reader that turns declarations into a boot map.

A host knows the contract, never a panel. It merges the built-in tree with the account's installed
packs and layout, answers health by name, and dispatches a panel action to the operation registry.
The React island and the classic page are two consumers of the same answer.
"""

from __future__ import annotations
