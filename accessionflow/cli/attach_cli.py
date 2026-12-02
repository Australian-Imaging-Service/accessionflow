import typing as ty
from pathlib import Path

import click
from fileformats.core import FileSet

from accessionflow.helpers.arg_types import (
    ON_RESOURCE_CLASH,
    LoggerConfig,
    OnResourceClash,
)

from .base import cli

# Phase 1d, S5: what 'attach' says instead of attaching, with its own arguments
DEPRECATION_MESSAGE = """'accessionflow attach' is deprecated, and no longer attaches
files. Secondary files are now collated by 'accessionflow collate folder', which
matches them to the accessions it combines, through its metadata store
(--metadata-store), rather than to the staged accessions in an INPUT_DIR. Move the
arguments onto its options:

  the folder GLOB selects from -> --secondary-input
  DATATYPE ({datatype}) -> --secondary-datatype
  GLOB ({glob}), relative to --secondary-input -> --secondary-glob
  ID_PATTERN ({id_pattern}) -> --secondary-id-pattern
  --spaces-to-underscores -> --secondary-spaces-to-underscores

See 'accessionflow collate folder --help'"""

PRE_STAGE_NAME_DEFAULT = "PRE-STAGE"
STAGED_NAME_DEFAULT = "STAGED"
INVALID_NAME_DEFAULT = "INVALID"
DEIDENTIFIED_NAME_DEFAULT = "DEIDENTIFIED"


class CopyModeParamType(click.ParamType):
    name = "copy_mode"

    def convert(
        self,
        value: str,
        param: ty.Optional[click.Parameter],
        ctx: ty.Optional[click.Context],
    ) -> FileSet.CopyMode:
        if isinstance(value, FileSet.CopyMode):
            return value
        try:
            # Allow case-insensitive matching on enum member names.
            return FileSet.CopyMode[value.lower()]
        except KeyError:
            self.fail(f"{value!r} is not a valid copy mode", param, ctx)


@cli.command(
    name="attach",
    help="""Deprecated: replaced by 'collate folder' with the --secondary-* options,
which match secondary files to the accessions it combines, through its metadata store.
This command still accepts its arguments and options, but fails with how to move them
onto 'collate folder' (see the 'collate folder' secondary options)

It staged images found in the input directories into separate directories for each
imaging acquisition session

FILES_PATH is either the path to a directory containing the files to upload, or
a glob pattern that selects the paths directly

OUTPUT_DIR is the directory that the files for each session are collated to before they
are uploaded to XNAT
""",
)
@click.argument(
    "input_dir",
    type=click.Path(path_type=Path, exists=True),
    envvar="ACFLOW_INPUT_DIR",
)
@click.argument(
    "output_dir", type=click.Path(path_type=Path), envvar="ACFLOW_OUTPUT_DIR"
)
@click.argument("datatype", type=str, envvar="ACFLOW_DATATYPE")
@click.argument("glob", type=str, envvar="ACFLOW_GLOB")
@click.argument("id_pattern", type=str, envvar="ACFLOW_ID_PATTERN")
@click.option(
    "--copy-mode",
    type=CopyModeParamType(),
    default=FileSet.CopyMode.hardlink_or_copy,
    envvar="ACFLOW_COPY_MODE",
    help="The method to use for copying files (ACFLOW_COPY_MODE env. var)",
)
@click.option(
    "--unlink-source",
    type=click.Choice(["all", "keep-metadata"]),
    default=None,
    envvar="ACFLOW_UNLINK_SOURCE",
    help=(
        "Whether to unlink the source files matched by GLOB after they have been "
        "attached. 'all' and 'keep-metadata' behave the same here (individual "
        "source files are removed one by one), since these files live at an "
        "arbitrary external location rather than a directory tree accessionflow "
        "owns. If not set, the source files are left in place (ACFLOW_UNLINK_SOURCE env. var)"
    ),
)
@click.option(
    "--logger",
    "loggers",
    multiple=True,
    type=LoggerConfig.cli_type,
    envvar="ACFLOW_LOGGERS",
    nargs=3,
    default=(),
    metavar="<logtype> <loglevel> <location>",
    help=("Setup handles to capture logs that are generated (ACFLOW_LOGGERS env. var)"),
)
@click.option(
    "--additional-logger",
    "additional_loggers",
    type=str,
    multiple=True,
    default=(),
    envvar="ACFLOW_ADDITIONAL_LOGGERS",
    help=(
        "The loggers to use for logging. By default just the 'accessionflow' logger is used. "
        "But additional loggers can be included (e.g. 'xnat') can be "
        "specified here (ACFLOW_ADDITIONAL_LOGGERS env. var)"
    ),
)
@click.option(
    "--raise-errors/--dont-raise-errors",
    default=False,
    type=bool,
    help="Whether to raise errors instead of logging them (typically for debugging)",
)
@click.option(
    "--spaces-to-underscores/--no-spaces-to-underscores",
    default=False,
    help="Whether to replace spaces with underscores in the filenames of attached files (ACFLOW_SPACES_TO_UNDERSCORES env. var)",
    envvar="ACFLOW_SPACES_TO_UNDERSCORES",
    type=bool,
)
@click.option(
    "--loop",
    type=int,
    default=-1,
    envvar="ACFLOW_LOOP",
    help="Run the staging process continuously every LOOP seconds (ACFLOW_LOOP env. var). ",
)
@click.option(
    "--on-resource-clash",
    type=click.Choice(ON_RESOURCE_CLASH),
    default="error",
    envvar="ACFLOW_ON_RESOURCE_CLASH",
    help=(
        "Determines the behavior when a resource with the same name already exists in the scan. "
        "Options are 'merge', 'avoid', 'error' (ACFLOW_ON_RESOURCE_CLASH env. var)"
        "Default: 'error'"
    ),
)
@click.option(
    "--temp-dir",
    type=Path,
    default=None,
    envvar="ACFLOW_TEMPDIR",
    help="The directory to use for temporary downloads (i.e. from s3)",
)
@click.option(
    "--require-manifest/--dont-require-manifest",
    # True, as in attach(). None was read as "not required".
    default=True,
    envvar="ACFLOW_REQUIRE_MANIFEST",
    help=(
        "Whether to require manifest files in the staged resources or not "
        "(default: required)"
    ),
    type=bool,
)
def attach_cmd(
    input_dir: Path,
    output_dir: Path,
    datatype: str,
    glob: str,
    id_pattern: str,
    loggers: ty.List[LoggerConfig],
    additional_loggers: ty.List[str],
    raise_errors: bool,
    spaces_to_underscores: bool,
    on_resource_clash: OnResourceClash,
    loop: int,
    temp_dir: Path | None,
    copy_mode: FileSet.CopyMode,
    unlink_source: str | None,
    require_manifest: bool,
) -> None:
    raise click.UsageError(
        DEPRECATION_MESSAGE.format(datatype=datatype, glob=glob, id_pattern=id_pattern)
    )
