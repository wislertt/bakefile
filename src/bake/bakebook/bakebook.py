import functools
import logging
import types
import warnings
from collections.abc import Callable, Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cached_property
from inspect import get_annotations, getattr_static
from typing import TYPE_CHECKING, Annotated, Any, ClassVar

import typer
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator
from pydantic.fields import FieldInfo
from pydantic.warnings import PydanticDeprecationWarning
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    SettingsConfigDict,
    SettingsError,
)
from typer.main import get_command_name
from typer.models import CommandFunctionType, Default

from bake._typer_compat import TyperCommand, TyperGroup, get_current_context
from bake.cli.common.context import BakeCommand, Context
from bake.utils.constants import (
    BAKE_COMMAND_KWARGS,
    BAKE_LAZY_INIT_GUARD,
    BAKE_REDECORATE,
    BAKE_REDECORATED_FROM,
    DEFAULT_BAKE_LOG,
    DEFAULT_BAKE_LOG_PRETTY,
    DEFAULT_BAKE_LOG_VERBOSITY,
)
from bake.utils.exceptions import (
    BakebookError,
    CommandConflictError,
    ContextNotAvailableError,
)
from bake.utils.settings import bake_settings

if TYPE_CHECKING:
    from bake.steps.init import InitStep
    from bake.steps.steps import Steps

logger = logging.getLogger(__name__)

# A function or method that can be used as a command
CommandFunction = types.FunctionType | types.MethodType

# Type alias for bake_log_verbosity field.
# 0 = silent, 1 = WARNING+, 2 = INFO+, 3 = DEBUG+ (global log-level floor).
BakeLogVerbosityField = Annotated[int, Field(ge=0, le=3)]


@dataclass
class CommandKwargs:
    """Type-safe kwargs for command registration."""

    name: str | None = None
    group_name: str | None = None
    cls: type[TyperCommand] | None = None
    context_settings: dict[Any, Any] | None = None
    help: str | None = None
    epilog: str | None = None
    short_help: str | None = None
    options_metavar: str | None = None
    add_help_option: bool = True
    no_args_is_help: bool = False
    hidden: bool = False
    deprecated: bool = False
    rich_help_panel: str | None = None  # Simplified from Default(None)

    def to_typer_kwargs(self) -> dict[str, Any]:
        """Convert to dict for typer, excluding custom fields and None values."""
        result: dict[str, Any] = {}
        for key, value in vars(self).items():
            if value is None or key == "group_name":
                continue
            result[key] = value
        return result


@dataclass
class GroupKwargs:
    """Type-safe kwargs for command group registration (add_typer)."""

    cls: type[TyperGroup] | None = None
    invoke_without_command: bool = False
    no_args_is_help: bool = False
    subcommand_metavar: str | None = None
    chain: bool = False
    result_callback: Callable[..., Any] | None = None
    context_settings: dict[Any, Any] | None = None
    callback: Callable[..., Any] | None = None
    help: str | None = None
    epilog: str | None = None
    short_help: str | None = None
    options_metavar: str | None = None
    add_help_option: bool = True
    hidden: bool = False
    deprecated: bool = False
    rich_help_panel: str | None = None
    aliases: tuple[str, ...] = ()

    def to_typer_kwargs(self) -> dict[str, Any]:
        """Convert to dict for add_typer, excluding custom fields and None values."""
        return {k: v for k, v in vars(self).items() if v is not None and k != "aliases"}


def _get_registered_command_names(app: typer.Typer) -> set[str]:
    """Extract registered command names from a Typer app."""
    result = set()
    for cmd in app.registered_commands:
        if cmd.name:
            result.add(cmd.name)
        elif cmd.callback:
            name = getattr(cmd.callback, "__name__", None)
            if name:
                result.add(get_command_name(name))
    return result


def _try_get_command_metadata(obj: Any) -> CommandKwargs | None:
    """Safely get command metadata from an object."""
    if hasattr(obj, BAKE_COMMAND_KWARGS):
        return object.__getattribute__(obj, BAKE_COMMAND_KWARGS)
    return None


def _get_command_kwargs_from_class(base: type, method_name: str) -> CommandKwargs | None:
    """Get command kwargs from a specific class in the MRO."""
    # Not in __dict__ - try getattr
    if method_name not in base.__dict__:
        return _try_get_command_metadata(getattr(base, method_name))

    # In __dict__ - handle descriptor (staticmethod/classmethod)
    func_or_descriptor = base.__dict__[method_name]

    # Check descriptor first (@command then @staticmethod/@classmethod)
    if command_kwargs := _try_get_command_metadata(func_or_descriptor):
        return command_kwargs

    # For staticmethod/classmethod, also check __func__ (reverse decorator order)
    if isinstance(func_or_descriptor, (staticmethod, classmethod)) and (
        command_kwargs := _try_get_command_metadata(func_or_descriptor.__func__)
    ):
        return command_kwargs

    # Regular function/method - check if it has metadata
    return _try_get_command_metadata(func_or_descriptor)


def _check_no_silent_pick(cls: type, name: str) -> None:
    overrides = [
        klass
        for klass in cls.__mro__
        if name in klass.__dict__ and any(name in base.__dict__ for base in klass.__mro__[1:])
    ]
    if not overrides:
        return
    picked = overrides[0]
    unrelated = [klass for klass in overrides[1:] if not issubclass(picked, klass)]
    if unrelated:
        others = ", ".join(klass.__qualname__ for klass in unrelated)
        raise BakebookError(
            f"{cls.__qualname__} gets {name} from {picked.__qualname__}, but {others} "
            f"{'overrides' if len(unrelated) == 1 else 'override'} it too and neither inherits "
            f"from the other: write {name} in {cls.__qualname__}."
        )


def _wrap_undecorated_overrides(cls: type) -> None:
    # super() must meet a decorated method at every level, so each override is wrapped where written
    names = {
        name
        for klass in cls.__mro__
        for name, value in vars(klass).items()
        if hasattr(value, BAKE_REDECORATE)
    }
    for name in names:
        _check_no_silent_pick(cls, name)
        _wrap_overrides_of(cls, name)


def _is_undecorated_override(method: Any) -> bool:
    return isinstance(method, types.FunctionType) and not hasattr(method, BAKE_COMMAND_KWARGS)


def _wrap_overrides_of(cls: type, name: str) -> None:
    redecorate: Any = None
    source: type | None = None
    for klass in reversed(cls.__mro__):
        if name not in klass.__dict__:
            continue
        method = klass.__dict__[name]
        own = getattr(method, BAKE_REDECORATE, None)
        if own is not None:
            wrapped_from = getattr(method, BAKE_REDECORATED_FROM, None)
            _check_same_settings(cls, klass, name, wrapped_from, own, redecorate, source)
            redecorate, source = own, wrapped_from or klass
        elif not _is_undecorated_override(method):
            # a plain command or attribute replaces the decorated method
            redecorate, source = None, None
        elif redecorate is not None:
            wrapped = redecorate(method)
            setattr(wrapped, BAKE_REDECORATED_FROM, source)
            setattr(klass, name, wrapped)


def _check_same_settings(
    cls: type,
    klass: type,
    name: str,
    wrapped_from: type | None,
    own: Any,
    redecorate: Any,
    source: type | None,
) -> None:
    if wrapped_from is None or redecorate is None or own == redecorate:
        return
    raise BakebookError(
        f"{klass.__qualname__}.{name} took its settings from "
        f"{wrapped_from.__qualname__} when it was first registered, but in "
        f"{cls.__qualname__} it overrides {source.__qualname__ if source else '?'}, "
        f"whose settings differ: decorate {klass.__qualname__}.{name} itself."
    )


@dataclass
class CommandGroup:
    """Holds a command group's Typer app."""

    app: typer.Typer

    @property
    def registered_commands(self) -> set[str]:
        return _get_registered_command_names(self.app)


class BakebookMixin(BaseSettings):
    """Base class for Bakebook field bundles — attributes only, nothing else.

    Compose BakebookMixin subclasses before the Bakebook subclasses they
    configure. Unlike plain non-pydantic mixins, this is a real pydantic
    base, so fields resolve on pydantic's supported merge path.

    Recommended usage: attributes only, no methods. Fields, ClassVars, and
    plain class data all work. This keeps bundles simple and avoids the need
    for typed access to base class members (the case methods would hit).
    Use ``Bakebook`` subclasses for methods and ``@command()`` definitions.

    ``model_config`` keys resolve per MRO like every other attribute: a
    mixin listed before the bakebook wins the keys it declares.
    """

    def __init__(self, **kwargs: Any) -> None:
        if not isinstance(self, Bakebook):
            raise TypeError("BakebookMixin can only be used with Bakebook subclasses")
        super().__init__(**kwargs)


def _remerge_private_attributes_mro(cls: type[BaseModel]) -> None:
    """Rebuild ``__private_attributes__`` in MRO order.

    pydantic merges base snapshots in declared order — last base wins,
    inverted vs MRO — dropping overrides on mid-MRO bases
    (https://github.com/pydantic/pydantic/issues/11700; fix deferred to v3).
    Resolution mirrors native attribute lookup: the first MRO class that
    declares the name wins. Declarations create fresh ModelPrivateAttr
    objects, inheritance shares references — identity separates them,
    annotated or not.
    """
    if "__private_attributes__" not in cls.__dict__:
        return

    base_snapshots = [
        base.__dict__["__private_attributes__"]
        for base in cls.__mro__[1:]
        if "__private_attributes__" in base.__dict__
    ]
    if len(base_snapshots) < 2:
        # Single pydantic base: pydantic's own merge is already MRO-correct.
        return

    own = cls.__dict__["__private_attributes__"]

    declarer_snapshot: dict[str, dict[str, Any]] = {}
    for klass in cls.__mro__:
        snap = klass.__dict__.get("__private_attributes__")
        if snap is None:
            continue
        inherited = {
            id(attr)
            for base in klass.__bases__
            for attr in base.__dict__.get("__private_attributes__", {}).values()
        }
        for name, attr in snap.items():
            if name not in declarer_snapshot and id(attr) not in inherited:
                declarer_snapshot[name] = snap

    remerged = dict(own)
    for name, snap in declarer_snapshot.items():
        remerged[name] = snap[name]

    cls.__private_attributes__ = remerged


def _field_merge_lookup(pydantic_bases: list[type[BaseModel]]) -> dict[str, FieldInfo]:
    # pydantic's own merge (collect_model_fields): earliest declared base
    # containing the name wins, inherited copies included.
    lookup: dict[str, FieldInfo] = {}
    for base in reversed(pydantic_bases):
        lookup.update(base.__pydantic_fields__)
    return lookup


def _mro_declarers(
    cls: type[BaseModel],
) -> tuple[dict[str, type[BaseModel]], list[type[BaseModel]]]:
    # get_annotations yields own-body names only, so the first MRO hit is the
    # declarer. Aliases precede their origins in the MRO, hence two passes.
    declarer: dict[str, type[BaseModel]] = {}
    aliases: list[type[BaseModel]] = []
    for klass in cls.__mro__:
        if not issubclass(klass, BaseModel):
            continue
        # Read from __dict__: BaseModel itself carries no generic metadata, and
        # plain attribute lookup raises on metaclass __getattr__.
        if klass.__dict__.get("__pydantic_generic_metadata__", {}).get("origin") is not None:
            aliases.append(klass)
            continue
        for ann_name in get_annotations(klass):
            declarer.setdefault(ann_name, klass)
    return declarer, aliases


def _alias_claims(
    aliases: list[type[BaseModel]], declarer: dict[str, type[BaseModel]]
) -> dict[str, type[BaseModel]]:
    # A parametrized alias (e.g. ``EnvBakebook[SomeEnv]``) re-declares its
    # chain's substituted fields, so it claims those names at its own (earlier)
    # MRO slot — but only where substitution changed the annotation; the rest
    # of its flattened snapshot is inherited copies.
    winner = dict(declarer)
    for alias_cls in aliases:
        for name, alias_field in alias_cls.__pydantic_fields__.items():
            base = declarer.get(name)
            if base is None or winner.get(name) is not base:
                continue  # not declared here, or already claimed by an earlier alias
            if base not in alias_cls.__mro__:
                continue  # parallel branch, not the alias's chain
            base_field = base.__pydantic_fields__.get(name)
            if base_field is None or alias_field.annotation == base_field.annotation:
                continue  # ClassVar declarer, or plain inherited copy
            winner[name] = alias_cls
    return winner


def _fix_field_merge_mro(cls: type[BaseModel]) -> None:
    """Re-resolve inherited fields against the MRO.

    pydantic merges flattened ``__pydantic_fields__`` snapshots in declared
    base order, so a base that merely *inherits* a field shadows a later
    base's override (https://github.com/pydantic/pydantic/issues/13678;
    same declared-order merge family as #11700, no v2 fix planned). Swap the
    MRO-declarer's FieldInfo back in and rebuild the core schema.
    """
    pydantic_bases = [base for base in cls.__bases__ if issubclass(base, BaseModel)]
    if len(pydantic_bases) < 2:
        # Also covers parametrized aliases (``Something[X]``): their single
        # base is the origin, and their field copies carry typevar
        # substitutions invisible to get_annotations.
        return

    lookup = _field_merge_lookup(pydantic_bases)
    declarer, aliases = _mro_declarers(cls)
    winner = _alias_claims(aliases, declarer)

    fixed = False
    for name in lookup:
        expected = winner.get(name)
        if expected is None or expected is cls:
            continue
        expected_field = expected.__pydantic_fields__.get(name)
        if expected_field is None:
            # ClassVar declarer: natively shadows the name, pydantic drops
            # the field too — both resolve to the class attribute.
            continue
        current = cls.__pydantic_fields__.get(name)
        if current is expected_field or current == expected_field:
            # Equal-value copies: branches redeclared identically, or
            # pydantic kept the declarer's entry. FieldInfo equality (not
            # repr) — repr renders every default_factory as "<lambda>",
            # falsely equal.
            continue
        cls.__pydantic_fields__[name] = expected_field
        fixed = True

    if fixed:
        # model_rebuild keeps the swapped entries (it does not re-collect
        # from bases) and regenerates validator + core schema from them.
        cls.model_rebuild(force=True)


def _fix_model_config_mro(cls: type[BaseModel]) -> None:
    """Re-resolve ``model_config`` keys against the MRO.

    pydantic folds base configs in declared-base order — the last base's
    value wins per key, inverted vs MRO — so a mixin's config is shadowed
    by a later base's defaults (https://github.com/pydantic/pydantic/issues/9992;
    v3 fix planned). Resolution mirrors native attribute lookup per key:
    the first MRO class that declares the key wins. A class declares a key
    when its config value differs from the fold of its bases' configs —
    declarations change values, inheritance copies them. A redeclaration
    that keeps the inherited value is invisible to the diff but resolves
    to the same value either way.
    """
    if len([base for base in cls.__bases__ if issubclass(base, BaseModel)]) < 2:
        # Single pydantic base: folding one chain already resolves per key
        # closest-declarer-first, which is the MRO order.
        return

    resolved: dict[str, Any] = {}
    for klass in reversed(cls.__mro__):
        own = klass.__dict__.get("model_config")
        if not isinstance(own, dict):
            continue
        inherited = {
            key: value
            for base in klass.__bases__
            if isinstance(base.__dict__.get("model_config"), dict)
            for key, value in base.__dict__["model_config"].items()
        }
        for key, value in own.items():
            if key in inherited and inherited[key] == value:
                continue
            resolved[key] = value

    if resolved != cls.__dict__.get("model_config"):
        cls.model_config = ConfigDict(**resolved)


def _malformed_variable(
    source: EnvSettingsSource, name: str, field: FieldInfo, prefix: str
) -> str | None:
    value, key, is_complex = source.get_field_value(field, name)
    try:
        source.prepare_field_value(name, field, value, is_complex)
    except ValueError:
        # an alias is the whole name of its variable
        return f"{prefix}{name}" if key == name else key
    return None


class Bakebook(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # a field may hold a secret, and a model validator's error prints every field
        hide_input_in_errors=True,
    )

    bake_log: str = (
        # under the CLI an explicit --bake-log or BAKE_LOG wins over it
        DEFAULT_BAKE_LOG
    )
    bake_log_verbosity: BakeLogVerbosityField = (
        # under the CLI, -v/-vv/-vvv always win over it
        DEFAULT_BAKE_LOG_VERBOSITY
    )
    bake_log_pretty: bool = (
        # unlike bake_log, it wins over the CLI's --log-pretty once lazy_init sets up logging
        DEFAULT_BAKE_LOG_PRETTY
    )

    _app: typer.Typer = PrivateAttr(default_factory=typer.Typer)
    _command_groups: dict[str, CommandGroup] = PrivateAttr(default_factory=dict)
    _group_aliases: dict[str, str] = PrivateAttr(default_factory=dict)
    __exclude_command_methods__: ClassVar[list[str]] = (
        # Method names to exclude from command registration.
        # Subclasses override this to prevent inherited methods from being
        # registered as commands. Uses method names, not command names.
        []
    )

    _lazy_init_done: bool = PrivateAttr(default=False)  # NOSONAR
    _lazy_init_outermost: Callable[..., None] | None = PrivateAttr(default=None)

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls._guard_lazy_init()
        # The merged snapshot is born before type.__new__ (pydantic injects it
        # into the namespace), making this the earliest correctable point. Keep
        # this write early: later placement leaves a window where pydantic
        # internals could read the uncorrected merge.
        _remerge_private_attributes_mro(cls)

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        # Field snapshots are collected after type.__new__ (too early for
        # __init_subclass__), making this the earliest fixable point. Not
        # re-run by model_rebuild, so forward-ref-incomplete classes escape.
        _fix_model_config_mro(cls)
        _fix_field_merge_mro(cls)

    @field_validator("bake_log")
    @classmethod
    def _validate_bake_log(cls, v: str) -> str:
        from bake.bakebook.utils import parse_bake_log, serialize_bake_log

        return serialize_bake_log(parse_bake_log(v))

    @property
    def _registered_commands(self) -> set[str]:
        return _get_registered_command_names(self._app)

    @property
    def ctx(self) -> Context:

        ctx = get_current_context(silent=True)
        if ctx is None:
            raise ContextNotAvailableError(
                "Command context not available - "
                "this method must be called from within a bake command"
            )
        if not isinstance(ctx, Context):
            raise ContextNotAvailableError(f"Expected {Context}, got {type(ctx)}")
        return ctx

    def __init__(self, **kwargs: Any) -> None:
        try:
            super().__init__(**kwargs)
        except (ValidationError, SettingsError) as exc:
            if variables := self._invalid_variables(exc, given=kwargs):
                exc.add_note(f"Environment variable: {', '.join(variables)}")
            raise
        self._register_marked_methods()
        self._run_init_steps()

    @classmethod
    def _invalid_variables(
        cls, exc: ValidationError | SettingsError, given: Mapping[str, Any]
    ) -> list[str]:
        prefix = cls.model_config.get("env_prefix", "")
        env_file = given.get("_env_file", cls.model_config.get("env_file"))
        sources = [EnvSettingsSource(cls), DotEnvSettingsSource(cls, env_file=env_file)]
        if isinstance(exc, SettingsError):
            variables = [
                variable
                for name, field in cls.model_fields.items()
                for source in sources
                if (variable := _malformed_variable(source, name, field, prefix)) is not None
            ]
            return cls._as_written(dict.fromkeys(variables))
        read = {name for source in sources for name in source()}
        names = dict.fromkeys(
            error["loc"][0]
            for error in exc.errors()
            # a missing field may be one no variable can set, as an EnvBakebook's env
            if error["loc"] and error["type"] != "missing"
        )
        variables = [
            f"{prefix}{name}"
            for name in names
            # an error on an aliased field already names its variable
            if name in read
            and name not in given
            and (field := cls.model_fields.get(str(name))) is not None
            and field.validation_alias is None
        ]
        return cls._as_written(variables)

    @classmethod
    def _as_written(cls, variables: Iterable[str]) -> list[str]:
        is_exact = cls.model_config.get("case_sensitive", False)
        return [variable if is_exact else variable.upper() for variable in variables]

    def _get_command_kwargs(self, method: CommandFunction) -> CommandKwargs | None:
        """Get command kwargs from a method, static method, or class method."""
        # Get the underlying function
        func = method.__func__ if isinstance(method, types.MethodType) else method

        # Direct check on the function itself
        if command_kwargs := _try_get_command_metadata(func):
            return command_kwargs

        # Search through MRO for inherited commands
        method_name = method.__name__
        for base in self.__class__.__mro__:
            if hasattr(base, method_name) and (
                command_kwargs := _get_command_kwargs_from_class(base, method_name)
            ):
                return command_kwargs

        return None

    def _get_bound_method(self, name: str) -> CommandFunction | None:
        """Get a bound method, static method, or class method by name."""
        if isinstance(getattr_static(self, name, None), (property, cached_property)):
            return None
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    category=PydanticDeprecationWarning,
                    message=".*is deprecated.*",
                )
                obj = getattr(self, name)
                # Accept regular methods, static methods, and class methods
                if isinstance(obj, (types.MethodType, types.FunctionType)):
                    return obj
        except Exception:
            pass
        return None

    def _register_marked_methods(self) -> None:
        _wrap_undecorated_overrides(type(self))
        excluded = set(self.__class__.__exclude_command_methods__)
        logger.debug("Excluding %d methods: %s", len(excluded), excluded)

        to_register: list[tuple[CommandFunction, CommandKwargs]] = []
        matched: set[str] = set()
        for name in dir(self):
            bound_method = self._get_bound_method(name)
            if bound_method is None:
                continue

            cmd_kwargs = self._get_command_kwargs(bound_method)
            if not cmd_kwargs:
                continue
            if name in excluded:
                matched.add(name)
                continue
            to_register.append((bound_method, cmd_kwargs))

        unmatched = [
            name for name in self.__class__.__exclude_command_methods__ if name not in matched
        ]
        if unmatched:
            entries = ", ".join(repr(name) for name in unmatched)
            raise BakebookError(
                f"{self.__class__.__name__}.__exclude_command_methods__: {entries} matches no "
                "command method (list method names like test_all, not command names like test-all)"
            )

        for bound_method, cmd_kwargs in to_register:
            self._register_command(bound_method, cmd_kwargs)

    def _register_command(self, method: CommandFunction, cmd_kwargs: CommandKwargs) -> None:
        cmd_name = cmd_kwargs.name or get_command_name(method.__name__)

        if cmd_kwargs.group_name:
            self._register_grouped_command(method=method, cmd_kwargs=cmd_kwargs, cmd_name=cmd_name)
        else:
            self._register_app_command(method=method, cmd_kwargs=cmd_kwargs, cmd_name=cmd_name)

    def _register_grouped_command(
        self, method: CommandFunction, cmd_kwargs: CommandKwargs, cmd_name: str
    ) -> None:
        assert cmd_kwargs.group_name is not None  # Type narrowing
        group = self._get_or_create_group(cmd_kwargs.group_name)
        if cmd_name in group.registered_commands:
            raise CommandConflictError(
                f"Cannot register command '{cmd_name}' in group '{cmd_kwargs.group_name}': "
                f"a command with this name already exists in the group"
            )
        group.app.command(**cmd_kwargs.to_typer_kwargs())(self._lazy_init_first(method))

    def _register_app_command(
        self, method: CommandFunction, cmd_kwargs: CommandKwargs, cmd_name: str
    ) -> None:
        if cmd_name in self._command_groups:
            raise CommandConflictError(
                f"Cannot register command '{cmd_name}': "
                f"a command group with this name already exists"
            )
        if cmd_name in self._group_aliases:
            raise CommandConflictError(
                f"Cannot register command '{cmd_name}': "
                f"it is an alias of group '{self._group_aliases[cmd_name]}'"
            )
        if cmd_name in self._registered_commands:
            raise CommandConflictError(
                f"Cannot register command '{cmd_name}': a command with this name already exists"
            )
        self._app.command(**cmd_kwargs.to_typer_kwargs())(self._lazy_init_first(method))

    def _get_or_create_group(self, name: str) -> CommandGroup:
        """Get existing command group or create with config from get_group_kwargs()."""
        if name not in self._command_groups:
            # Check for conflict with existing command
            if name in self._registered_commands:
                raise CommandConflictError(
                    f"Cannot create command group '{name}': a command with this name already exists"
                )
            if name in self._group_aliases:
                raise CommandConflictError(
                    f"Cannot create command group '{name}': "
                    f"it is an alias of group '{self._group_aliases[name]}'"
                )
            group_kwargs = self.get_group_kwargs().get(name, GroupKwargs())
            for alias in group_kwargs.aliases:
                self._check_group_alias(name, alias)

            app = typer.Typer()
            self._app.add_typer(app, name=name, **group_kwargs.to_typer_kwargs())
            for alias in group_kwargs.aliases:
                self._app.add_typer(app, name=alias, hidden=True)
                self._group_aliases[alias] = name
            self._command_groups[name] = CommandGroup(app=app)
        return self._command_groups[name]

    def _check_group_alias(self, name: str, alias: str) -> None:
        prefix = f"Cannot add alias '{alias}' to command group '{name}'"
        if alias in self._registered_commands:
            raise CommandConflictError(f"{prefix}: a command with this name already exists")
        if alias in self._command_groups or alias == name:
            raise CommandConflictError(f"{prefix}: a command group with this name already exists")
        if alias in self._group_aliases:
            raise CommandConflictError(
                f"{prefix}: it is already an alias of group '{self._group_aliases[alias]}'"
            )

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        """Override to configure command groups. Key is group name."""
        return {}

    def get_bake_log_thread_local_context(self) -> dict[str, ContextVar[Any]]:
        """Override to inject ContextVars into bake's logger output."""
        return {}

    def get_init_steps(self) -> "Steps[InitStep]":
        from bake.steps.init import base_init_steps  # pre-3.15-lazy

        return base_init_steps()

    def get_lazy_init_steps(self) -> "Steps[InitStep]":
        from bake.steps.init import base_lazy_init_steps  # pre-3.15-lazy

        return base_lazy_init_steps(self.setup_logging)

    @classmethod
    def _overrides(cls, hook: str) -> bool:
        return getattr(cls, hook) is not getattr(Bakebook, hook)

    def _run_init_steps(self) -> None:
        if not self._overrides("get_init_steps"):
            return
        from bake.steps.init import run_init_steps  # pre-3.15-lazy

        run_init_steps(self.get_init_steps())

    def _lazy_init_first(self, command: Callable[..., Any]) -> Callable[..., Any]:
        is_method = isinstance(command, types.MethodType)
        function = command.__func__ if is_method else command

        @functools.wraps(function)
        def run(*args: Any, **kwargs: Any) -> Any:
            self.lazy_init()
            return function(*args, **kwargs)

        # bound, so the signature typer reads drops self as it does for the method
        return types.MethodType(run, command.__self__) if is_method else run

    def lazy_init(self) -> None:
        if not self._overrides("get_lazy_init_steps"):
            self.setup_logging()
            return
        from bake.steps.init import run_lazy_init_steps  # pre-3.15-lazy

        run_lazy_init_steps(self.get_lazy_init_steps())

    @classmethod
    def _guard_lazy_init(cls) -> None:
        lazy_init = cls.lazy_init
        if getattr(lazy_init, BAKE_LAZY_INIT_GUARD, False):
            return

        @functools.wraps(lazy_init)
        def lazy_init_once(self: "Bakebook") -> None:
            self._run_lazy_init_once(lazy_init_once, lazy_init)

        setattr(lazy_init_once, BAKE_LAZY_INIT_GUARD, True)
        cls.lazy_init = lazy_init_once  # ty: ignore[invalid-assignment]

    def _run_lazy_init_once(
        self, guarded: Callable[..., None], lazy_init: Callable[["Bakebook"], None]
    ) -> None:
        outermost = self._lazy_init_outermost
        if self._lazy_init_done or guarded is outermost:
            return
        if outermost is not None:
            # a parent's lazy_init reached through super()
            lazy_init(self)
            return
        self._lazy_init_outermost = guarded
        try:
            lazy_init(self)
        finally:
            self._lazy_init_outermost = None
        self._lazy_init_done = True

    def setup_logging(self) -> None:
        bake_settings.setup_bake_logging(
            bake_log=self.bake_log,
            verbosity=self.bake_log_verbosity,
            bake_log_pretty=self.bake_log_pretty,
            thread_local_context=self.get_bake_log_thread_local_context(),
        )

    def command(
        self,
        name: str | None = None,
        *,
        cls: type[TyperCommand] | None = None,
        context_settings: dict[Any, Any] | None = None,
        help: str | None = None,
        epilog: str | None = None,
        short_help: str | None = None,
        options_metavar: str | None = None,
        add_help_option: bool = True,
        no_args_is_help: bool = False,
        hidden: bool = False,
        deprecated: bool = False,
        rich_help_panel: str | None = Default(None),
    ) -> Callable[[CommandFunctionType], CommandFunctionType]:
        if cls is None:
            cls = BakeCommand

        register = self._app.command(
            name=name,
            cls=cls,
            context_settings=context_settings,
            help=help,
            epilog=epilog,
            short_help=short_help,
            options_metavar=options_metavar,
            add_help_option=add_help_option,
            no_args_is_help=no_args_is_help,
            hidden=hidden,
            deprecated=deprecated,
            rich_help_panel=rich_help_panel,
        )

        def decorator(f: CommandFunctionType) -> CommandFunctionType:
            register(self._lazy_init_first(f))
            return f

        return decorator


Bakebook._guard_lazy_init()
