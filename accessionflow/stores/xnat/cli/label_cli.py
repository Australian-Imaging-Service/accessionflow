from accessionflow.cli.label_cli import label_command
from accessionflow.cli.label_options import neutral_label_options, neutral_labels
from accessionflow.stores.xnat import STORE

label_cmd = label_command(
    STORE, label_options=neutral_label_options, resolve_labels=neutral_labels
)
