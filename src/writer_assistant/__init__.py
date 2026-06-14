"""Writer Assistant: edit Word documents with Claude via a pandoc round-trip.

Public layering (hexagonal-lite):

    domain      -> pure entities and errors (no I/O, no pandoc, no CLI)
    conversion  -> pandoc adapter (the only place that talks to the binary)
    editing     -> session/workspace management and the edit-instruction contract
    cli / ui    -> user-facing presentation layer
"""

__version__ = "0.1.0"
