"""Stable identity of the frozen material basis; no procurement decisions here."""


def disposition_source(line):
    return str(line.source_node_id or line.pk)
