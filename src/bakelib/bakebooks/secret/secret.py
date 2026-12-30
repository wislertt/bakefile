import sys
import time
from collections import Counter
from collections.abc import Callable, Generator, Iterable, Mapping
from concurrent.futures import Future
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import partial
from itertools import takewhile
from typing import Annotated, Any

import typer
from pydantic import PrivateAttr
from rich.text import Text
from typing_extensions import TypedDict

from bake import Bakebook, GroupKwargs, command, console
from bake._typer_compat import Abort, ClickContext, UsageError
from bake.cli.common.context import BakeCommand
from bake.ui.look import RowStatus, result_line
from bake.ui.run.step import current_step
from bake.ui.run.waiting import Call, call_together, waiting
from bake.utils.exceptions import BakebookError
from bakelib.bakebooks.secret._output import (
    echo_commands,
    echo_failure,
    echo_warning,
    error_details,
)
from bakelib.refreshable_cache import (
    FetchDeclinedError,
    FetchFn,
    KeyringCache,
    MemoryCache,
    NullFetchFn,
    RefreshableCache,
    RefreshableCacheRegistry,
    SecretError,
    UserInputFetchFn,
)
from bakelib.refreshable_cache import utils as cache_utils
from bakelib.refreshable_cache.cache import EntryStatus
from bakelib.refreshable_cache.fnox import (
    DeclaredFnoxFetchFn,
    FnoxFetchFn,
    SeedSecretFetchFn,
)
from bakelib.refreshable_cache.registry import CacheMode, KeysFailedError

SECRET_GROUP = "secret"
REMOVED_REGISTRY_ATTRIBUTE = "_cache_registry_cls"

NO_TRACKED_SECRETS = "No tracked secrets."
NOT_SAVED = "not saved"
NOT_SAVED_YET = "not saved yet"
SECRET_KEY_HELP = "Secret key"
MEMORY_MODE = "BAKE_SECRET_CACHE_MODE is `memory`, so bake saves no secret on this machine"
HOW_TO_SAVE = "To use saved values, set BAKE_SECRET_CACHE_MODE to `persistent`."


class _Deletion(StrEnum):
    NOT_DELETED = "not deleted"
    DELETED = "deleted"
    MAY_HAVE_BEEN_DELETED = "may have been deleted"
    WOULD_DELETE = "would delete"
    ABSENT = NOT_SAVED


_DELETION_COUNTS: dict[_Deletion, str] = {
    _Deletion.NOT_DELETED: "{} not deleted",
    _Deletion.DELETED: "{} deleted",
    _Deletion.MAY_HAVE_BEEN_DELETED: "{} may have been deleted",
    _Deletion.WOULD_DELETE: "would delete {}",
    _Deletion.ABSENT: "{} not saved",
}
_DELETION_STATUSES: dict[_Deletion, console.LineStatus] = {
    _Deletion.WOULD_DELETE: "planned",
    _Deletion.ABSENT: "skipped",
}


def _total_status(*, failed: bool, planned: bool, done: bool) -> console.LineStatus:
    if failed:
        return "failed"
    if planned:
        return "planned"
    return "passed" if done else "skipped"


MAX_FETCHES_AT_ONCE = 4

STORE_ALSO_FAILED = "The store also failed: "
COPY_UNCHANGED = "Any saved copy is unchanged."


class _RefreshOutcome(StrEnum):
    REFRESHED = "refreshed"
    FETCHED = "fetched, not saved"
    WOULD_REFRESH = "would refresh"
    WOULD_FETCH = "would fetch, not save"
    KEPT = "kept"
    NOT_REFRESHED = "not refreshed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


_REFRESH_COUNTS: dict[_RefreshOutcome, str] = {
    _RefreshOutcome.REFRESHED: "{} refreshed",
    _RefreshOutcome.FETCHED: "{} fetched and not saved",
    _RefreshOutcome.WOULD_REFRESH: "would refresh {}",
    _RefreshOutcome.WOULD_FETCH: "would fetch {} and save nothing",
    _RefreshOutcome.KEPT: "{} kept",
    _RefreshOutcome.NOT_REFRESHED: "{} not refreshed",
    _RefreshOutcome.FAILED: "{} failed",
    _RefreshOutcome.INTERRUPTED: "{} interrupted",
}


def removed_type_parameter_error(cls: type) -> BakebookError:
    name = cls.__name__
    return BakebookError(
        f"`{name}` no longer takes a type parameter, since every secret is text. Remove the "
        f"square brackets after `{name}`, as in `class MyBakebook({name})`."
    )


def _could_not(action: str, key: str) -> str:
    return f"Could not {action} '{key}': "


def _error_without_text(action: str, key: str, error: Exception) -> SecretError:
    # the text of a foreign error may hold a secret value
    return SecretError(f"{_could_not(action, key)}{type(error).__name__}")


def _stop_if_interrupted() -> None:
    # a parallel step runs in a thread, which gets no KeyboardInterrupt of its own
    step = current_step()
    if step is not None and step.window is not None and step.window.interrupted:
        raise KeyboardInterrupt


_Seeds = Mapping[str, str | None]


def _outcome_of(read_seeds: Callable[[], _Seeds]) -> Future[_Seeds]:
    outcome: Future[_Seeds] = Future()
    try:
        outcome.set_result(read_seeds())
    except Abort:
        raise
    # the future raises it again in the thread that reads the result
    except (Exception, SystemExit) as e:  # NOSONAR
        outcome.set_exception(e)
    return outcome


@dataclass(slots=True)
class _RefreshReport:
    name_width: int
    is_bare: bool
    saves: bool = True
    stderr: bool = True
    counts: Counter[_RefreshOutcome] = field(default_factory=Counter)
    failures: dict[str, SecretError] = field(default_factory=dict)
    told_advice: set[str] = field(default_factory=set)
    started: float = field(default_factory=time.monotonic)
    ended_keys: set[str] = field(default_factory=set)
    fetched_keys: set[str] = field(default_factory=set)
    # the key whose save has started and not ended
    saving: str | None = None
    # one of several stores may have taken the value
    has_failed_save: bool = False

    def is_failure(self, error: SecretError) -> bool:
        return self._as_declined(error) is None

    def _as_declined(self, error: SecretError) -> FetchDeclinedError | None:
        return error if self.is_bare and isinstance(error, FetchDeclinedError) else None

    def _end_key(self, key: str) -> None:
        self.ended_keys.add(key)
        self.saving = None

    @contextmanager
    def while_saving(self, key: str) -> Generator[None]:
        _stop_if_interrupted()
        self.saving = key
        try:
            yield
        except Exception:
            self.has_failed_save = True
            raise

    def echo_refreshed(self, key: str, seconds: float | None) -> None:
        outcome = _RefreshOutcome.REFRESHED if self.saves else _RefreshOutcome.FETCHED
        self.counts[outcome] += 1
        self._end_key(key)
        console.row(key, outcome, seconds=seconds, name_width=self.name_width, stderr=self.stderr)

    def echo_would_refresh(self, key: str, store: str) -> None:
        outcome = _RefreshOutcome.WOULD_REFRESH if self.saves else _RefreshOutcome.WOULD_FETCH
        self.counts[outcome] += 1
        note = f"{outcome} in {store}" if self.saves else outcome
        console.row(key, note, status="planned", name_width=self.name_width, stderr=self.stderr)

    def echo_error(self, key: str, error: SecretError, seconds: float | None = None) -> None:
        fetch_failed = key in self.fetched_keys and self.saving != key
        self._end_key(key)
        if declined := self._as_declined(error):
            self._echo_declined(key, declined)
            return
        self.counts[_RefreshOutcome.FAILED] += 1
        self.failures[key] = error
        advice = error_details(error)[len(error.reason.splitlines()) :]
        declined_by_name = isinstance(error, FetchDeclinedError)
        if fetch_failed and not declined_by_name:
            advice.append(COPY_UNCHANGED)
        echo_failure(
            key,
            _RefreshOutcome.NOT_REFRESHED if declined_by_name else _RefreshOutcome.FAILED,
            [self._reason(key, error), *self._untold(advice)],
            seconds=None if declined_by_name else seconds,
            name_width=self.name_width,
        )

    def echo_interrupted(self, key: str, seconds: float | None) -> None:
        self.counts[_RefreshOutcome.INTERRUPTED] += 1
        self.ended_keys.add(key)
        echo_failure(key, _RefreshOutcome.INTERRUPTED, seconds=seconds, name_width=self.name_width)

    def echo_unfinished(
        self,
        keys: Iterable[str],
        calls: Mapping[str, Call[str | None]],
        refused: Mapping[str, SecretError],
    ) -> None:
        saving = self.saving
        for key in keys:
            if key in self.ended_keys:
                continue
            if key in refused:
                self.echo_error(key, refused[key])
            else:
                self.echo_interrupted(key, calls[key].seconds if key in calls else None)
        if saving and self.saves:
            self.echo_end(f"{saving} may have been saved")
        elif self.counts[_RefreshOutcome.REFRESHED] or self.has_failed_save:
            self.echo_end()
        else:
            self.echo_end("nothing saved")

    def _echo_declined(self, key: str, error: FetchDeclinedError) -> None:
        is_kept = error.stored and not error.expired
        self.counts[_RefreshOutcome.KEPT if is_kept else _RefreshOutcome.NOT_REFRESHED] += 1
        told = [part for part in (error.advice, error.hint) if part]
        hints = self._untold("\n".join(told).splitlines())
        causes = "; ".join(error.store_causes)
        details = [f"The store cannot be read. {causes}"] if causes else []
        status: RowStatus = "warned"
        if is_kept:
            state = "kept, nothing fetched"
        elif causes or error.expired:
            state = _RefreshOutcome.NOT_REFRESHED
        else:
            status, state = "skipped", "not refreshed, nothing saved"
        row = result_line(key, name_width=self.name_width, status=status, state=state)
        echo_warning(
            [row],
            [*details, *hints],
            annotation="\n".join([f"{key}: {state}", *details, *hints]),
        )

    def _reason(self, key: str, error: SecretError) -> str:
        reason = error.reason
        for said_by_the_row in (
            f"fnox get {key} failed: ",
            _could_not("refresh", key),
            f"Secret '{key}' not refreshed: ",
        ):
            reason = reason.removeprefix(said_by_the_row)
        return reason

    def _untold(self, lines: Iterable[str]) -> list[str]:
        new = [
            line
            for line in dict.fromkeys(lines)
            if line not in self.told_advice or line.startswith(STORE_ALSO_FAILED)
        ]
        self.told_advice.update(new)
        return new

    def echo_end(self, note: str = "") -> None:
        if self.is_bare:
            done = self.counts[_RefreshOutcome.REFRESHED] or self.counts[_RefreshOutcome.FETCHED]
            planned = _RefreshOutcome.WOULD_REFRESH if self.saves else _RefreshOutcome.WOULD_FETCH
            counted = [
                text.format(self.counts[outcome])
                for outcome, text in _REFRESH_COUNTS.items()
                if self.counts[outcome]
            ]
            console.total(
                "refresh",
                ", ".join([*counted, note] if note else counted),
                status=_total_status(
                    failed=bool(self.failures or self.counts[_RefreshOutcome.INTERRUPTED]),
                    planned=bool(self.counts[planned]),
                    done=bool(done),
                ),
                seconds=time.monotonic() - self.started if self.stderr else None,
                stderr=self.stderr,
            )
        if not self.saves:
            console.details([f"{MEMORY_MODE}.", HOW_TO_SAVE])
        echo_commands(c for error in self.failures.values() for c in error.debug_commands)

    def raise_failures(self) -> None:
        if not self.failures:
            return
        if self.is_bare:
            tried = sum(self.counts.values())
            summary = f"Could not refresh {len(self.failures)} of {tried} secrets."
            error: SecretError = KeysFailedError(summary, self.failures)
        else:
            (error,) = self.failures.values()
        error.already_shown = True
        raise error


class _ListRow(TypedDict):
    exit_code: int
    status: RowStatus
    state: str
    note: str


def _mask(value: str | None) -> None:
    if value:
        console.github_action_add_mask(value)


class _SetCommand(BakeCommand):
    ignore_unknown_options = True
    allow_extra_args = True

    def parse_args(self, ctx: ClickContext, args: list[str]) -> list[str]:
        rest = super().parse_args(ctx, args)
        if ctx.resilient_parsing:
            return rest
        key = ctx.params.get("key") or ""
        # the parser's own errors would repeat the value
        if rest or "=" in key or key.startswith("-"):
            raise UsageError(
                "A value on the command line lands in the shell history, so `set` takes none. "
                "Run `bake secret set KEY` and type the value, or pipe it in: "
                "`some-command | bake secret set KEY`.",
                ctx=ctx,
            )
        return rest


def _read_value(key: str) -> str:
    if cache_utils.can_prompt():
        return cache_utils.ask_hidden(key, f"Value of {key}")
    if sys.stdin is None:
        return ""
    # bytes, since text mode turns each \r\n of the value into \n
    value = cache_utils.decode_value(key, sys.stdin.buffer.read(), "stdin")
    return value.removesuffix("\r\n" if value.endswith("\r\n") else "\n")


def _name_shared_place_once(causes: list[str]) -> list[str]:
    places = zip(*(cause.split(": ")[:-1] for cause in causes), strict=False)
    shared = "".join(f"{place[0]}: " for place in takewhile(lambda p: len(set(p)) == 1, places))
    if len(causes) < 2 or not shared:
        return causes
    return [shared.rstrip(), *(f"  {cause.removeprefix(shared)}" for cause in causes)]


class SecretUtils(Bakebook):
    bake_secret_cache_mode: CacheMode = "persistent"

    _vault: RefreshableCacheRegistry[str | None] | None = PrivateAttr(default=None)

    def __class_getitem__(cls, typevar_values: Any) -> Any:
        if cls is SecretUtils:
            raise removed_type_parameter_error(cls)
        return super().__class_getitem__(typevar_values)

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        # pydantic's metaclass answers hasattr for private attributes too
        if hasattr(cls, REMOVED_REGISTRY_ATTRIBUTE):
            raise BakebookError(
                f"{cls.__qualname__} sets `{REMOVED_REGISTRY_ATTRIBUTE}`, which was removed. "
                "To store secrets with fnox, mix in `FnoxSpace`. To keep tests off the keyring, "
                "set PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring."
            )

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return ()

    def get_secret_namespace(self) -> str:
        return "bakebook"

    def vault(self) -> RefreshableCacheRegistry[str | None]:
        if self._vault is None:
            vault = self._build_registry()
            vault.on_value = _mask
            for fetch_fn in self.get_secret_fetch_fns():
                vault.insert_cache(fetch_fn.key, fetch_fn=fetch_fn)
            self._vault = vault
        return self._vault

    def _build_registry(self) -> RefreshableCacheRegistry[str | None]:
        return RefreshableCacheRegistry(
            namespace=self.get_secret_namespace(),
            backends=[MemoryCache, KeyringCache],
            cache_mode=self.bake_secret_cache_mode,
        )

    def _saves_secrets(self) -> bool:
        return self.bake_secret_cache_mode != "memory"

    def _require_saving(self, action: str) -> None:
        if not self._saves_secrets():
            raise SecretError(f"Could not {action}: {MEMORY_MODE}.", hint=HOW_TO_SAVE)

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        group_kwargs = super().get_group_kwargs()
        group_kwargs[SECRET_GROUP] = GroupKwargs(
            help="Secrets saved on this machine. bake never changes a remote."
        )
        return group_kwargs

    @command(
        name="list",
        group_name=SECRET_GROUP,
        help="List each tracked secret and what the store holds for it",
    )
    def secret_list(self) -> None:
        vault = self.vault()
        keys = sorted(vault.list_cache_keys())
        if not keys:
            console.echo(NO_TRACKED_SECRETS)
            return

        statuses = {key: vault.get_cache(key).status() for key in keys}
        rows = {key: self._list_row(key, status) for key, status in statuses.items()}
        store_causes = list(
            dict.fromkeys(c for s in statuses.values() for c in s.unreadable_causes)
        )
        causes = _name_shared_place_once(store_causes)
        unreadable = [key for key, row in rows.items() if row["exit_code"]]
        name_width = max(map(len, keys))
        for key, row in rows.items():
            console.text(self._list_line(key, row, name_width), stderr=False)
            if unreadable and key == unreadable[-1]:
                console.details(causes)
        if not causes:
            console.details(self._where_values_are_kept(keys[0]))
            return
        if not unreadable:
            key = next(key for key, status in statuses.items() if status.unreadable_causes)
            echo_failure(self._store_name(key), "cannot be read", causes)
        error = SecretError("; ".join(store_causes), store_causes=store_causes)
        error.already_shown = True
        raise error

    def _where_values_are_kept(self, key: str) -> list[str]:
        if self._saves_secrets():
            return [f"Values are kept in {self._store_name(key)} on this machine."]
        return [f"{MEMORY_MODE}.", HOW_TO_SAVE]

    def _store_name(self, key: str) -> str:
        try:
            return self.vault().get_cache(key).store_name()
        except SecretError:
            return "store"

    def _list_row(self, key: str, status: EntryStatus) -> _ListRow:
        if ready := self._ready_state(key, status):
            state, note = ready
            return _ListRow(exit_code=0, status="passed", state=state, note=note)
        if status.unreadable_causes:
            return _ListRow(exit_code=1, status="passed", state="cannot be read", note="")
        state, note = self._missing_state(key)
        return _ListRow(exit_code=0, status="skipped", state=state, note=note)

    def _list_line(self, key: str, row: _ListRow, name_width: int) -> Text:
        line = result_line(
            key, row["exit_code"], status=row["status"], state=row["state"], name_width=name_width
        )
        if row["note"]:
            line.append(f", {row['note']}", style="dim")
        return line

    def _ready_state(self, key: str, status: EntryStatus) -> tuple[str, str] | None:
        _ = key
        if not status.stored:
            return None
        if not self._saves_secrets():
            return "in memory until this run ends", ""
        # `set` may have replaced a fetched value, so a fetched key's row names no source
        return "saved on this machine", "set by you" if status.typed else ""

    def _missing_state(self, key: str) -> tuple[str, str]:
        fetch_fn = self.vault().get_cache(key)._fetch_fn
        if not self._saves_secrets():
            return self._missing_state_in_memory(key, fetch_fn)
        match fetch_fn:
            case SeedSecretFetchFn():
                return NOT_SAVED, "run `bake setup-fnox`"
            case NullFetchFn():
                return NOT_SAVED, f"run `bake secret set {key}`"
            case UserInputFetchFn() if cache_utils.exported_value(key):
                return NOT_SAVED_YET, "bake takes it from the environment on first use"
            case UserInputFetchFn():
                return NOT_SAVED_YET, "bake asks you for it on first use"
            case _:
                return NOT_SAVED_YET, "bake fetches it on first use"

    def _missing_state_in_memory(self, key: str, fetch_fn: object) -> tuple[str, str]:
        match fetch_fn:
            case SeedSecretFetchFn():
                return "not set", f"export {key}"
            case NullFetchFn():
                return "not set", "bake has nowhere to fetch it from"
            case UserInputFetchFn() if cache_utils.exported_value(key):
                how = "takes it from the environment"
            case UserInputFetchFn():
                how = "asks you for it"
            case _:
                how = "fetches it"
        return NOT_SAVED, f"bake {how} on each run that needs it"

    def get_secret(self, key: str) -> str | None:
        self._require_tracked_key(key)
        needed = (key, *self._keys_a_fetch_needs())
        try:
            value = self.vault().get(key)
        except SecretError as e:
            error = self._with_store_cause(e, needed)
            if error is e:
                raise
            raise error from e
        if value == "":
            seen = RefreshableCache._warned_causes
            error = cache_utils.empty_in_remote_error(key, store_causes=seen)
            raise self._with_store_cause(error, needed)
        if value is None and self.vault().get_cache(key).status().typed:
            causes = self._unreadable_store_causes(needed)
            if causes:
                raise SecretError("; ".join(causes), store_causes=causes)
        return value

    def _keys_a_fetch_needs(self) -> tuple[str, ...]:
        return ()

    def _unreadable_store_causes(self, keys: Iterable[str]) -> list[str]:
        vault = self.vault()
        causes = [
            cause
            for key in dict.fromkeys(keys)
            if key in vault
            for cause in vault.get_cache(key).status().unreadable_causes
        ]
        return list(dict.fromkeys(causes))

    def _with_store_cause(self, error: SecretError, keys: Iterable[str]) -> SecretError:
        causes = self._unreadable_store_causes(keys)
        if not causes:
            return error
        if self._unreadable_store_causes(self._keys_a_fetch_needs()):
            error = error.without_hint()
        unnamed = [
            cause
            for cause in causes
            # a cause is the cache's name, then its reason
            if cause not in error.store_causes and cause.partition(": ")[2] != error.reason
        ]
        if not unnamed:
            return error
        reason = "; ".join(unnamed)
        store_causes = [*error.store_causes, *unnamed]
        if isinstance(error, FetchDeclinedError):
            return SecretError(reason, store_causes=store_causes)
        advice = [part for part in (error.advice, error.hint) if part]
        with_cause = SecretError(
            error.reason,
            advice="\n".join([*advice, f"{STORE_ALSO_FAILED}{reason}"]),
            how_to_see_why=error.how_to_see_why,
            store_causes=store_causes,
        )
        with_cause.debug_commands = error.debug_commands
        return with_cause

    def _require_tracked_key(self, key: str) -> None:
        if key not in self.vault():
            msg = f"Secret key '{key}' not tracked. Run `bake secret list` to see tracked keys."
            raise SecretError(msg)

    @command(
        name="get",
        group_name=SECRET_GROUP,
        help="Print the exact value of a secret, from the store or freshly fetched.",
    )
    def secret_get(
        self,
        key: Annotated[str, typer.Argument(help=SECRET_KEY_HELP)],
    ) -> None:
        self._require_tracked_key(key)
        if self.ctx.dry_run:
            try:
                would = self._what_get_would_do(key)
            except SecretError as e:
                raise self._with_store_cause(e, (key, *self._keys_a_fetch_needs())) from None
            if would is None:
                self._value_or_error(key)
            else:
                # stdout is for the value alone
                console.info(would, stderr=True, soft_wrap=True, **console.VERBATIM)
            return
        command = self._fnox_command(key)
        spinner = partial(waiting, key, command, start_row=False, result_row=False)
        started = time.monotonic()
        try:
            with self._while_fetching(key, spinner if command else nullcontext):
                value = self._value_or_error(key)
        except KeyboardInterrupt:
            echo_failure(key, "interrupted", seconds=time.monotonic() - started)
            raise
        # bytes, since text loses its colour codes in a pipe and gets \r\n line ends on Windows
        typer.echo(value.encode())

    def _what_get_would_do(self, key: str) -> str | None:
        cache = self.vault().get_cache(key)
        if cache.has_value():
            return f"Would print {key} from {cache.store_name()}"
        if cache.can_fetch():
            cache.check_fetch()
            if not self._saves_secrets():
                return f"Would fetch {key} and print it, and save nothing"
            return f"Would fetch {key}, save it in {cache.store_name()} and print it"
        return None

    def _value_or_error(self, key: str) -> str:
        value = None
        error = None
        try:
            value = self.get_secret(key)
        except (SecretError, Abort):
            raise
        except Exception as e:
            error = _error_without_text("get", key, e)
        if not value:
            if error is None:
                message, hint = f"Secret '{key}' not found.", None
                if self.vault().get_cache(key).can_fetch():
                    message = (
                        f"Secret '{key}' not found: its fetch returned no value. "
                        f"Give it a value in the remote, then run `bake secret get {key}` again."
                    )
                elif self._saves_secrets():
                    hint = f"Run `bake secret set {key}` to save a value."
                else:
                    hint = f"{MEMORY_MODE} and reads none. {HOW_TO_SAVE}"
                seen = RefreshableCache._warned_causes
                error = SecretError(message, hint=hint, store_causes=seen)
            raise self._with_store_cause(error, (key, *self._keys_a_fetch_needs()))
        return value

    @command(
        name="set",
        group_name=SECRET_GROUP,
        cls=_SetCommand,
        help="Save a value on this machine only. The remote is never changed.",
    )
    def secret_set(
        self,
        key: Annotated[str, typer.Argument(help=SECRET_KEY_HELP)],
    ) -> None:
        self._require_saving(f"save '{key}'")
        self._require_tracked_key(key)
        self.vault().get_cache(key).check_usable("save")
        if self.ctx.dry_run:
            self.vault().get_cache(key).check_can_write("save")
            note = f"would save in {self._store_on_this_machine(key)}"
            console.row(key, note, status="planned", stderr=False)
            return
        value = _read_value(key)
        if not value.strip() and not cache_utils.can_prompt():
            hint = (
                f"Pipe the value in, as in `some-command | bake secret set {key}`, "
                "or run this command in a terminal."
            )
            raise cache_utils.empty_value_error(key, hint=hint)
        self.vault().set(key, value if value.strip() else "")
        saved = f"saved in {self._store_on_this_machine(key)}"
        console.row(key, saved)
        console.details(self._saved_notes(key))

    def _store_on_this_machine(self, key: str) -> str:
        return f"{self.vault().get_cache(key).store_name()} on this machine"

    def _saved_notes(self, key: str) -> list[str]:
        if not self.vault().get_cache(key).status().typed:
            return [
                f"The remote is unchanged; `bake secret refresh {key}` "
                "replaces this value with the remote one."
            ]
        notes = ["bake keeps no other copy."]
        if key in self._seed_keys():
            notes.append("It is saved, not tested: `bake setup-fnox` tests it.")
        return notes

    @command(
        name="del",
        group_name=SECRET_GROUP,
        help="Delete from this machine's store. The remote is never changed.",
    )
    def secret_del(
        self,
        key: Annotated[str | None, typer.Argument(help=SECRET_KEY_HELP)] = None,
        delete_all: Annotated[
            bool, typer.Option("--all", help="Delete every tracked secret, seed secrets included")
        ] = False,
    ) -> None:
        if (key is None) is not delete_all:
            raise UsageError(
                "Name one key, as in `bake secret del KEY`, "
                "or delete every tracked secret with `bake secret del --all`."
            )
        self._require_saving("delete the tracked secrets" if key is None else f"delete '{key}'")
        if key is None:
            self._delete_all()
            return

        self._require_tracked_key(key)
        cache = self.vault().get_cache(key)
        deletion = self._deletion(cache.presence())
        cache.check_usable("delete")
        if self.ctx.dry_run:
            cache.check_can_write("delete")
        else:
            # also when not saved, since an empty entry of an older bake reads as absent
            cache.delete()
        self._echo_deletions({key: deletion}, {}, stderr=not self.ctx.dry_run)

    def _delete_all(self) -> None:
        vault = self.vault()
        dry_run = self.ctx.dry_run
        keys = sorted(vault.list_cache_keys())
        if not keys:
            console.echo(NO_TRACKED_SECRETS, stderr=not dry_run)
            return
        before = {key: vault.get_cache(key).presence() for key in keys}
        reasons: dict[str, str] = {}
        failed: KeysFailedError | None = None
        try:
            if dry_run:
                vault.check_delete_all()
            else:
                vault.delete_all()
        except KeysFailedError as e:
            failed = e
            reasons = {
                key: error.format_message().removeprefix(f"Could not delete '{key}'. ")
                for key, error in e.failures.items()
            }
        deletions: dict[str, _Deletion] = {
            key: _Deletion.NOT_DELETED if key in reasons else self._deletion(before[key])
            for key in keys
        }
        # a dry run that fails ends as the real run does
        stderr = bool(reasons) or not dry_run
        self._echo_deletions(deletions, reasons, stderr=stderr)
        counts = Counter(deletions.values())
        said = ", ".join(t.format(counts[d]) for d, t in _DELETION_COUNTS.items() if counts[d])
        deleted = counts[_Deletion.DELETED] or counts[_Deletion.MAY_HAVE_BEEN_DELETED]
        console.total(
            "del",
            f"{said} (namespace: {vault.namespace})",
            status=_total_status(
                failed=bool(reasons),
                planned=bool(counts[_Deletion.WOULD_DELETE]),
                done=bool(deleted),
            ),
            stderr=stderr,
        )
        if stderr:
            console.details("No remote was changed.")
        if failed:
            failed.already_shown = True
            raise failed

    def _deletion(self, before: EntryStatus) -> _Deletion:
        if not before.stored and not before.unreadable_causes:
            return _Deletion.ABSENT
        if self.ctx.dry_run:
            return _Deletion.WOULD_DELETE
        if not before.stored:
            return _Deletion.MAY_HAVE_BEEN_DELETED
        return _Deletion.DELETED

    def _echo_deletions(
        self, deletions: Mapping[str, _Deletion], reasons: Mapping[str, str], *, stderr: bool
    ) -> None:
        seed_keys = self._seed_keys()
        lost_seeds = [
            key
            for key, deletion in deletions.items()
            if key in seed_keys and deletion in (_Deletion.DELETED, _Deletion.MAY_HAVE_BEEN_DELETED)
        ]
        advice = f"Run `bake setup-fnox` to save {'them' if len(lost_seeds) > 1 else 'it'} again."
        said = [f"{key} {self._deletion_note(key, deletions[key])}." for key in lost_seeds]
        name_width = max(map(len, deletions))
        for key, deletion in deletions.items():
            if deletion == _Deletion.NOT_DELETED:
                echo_failure(key, deletion, [reasons[key]], name_width=name_width)
            elif key in lost_seeds:
                note = self._deletion_note(key, deletion)
                row = result_line(key, status="warned", note=note, name_width=name_width)
                is_last = key == lost_seeds[-1]
                echo_warning(
                    [row],
                    [advice] if is_last else [],
                    annotation=" ".join([*said, advice]) if is_last else "",
                )
            else:
                console.row(
                    key,
                    self._deletion_note(key, deletion),
                    status=_DELETION_STATUSES.get(deletion, "passed"),
                    name_width=name_width,
                    stderr=stderr,
                )

    def _deletion_note(self, key: str, deletion: _Deletion) -> str:
        if deletion == _Deletion.ABSENT:
            return f"not saved in {self.vault().get_cache(key).store_name()}"
        return f"{deletion} from {self._store_on_this_machine(key)}"

    def _seed_keys(self) -> list[str]:
        return [fn.key for fn in self.get_secret_fetch_fns() if isinstance(fn, SeedSecretFetchFn)]

    @command(
        name="refresh",
        group_name=SECRET_GROUP,
        help="Fetch again from the remote and replace the local copy.",
    )
    def secret_refresh(
        self,
        key: Annotated[str | None, typer.Argument(help=SECRET_KEY_HELP)] = None,
    ) -> None:
        if key is not None:
            self._require_tracked_key(key)
            self._refresh_keys([key], is_bare=False)
        elif keys := list(self.vault().list_cache_keys()):
            self._refresh_keys(keys, is_bare=True)
        else:
            console.echo(NO_TRACKED_SECRETS, stderr=not self.ctx.dry_run)

    def _refresh_keys(self, keys: list[str], *, is_bare: bool) -> None:
        report = _RefreshReport(
            name_width=max(map(len, keys)), is_bare=is_bare, saves=self._saves_secrets()
        )
        if self.ctx.dry_run:
            self._check_refresh_of(keys, report)
        else:
            self._fetch_and_save(keys, report)
        report.echo_end()
        report.raise_failures()

    def _fetch_and_save(self, keys: list[str], report: "_RefreshReport") -> None:
        calls: dict[str, Call[str | None]] = {}
        refused: dict[str, SecretError] = {}
        try:
            if len(keys) > 1:
                self._fetch_together(keys, calls, refused, report.name_width)
            for key in keys:
                _stop_if_interrupted()
                with self._while_saving(key, report):
                    if key in refused:
                        error, seconds = refused[key], None
                    elif key in calls:
                        error, seconds = self._save_fetched(calls[key], report)
                    else:
                        refresh = (
                            self._refresh_one_of_several if len(keys) > 1 else self.vault().refresh
                        )
                        attempt = partial(self._refresh_error, key, refresh)
                        error, seconds = self._wait_for_refresh(key, attempt, report)
                if error is None:
                    report.echo_refreshed(key, seconds)
                else:
                    report.echo_error(key, error, seconds)
        except BaseException:
            if report.is_bare:
                report.echo_unfinished(keys, calls, refused)
            raise

    def _refresh_one_of_several(self, key: str) -> None:
        fetch_fn = self._fetch_fn_of(key)
        if not isinstance(fetch_fn, UserInputFetchFn):
            self.vault().refresh(key)
            return
        cache = self.vault().get_cache(key)
        cache.check_refresh()
        cache._finish_refresh(partial(cache._only_fetch, replace(fetch_fn, can_skip=True)))

    def _fetch_together(
        self,
        keys: list[str],
        calls: dict[str, Call[str | None]],
        refused: dict[str, SecretError],
        name_width: int,
    ) -> None:
        seeds: dict[Callable[[], _Seeds], Future[_Seeds]] = {}
        for key in keys:
            if (command := self._fnox_command(key)) is not None:
                calls[key] = call = Call(key, command)
                with call.timed():
                    error = self._refresh_error(key, partial(self._prepare_fetch, call, seeds))
            elif not self.vault().get_cache(key).can_fetch():
                error = self._refresh_error(key, self.vault().check_refresh)
            else:
                continue
            if error is not None:
                refused[key] = error
        if ready := [call for key, call in calls.items() if key not in refused]:
            call_together(ready, max_workers=MAX_FETCHES_AT_ONCE, name_width=name_width)

    def _prepare_fetch(
        self,
        call: Call[str | None],
        seeds: dict[Callable[[], _Seeds], Future[_Seeds]],
        key: str,
    ) -> None:
        cache = self.vault().get_cache(key)
        cache.check_refresh()
        fetch_fn = self._fetch_fn_of(key)
        assert fetch_fn is not None
        if isinstance(fetch_fn, DeclaredFnoxFetchFn):
            # a thread must not read a seed, since its store may ask for a password
            read = fetch_fn.read_seeds
            if read not in seeds:
                seeds[read] = _outcome_of(read)
            fetch_fn = replace(fetch_fn, read_seeds=seeds[read].result)
        call.run = partial(cache._only_fetch, fetch_fn)

    def _save_fetched(
        self, call: Call[str | None], report: "_RefreshReport"
    ) -> tuple[SecretError | None, float]:
        cache = self.vault().get_cache(call.name)
        report.fetched_keys.add(call.name)
        try:
            with call.timed():
                error = self._refresh_error(
                    call.name, lambda _: cache._finish_refresh(call.future.result)
                )
        except BaseException:
            report.echo_interrupted(call.name, call.seconds)
            raise
        return error, call.seconds

    def _check_refresh_of(self, keys: list[str], report: "_RefreshReport") -> None:
        errors = {key: self._refresh_error(key, self._check_dry_refresh) for key in keys}
        # a dry run that fails ends as the real run does
        report.stderr = any(error and report.is_failure(error) for error in errors.values())
        for key, error in errors.items():
            if error is None:
                report.echo_would_refresh(key, self._store_on_this_machine(key))
                continue
            report.echo_error(key, error)

    def _check_dry_refresh(self, key: str) -> None:
        cache = self.vault().get_cache(key)
        cache.check_refresh()
        cache.check_can_write("save")

    def _refresh_error(self, key: str, refresh: Callable[[str], object]) -> SecretError | None:
        try:
            refresh(key)
        except FetchDeclinedError as e:
            # its hint tells how to save a value, which this mode refuses
            return e if self._saves_secrets() else e.without_hint()
        except Abort:
            raise
        except SecretError as e:
            error = e
        except Exception as e:
            error = _error_without_text("refresh", key, e)
        else:
            return None
        return self._with_store_cause(error, self._keys_a_fetch_needs())

    def _wait_for_refresh(
        self, key: str, attempt: Callable[[], SecretError | None], report: "_RefreshReport"
    ) -> tuple[SecretError | None, float | None]:
        is_typed = isinstance(self._fetch_fn_of(key), NullFetchFn | UserInputFetchFn)
        command = self._fnox_command(key)

        @contextmanager
        def wait_for_fetch() -> Generator[None]:
            report.fetched_keys.add(key)
            if is_typed:
                yield
                return
            animated, width = command is not None, report.name_width
            with waiting(key, command, name_width=width, animated=animated, result_row=False):
                yield

        started = time.monotonic()
        try:
            with self._while_fetching(key, wait_for_fetch):
                error = attempt()
        except Abort:
            raise
        except BaseException:
            report.echo_interrupted(key, time.monotonic() - started)
            raise
        has_waited = key in report.fetched_keys and not is_typed
        return error, time.monotonic() - started if has_waited else None

    def _fetch_fn_of(self, key: str) -> FetchFn[str | None] | None:
        return next((fn for fn in self.get_secret_fetch_fns() if fn.key == key), None)

    def _fnox_command(self, key: str) -> str | None:
        # any other fetch function may ask for input, which a spinner would draw over
        runs_fnox = type(self._fetch_fn_of(key)) in (FnoxFetchFn, DeclaredFnoxFetchFn)
        return f"fnox get {key}" if runs_fnox else None

    @contextmanager
    def _while_fetching(
        self, key: str, wait: Callable[[], AbstractContextManager[object]]
    ) -> Generator[None]:
        # only around the fetch, since a keyring may ask for its password before and after it
        cache = self.vault().get_cache(key)
        cache._while_fetching = wait
        try:
            yield
        finally:
            cache._while_fetching = nullcontext

    @contextmanager
    def _while_saving(self, key: str, report: "_RefreshReport") -> Generator[None]:
        cache = self.vault().get_cache(key)
        cache._while_saving = partial(report.while_saving, key)
        try:
            yield
        finally:
            cache._while_saving = nullcontext
