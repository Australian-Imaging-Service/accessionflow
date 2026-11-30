import time
import typing as ty
from pathlib import Path

import click
from fileformats.core import FileSet

from accessionflow.api.label_api import label
from accessionflow.helpers.arg_types import CopyModeParamType, LoggerConfig, MimeType
from accessionflow.helpers.logging import logger, set_logger_handling
from accessionflow.model.store import Store

from .base import data_store_group
from .label_options import LabelOptions

label_group = data_store_group(
    name="label",
    help="""Assigns the IDs a data store needs, extracted from accession metadata, to
accessions that have already been collated into acquisitions/resources""",
)

LEVELS_DEPRECATION = (
    "'label {store} --level', '--constant-label' and '--acquisition' are deprecated: "
    "every accession is labelled with a project, subject and session, whatever store "
    "it is going to. They are made from the levels: the first level is the project, "
    "the last the session, and the ones in between, joined by '-', the subject (with "
    "one level, it is all three; with two, the subject is the session). The levels' "
    "labels are kept in the accession's metadata, and 'store {store}' builds its "
    "folders from them"
)

LABEL_HELP = """Labels accessions with a project, subject and session, extracted from
accession metadata, after they have been collated into acquisitions/resources. Every
accession is labelled this way, whatever store it is going to, and 'store {store}'
names it in {title} from these labels

INPUT_DIR is the path to the directory containing the collated-but-not-yet-labelled
accessions (the output of the 'collate' command)

OUTPUT_DIR is the directory that the labelled accessions will be written to, each in a
directory named by a hash of its project, subject and session, which are saved in its
metadata, so the name holds no personal health information

{deprecation}If a label can't be resolved from an accession's metadata, it is given a unique
'INVALID_MISSING_<FIELD>_<random>' placeholder instead of being dropped, and the whole
accession is saved under an '__invalid__' subdirectory of OUTPUT_DIR instead of
alongside normally-labelled ones, so it can be found and manually
reviewed/reprocessed rather than silently lost.
"""

_ENVVAR_PREFIX = "ACFLOW_"


def label_command(
    data_store: Store,
    *,
    label_options: ty.Callable[[ty.Callable[..., ty.Any]], ty.Callable[..., ty.Any]],
    resolve_labels: ty.Callable[..., LabelOptions],
    store_levels: bool = False,
) -> click.Command:
    """Make a store's 'label <store>' subcommand and register it with the 'label'
    group. The store gives its label options; the arguments and the other options are
    shared by every store

    Parameters
    ----------
    data_store : Store
        the configuration of the store
    label_options : Callable
        a decorator adding the store's label options to a command, e.g.
        `accessionflow.cli.label_options.neutral_label_options`
    resolve_labels : Callable[..., LabelOptions]
        turns the values of the label options, given as keyword arguments named after
        their parameters, into the labelling arguments, e.g.
        `accessionflow.cli.label_options.neutral_labels`
    store_levels : bool, optional
        whether the options give the store's own levels, which are deprecated: the
        accession is labelled project/subject/session from them, and they are kept in
        its metadata for the store's naming step (see `label`)

    Returns
    -------
    click.Command
        the 'label <store>' subcommand
    """

    def label_cmd(
        input_dir: Path,
        output_dir: Path,
        include_types: tuple[MimeType, ...],
        unlink_source: str | None,
        loggers: ty.List[LoggerConfig],
        additional_loggers: ty.List[str],
        raise_errors: bool,
        loop: int,
        copy_mode: FileSet.CopyMode,
        **label_values: ty.Any,
    ) -> None:
        if raise_errors and loop >= 0:
            raise ValueError(
                "Cannot use --raise-errors and --loop together as the loop will "
                "continue to run even if an error occurs"
            )

        set_logger_handling(
            logger_configs=loggers,
            additional_loggers=additional_loggers,
        )

        labels = resolve_labels(**label_values)
        if store_levels:
            logger.warning(LEVELS_DEPRECATION.format(store=data_store.name))

        # Run the label process in a loop if loop is set to a positive value,
        # otherwise just run it once
        while True:
            start_time = time.monotonic()
            label(
                input_dir=input_dir,
                output_dir=output_dir,
                label_fields=labels.label_fields,
                acquisition_field=labels.acquisition_field,
                constant_labels=labels.constant_labels,
                unlink_source=unlink_source,
                raise_errors=raise_errors,
                copy_mode=copy_mode,
                include=[include_type.datatype for include_type in include_types],
                single_resource=not data_store.multiple_resources,
                store_levels=store_levels,
            )
            if loop < 0:
                break
            end_time = time.monotonic()
            elapsed_seconds = end_time - start_time
            sleep_time = max(loop - elapsed_seconds, 0)
            logger.info(
                "Label took %s seconds, waiting another %s seconds before running "
                "again (loop every %s seconds)",
                elapsed_seconds,
                sleep_time,
                loop,
            )
            time.sleep(sleep_time)

    deprecation = (
        "DEPRECATED: " + LEVELS_DEPRECATION.format(store=data_store.name) + "\n\n"
        if store_levels
        else ""
    )
    # The store's options are added first, then moved after the arguments, before the
    # options that all stores share
    with_options = label_options(label_cmd)
    n_store_options = len(getattr(with_options, "__click_params__", []))
    command = _common_label_options(
        _ENVVAR_PREFIX,
        click.command(
            name=data_store.name,
            help=LABEL_HELP.format(
                store=data_store.name,
                title=data_store.title,
                deprecation=deprecation,
            ),
        ),
    )(with_options)
    store_params = command.params[-n_store_options:] if n_store_options else []
    del command.params[len(command.params) - n_store_options :]
    command.params[2:2] = store_params
    label_group.add_command(command)
    return command


def _common_label_options(
    prefix: str, command: ty.Callable[[ty.Callable[..., None]], click.Command]
) -> ty.Callable[[ty.Callable[..., None]], click.Command]:
    """The arguments and options of 'label' that don't depend on the store"""
    decorators = [
        click.argument(
            "input_dir",
            type=click.Path(exists=True, path_type=Path),
            envvar=f"{prefix}INPUT_DIR",
        ),
        click.argument(
            "output_dir", type=click.Path(path_type=Path), envvar=f"{prefix}OUTPUT_DIR"
        ),
        click.option(
            "--include",
            "include_types",
            type=MimeType.cli_type,
            multiple=True,
            default=(),
            envvar=f"{prefix}INCLUDE",
            metavar="<mime-type>",
            help=(
                "Only label resources matching this fileformats MIME-like datatype. "
                f"May be repeated to include multiple datatypes ({prefix}INCLUDE "
                "env. var)"
            ),
        ),
        click.option(
            "--loop",
            type=int,
            default=-1,
            envvar=f"{prefix}LOOP",
            help=(
                f"Run the label process continuously every LOOP seconds ({prefix}LOOP "
                "env. var). "
            ),
        ),
        click.option(
            "--copy-mode",
            type=CopyModeParamType(),
            default=FileSet.CopyMode.hardlink_or_copy,
            envvar=f"{prefix}COPY_MODE",
            help=f"The method to use for copying files ({prefix}COPY_MODE env. var)",
        ),
        click.option(
            "--unlink-source",
            type=click.Choice(["all", "keep-metadata"]),
            default=None,
            envvar=f"{prefix}UNLINK_SOURCE",
            help=(
                "Whether to unlink the collated session directories after they have "
                "been labelled. 'all' removes the whole collated session directory; "
                "'keep-metadata' removes the resource data but leaves the "
                "session/acquisition-level metadata behind, so a lightweight skeleton "
                "of the session survives (e.g. for 'attach' to use later). If not "
                "set, the collated directories are left in place "
                f"({prefix}UNLINK_SOURCE env. var)"
            ),
        ),
        click.option(
            "--logger",
            "loggers",
            multiple=True,
            type=LoggerConfig.cli_type,
            envvar=f"{prefix}LOGGERS",
            nargs=3,
            default=(),
            metavar="<logtype> <loglevel> <location>",
            help=(
                "Setup handles to capture logs that are generated "
                f"({prefix}LOGGERS env. var)"
            ),
        ),
        click.option(
            "--additional-logger",
            "additional_loggers",
            type=str,
            multiple=True,
            default=(),
            envvar=f"{prefix}ADDITIONAL_LOGGERS",
            help=(
                "The loggers to use for logging. By default just the 'accessionflow' "
                "logger is used. But additional loggers can be included (e.g. 'xnat') "
                f"can be specified here ({prefix}ADDITIONAL_LOGGERS env. var)"
            ),
        ),
        click.option(
            "--raise-errors/--dont-raise-errors",
            default=False,
            type=bool,
            help=(
                "Whether to raise errors instead of logging them (typically for "
                "debugging)"
            ),
        ),
    ]

    def decorate(func: ty.Callable[..., None]) -> click.Command:
        for decorator in reversed(decorators):
            func = decorator(func)
        return command(func)

    return decorate
