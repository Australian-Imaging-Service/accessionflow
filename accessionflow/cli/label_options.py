"""The store-neutral label options, '--project', '--subject', '--session', '--scan'
and '--constant-project-id', with which 'collate folder' and 'label xnat' label every
accession with a project, subject and session, whatever store it is going to (see
``prefect-migration-docs/CHANGELOG.md``, Phase 1, Store-neutral labels)"""

import typing as ty

import attrs
import click

__all__ = [
    "LabelOptions",
    "NEUTRAL_LABEL_DEFAULTS",
    "NEUTRAL_LEVELS",
    "neutral_label_options",
    "neutral_labels",
]


@attrs.frozen
class LabelOptions:
    """The labelling arguments a label command's options give"""

    label_fields: dict[str, str]
    acquisition_field: str | None
    constant_labels: dict[str, str]


_FIELD_HELP = (
    "The keyword of the metadata field to extract the {what} from, or a Python format "
    "string over several fields, e.g. '{{PatientID}}_{{StudyDate:%Y%m%d}}', to compose "
    "one"
)


# The levels every accession is labelled with, from the top, whatever store it is
# going to, and the metadata fields they are made from by default, as for XNAT
NEUTRAL_LEVELS = ("project", "subject", "session")
NEUTRAL_LABEL_DEFAULTS = {
    "project": "StudyComments",
    "subject": "PatientID",
    "session": "AccessionNumber",
}
# The field each acquisition's description is made from by default
NEUTRAL_ACQUISITION_DEFAULT = "SeriesDescription"

_NEUTRAL_ENVVAR_PREFIX = "ACFLOW_"


def neutral_label_options(
    command: ty.Callable[..., ty.Any],
) -> ty.Callable[..., ty.Any]:
    """Adds the store-neutral label options to a command, with the names, environment
    variables and defaults of 'label xnat': '--project', '--subject' and '--session'
    (the fields the accession's labels are made from), '--scan' (the field each
    acquisition's description is made from) and '--constant-project-id'. The command
    takes them as the parameters 'project', 'subject', 'session', 'scan' and
    'constant_project_id', and turns them into labels with `neutral_labels`"""
    options = [
        click.option(
            f"--{level}",
            level,
            type=str,
            default=NEUTRAL_LABEL_DEFAULTS[level],
            envvar=f"{_NEUTRAL_ENVVAR_PREFIX}{level.upper()}",
            help=(
                _FIELD_HELP.format(what=f"accession's {level} label")
                + f" ({_NEUTRAL_ENVVAR_PREFIX}{level.upper()} env. var)"
            ),
        )
        for level in NEUTRAL_LEVELS
    ]
    options.append(
        click.option(
            "--scan",
            "scan",
            type=str,
            default=NEUTRAL_ACQUISITION_DEFAULT,
            envvar=f"{_NEUTRAL_ENVVAR_PREFIX}SCAN",
            help=(
                "The keyword of the metadata field to extract the description of each "
                "acquisition from. Acquisitions for which the field can't be resolved "
                f"are left without one ({_NEUTRAL_ENVVAR_PREFIX}SCAN env. var)"
            ),
        )
    )
    options.append(
        click.option(
            "--constant-project-id",
            "constant_project_id",
            type=str,
            default=None,
            envvar=f"{_NEUTRAL_ENVVAR_PREFIX}CONSTANT_PROJECT_ID",
            help=(
                "Fix the project label as a constant for all data matched by this "
                "command. It is saved in the accession's metadata as its 'project' "
                f"field ({_NEUTRAL_ENVVAR_PREFIX}CONSTANT_PROJECT_ID env. var)"
            ),
        )
    )
    # Applied in reverse, so that the help lists them in the order above
    for option in reversed(options):
        command = option(command)
    return command


def neutral_labels(
    project: str,
    subject: str,
    session: str,
    scan: str | None,
    constant_project_id: str | None = None,
) -> LabelOptions:
    """The labels the values of the store-neutral label options give
    (`neutral_label_options`)

    Parameters
    ----------
    project, subject, session : str
        the metadata field (or a format string over several fields) each label is made
        from
    scan : str, optional
        the metadata field each acquisition's description is made from
    constant_project_id : str, optional
        the project label, used as given

    Returns
    -------
    LabelOptions
        the label fields, the acquisition field and the constant labels
    """
    return LabelOptions(
        label_fields={"project": project, "subject": subject, "session": session},
        acquisition_field=scan,
        constant_labels=(
            {"project": constant_project_id} if constant_project_id is not None else {}
        ),
    )
