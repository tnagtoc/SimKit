import functools


def inject_method(target_cls, name):
    """Decorator: wrap target_cls.name. New function gets (original, self, *args, **kwargs)."""

    def deco(new_func):
        original = getattr(target_cls, name)

        @functools.wraps(original)
        def wrapper(*args, **kwargs):
            return new_func(original, *args, **kwargs)

        setattr(target_cls, name, wrapper)
        return new_func

    return deco


def inject_classmethod(target_cls, name):
    """Decorator for classmethods. New function gets (original_func, cls, *args, **kwargs)."""

    def deco(new_func):
        original_func = getattr(target_cls, name).__func__

        def wrapper(cls, *args, **kwargs):
            return new_func(original_func, cls, *args, **kwargs)

        wrapper.__name__ = name
        setattr(target_cls, name, classmethod(wrapper))
        return new_func

    return deco
