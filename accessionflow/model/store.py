"""Configuration that a store plugin provides to the store-neutral stages.

Each store plugin is a subpackage of the ``accessionflow.stores``
namespace package, e.g. ``accessionflow.stores.xnat``, which defines a
``STORE`` attribute holding a :class:`Store`. Its optional ``cli``
subpackage registers the plugin's subcommands, e.g. ``label xnat``, when it is
imported (see :func:`load_store_plugins`), with ``label_command`` for its label
subcommand.
"""

import types
import typing as ty

import attrs

from accessionflow.helpers.plugins import get_plugin, load_cli_plugins, plugin_names

PLUGINS_PACKAGE = "accessionflow.stores"


@attrs.frozen
class Store:
    """The configuration of a store plugin. Every accession is labelled with a
    project, subject and session, whatever store it is going to, and each store names
    it from them at the store stage (see ``prefect-migration-docs/CHANGELOG.md``,
    Phase 1, Store-neutral labels)

    Parameters
    ----------
    name : str
        the plugin name, used as the subcommand name, e.g. 'xnat' for 'label xnat'
    title : str
        the name of the store for help text, e.g. 'XNAT'
    multiple_resources : bool
        whether an acquisition can hold more than one resource (e.g. the DICOM files
        and a NIfTI conversion of them), as XNAT scans can. If False, each acquisition
        must hold exactly one, which 'label' checks
    """

    name: str
    title: str
    multiple_resources: bool = True


def store_plugins() -> list[str]:
    """The names of the store plugins that are installed"""
    return plugin_names(PLUGINS_PACKAGE)


def get_store(name: str) -> Store:
    """The configuration of the named store plugin"""
    return ty.cast(Store, get_plugin(PLUGINS_PACKAGE, name, "store").STORE)


def load_store_plugins() -> dict[str, types.ModuleType | None]:
    """Import the 'cli' subpackage of each store plugin once, so that the
    plugins can register their subcommands (see
    :func:`accessionflow.helpers.plugins.load_cli_plugins`)"""
    return load_cli_plugins(PLUGINS_PACKAGE, "store")
