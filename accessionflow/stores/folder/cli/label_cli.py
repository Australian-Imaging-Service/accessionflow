"""'label folder', whose '--level', '--constant-label' and '--acquisition' options are
deprecated: the accession is labelled with a project, subject and session made from the
levels, and the levels are kept in its metadata for 'store folder' (see
``prefect-migration-docs/CHANGELOG.md``, Phase 1, Store-neutral labels, N3 and N4)"""

import typing as ty

import click

from accessionflow.cli.label_cli import label_command
from accessionflow.cli.label_options import LabelOptions
from accessionflow.stores.folder import STORE

# The name of an acquisition in the folder store, which a level can't take
ACQUISITION_NAME = "acquisition"


def check_level_names(level_names: ty.Sequence[str]) -> None:
    """Check the names of the levels given by '--level' are usable

    Raises
    ------
    ValueError
        if there are no levels, or a name is repeated, is the name of an acquisition,
        or isn't a valid identifier
    """
    if not level_names:
        raise ValueError(f"Store '{STORE.name}' needs at least one label level")
    names = [*level_names, ACQUISITION_NAME]
    if len(set(names)) != len(names):
        raise ValueError(f"Store '{STORE.name}' has repeated label names: {names}")
    if invalid := [n for n in names if not n.replace("-", "_").isidentifier()]:
        raise ValueError(
            f"Store '{STORE.name}' has label names that aren't valid identifiers: "
            f"{invalid}"
        )


def folder_level_options(command: ty.Callable[..., ty.Any]) -> ty.Callable[..., ty.Any]:
    """Adds 'label folder''s deprecated options: '--level', '--acquisition' and
    '--constant-label'"""
    options = [
        click.option(
            "--level",
            "levels",
            type=(str, str),
            multiple=True,
            required=True,
            envvar="ACFLOW_LEVELS",
            metavar="<name> <field>",
            help=(
                "A level of the folder hierarchy the sessions are stored in, and the "
                "keyword of the metadata field to extract its label from (or a Python "
                "format string over several fields, e.g. "
                "'{PatientID}_{StudyDate:%Y%m%d}'). Repeat for each level, in order "
                "from the top, e.g. '--level site SiteID --level subject PatientID'. "
                "Deprecated (ACFLOW_LEVELS env. var, as space-separated pairs)"
            ),
        ),
        click.option(
            "--acquisition",
            "acquisition_field",
            type=str,
            default="SeriesDescription",
            envvar="ACFLOW_ACQUISITION",
            help=(
                "The keyword of the metadata field to extract the description of each "
                "acquisition from. Acquisitions for which the field can't be resolved "
                "are left without one. Deprecated (ACFLOW_ACQUISITION env. var)"
            ),
        ),
        click.option(
            "--constant-label",
            "constant_label_pairs",
            type=(str, str),
            multiple=True,
            envvar="ACFLOW_CONSTANT_LABELS",
            metavar="<name> <value>",
            help=(
                "Fix the label of a level given by --level as a constant for all data "
                "matched by this command, e.g. '--constant-label site SYDNEY'. May be "
                "repeated. Deprecated (ACFLOW_CONSTANT_LABELS env. var)"
            ),
        ),
    ]
    # Applied in reverse, so that the help lists them in the order above
    for option in reversed(options):
        command = option(command)
    return command


def folder_levels(
    levels: ty.Sequence[tuple[str, str]],
    acquisition_field: str | None,
    constant_label_pairs: ty.Sequence[tuple[str, str]] = (),
) -> LabelOptions:
    """The labelling arguments the values of 'label folder''s options give

    Raises
    ------
    click.UsageError
        if no levels are given, or a constant label names a level that isn't given
    ValueError
        if the level names aren't usable (`check_level_names`)
    """
    if not levels:
        raise click.UsageError(f"--level is needed to label for {STORE.title}")
    check_level_names([name for name, _ in levels])
    label_fields = dict(levels)
    constant_labels = dict(constant_label_pairs or ())
    if unknown := set(constant_labels) - set(label_fields):
        raise click.UsageError(
            f"--constant-label names {sorted(unknown)} that aren't levels "
            f"given by --level ({list(label_fields)})"
        )
    return LabelOptions(
        label_fields=label_fields,
        acquisition_field=acquisition_field,
        constant_labels=constant_labels,
    )


label_cmd = label_command(
    STORE,
    label_options=folder_level_options,
    resolve_labels=folder_levels,
    store_levels=True,
)
