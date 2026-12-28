import os

# Servers made by tests do not load the model or start workers ahead of a request that needs them.
os.environ.setdefault("SLOPEAWARE_WARM_START", "0")
