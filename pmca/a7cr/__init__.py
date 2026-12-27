"""Japanese Sony ILCE-7CR, firmware 2.01. No USB activity on import."""


class Stop(Exception):
    """An operator-safe reason for stopping the workflow."""


def require(ok, message):
    if not ok:
        raise Stop(message)
