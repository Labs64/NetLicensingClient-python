"""Turn pure ``_prepare_<name>`` methods into public sync and async service methods.

Every service operation is written once, as a ``_prepare_<name>(self, /, ...) -> Call[T]`` method that
builds the request and the result parser without doing I/O. The public methods are generated from it:

* ``name = sync_method(Calls._prepare_name)`` gives ``def name(self, ...) -> T`` that runs
  ``self.client._execute(call)``;
* ``name = async_method(Calls._prepare_name)`` gives ``async def name(self, ...) -> T`` that runs
  ``await self.client._execute(call)``.

``ParamSpec`` keeps the full parameter list for mypy and IDEs, and the generated function carries an
``inspect.Signature`` and annotations equal to the prepare method's, with the return type unwrapped from
``Call[...]``. The prepare method is looked up on the instance at call time, so a subclass overriding
``_prepare_<name>`` changes both flavors.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Coroutine
from typing import Any, Concatenate, ParamSpec, Protocol, TypeVar

from netlicensing._core import Call

P = ParamSpec("P")
T = TypeVar("T")
S = TypeVar("S")

PREPARE_PREFIX = "_prepare_"
_GENERATED_MARKER = "__netlicensing_prepare__"


class SyncExecutor(Protocol):
    def _execute(self, call: Call[T]) -> T: ...


class AsyncExecutor(Protocol):
    async def _execute(self, call: Call[T]) -> T: ...


def _public_signature(prepare: Callable[..., Any]) -> tuple[str, inspect.Signature, dict[str, Any]]:
    name = prepare.__name__
    if not name.startswith(PREPARE_PREFIX):
        raise TypeError(f"{prepare.__qualname__} must be named '{PREPARE_PREFIX}<public name>'")
    signature = inspect.signature(prepare)
    returns = signature.return_annotation
    if not (isinstance(returns, str) and returns.startswith("Call[") and returns.endswith("]")):
        raise TypeError(f"{prepare.__qualname__} must be annotated '-> Call[...]' (string annotations)")
    returns = returns[len("Call[") : -1]
    parameters = list(signature.parameters.values())
    # ``self`` is positional-only in prepare methods (required by ``Concatenate``); show it as usual.
    parameters[0] = parameters[0].replace(kind=inspect.Parameter.POSITIONAL_OR_KEYWORD)
    annotations = {**prepare.__annotations__, "return": returns}
    return (
        name.removeprefix(PREPARE_PREFIX),
        signature.replace(parameters=parameters, return_annotation=returns),
        (annotations),
    )


def _describe(method: Callable[..., Any], prepare: Callable[..., Any]) -> None:
    public_name, signature, annotations = _public_signature(prepare)
    method.__name__ = public_name
    method.__qualname__ = public_name  # completed with the owner class by ServiceCalls.__init_subclass__
    method.__doc__ = prepare.__doc__
    method.__annotations__ = annotations
    method.__dict__["__signature__"] = signature
    method.__dict__[_GENERATED_MARKER] = prepare.__name__


def sync_method(prepare: Callable[Concatenate[S, P], Call[T]]) -> Callable[Concatenate[S, P], T]:
    """Public blocking method running ``prepare``'s call on ``self.client``."""

    prepare_name = prepare.__name__

    def method(self: S, /, *args: P.args, **kwargs: P.kwargs) -> T:
        bound: Callable[P, Call[T]] = getattr(self, prepare_name)
        call = bound(*args, **kwargs)
        client: SyncExecutor = getattr(self, "client")  # noqa: B009 - self is an unbounded TypeVar
        return client._execute(call)

    _describe(method, prepare)
    return method


def async_method(
    prepare: Callable[Concatenate[S, P], Call[T]],
) -> Callable[Concatenate[S, P], Coroutine[Any, Any, T]]:
    """Public coroutine method awaiting ``prepare``'s call on ``self.client``."""

    prepare_name = prepare.__name__

    async def method(self: S, /, *args: P.args, **kwargs: P.kwargs) -> T:
        bound: Callable[P, Call[T]] = getattr(self, prepare_name)
        call = bound(*args, **kwargs)
        client: AsyncExecutor = getattr(self, "client")  # noqa: B009 - self is an unbounded TypeVar
        return await client._execute(call)

    _describe(method, prepare)
    return method


class ServiceCalls:
    """Root of the shared (I/O-free) service layer.

    Subclasses define ``_prepare_*`` methods. Generated public methods get their owner in
    ``__qualname__`` and must be bound under their public name.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for attr, value in vars(cls).items():
            prepare_name = getattr(value, _GENERATED_MARKER, None)
            if prepare_name is None:
                continue
            if attr != prepare_name.removeprefix(PREPARE_PREFIX):
                raise TypeError(f"{cls.__qualname__}.{attr} is generated from {prepare_name}; names must match")
            value.__qualname__ = f"{cls.__qualname__}.{attr}"
            value.__module__ = cls.__module__
