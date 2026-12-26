"""Compare two looks at a window. A difference shows a response, not that it was the right one."""


def responded(before, after):
    def summary(view):
        return view.window, view.bounds, sorted((t.role, t.label, t.box, str(t.enabled)) for t in view.targets)
    return summary(before) != summary(after)
