"""When a failed step may be tried again."""

MAX_RETRIES = 1
TRANSIENT = {"busy", "covered", "not_foreground", "changed"}


def may_retry(outcome, attempt):
    """Only if no input was sent. Repeating a click with an unknown result could do harm twice."""
    return attempt < MAX_RETRIES and not outcome.acted and outcome.code in TRANSIENT
