"""Reuse of results that many model rows share."""


class Memo:
    """Results of pure functions, by the identity of their arguments.

    Only for immutable arguments whose results are not changed by callers. The arguments are kept
    alive with the result, so an identity cannot be reused while the memo exists.
    """

    def __init__(self):
        self.found = {}

    def __call__(self, function, *args):
        key = (function, *map(id, args))
        hit = self.found.get(key)
        if hit is None:
            hit = self.found[key] = (args, function(*args))
        return hit[1]


def direct(function, *args):
    """What is used without a memo: compute it."""
    return function(*args)
