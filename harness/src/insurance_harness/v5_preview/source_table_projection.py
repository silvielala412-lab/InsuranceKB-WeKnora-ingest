"""Expand only geometrically proven merged PDF cells, never forward-fill blanks."""

from __future__ import annotations

import re

from pdfplumber.table import Table


def restore_proven_superscript(value: str, chars) -> str:
    """Mark a coefficient's exponent only when PDF font geometry proves it."""
    if not chars:
        return value
    maximum_size = max(c["size"] for c in chars)
    small = "".join(c["text"] for c in chars if c["size"] < maximum_size * 0.8)

    def replace(match):
        exponent = re.sub(r"\s+", "", match.group("exponent"))
        return match.group("base") + "^" + exponent if exponent in small else match.group()

    return re.sub(
        r"(?P<base>\(1\+\d+(?:\.\d+)?%\))\s*(?P<exponent>\((?:\d+|n)\s*-\s*1\))",
        replace,
        value,
    )


def expanded_table_rows(table: Table) -> tuple[tuple[str, ...], ...]:
    extracted = table.extract()
    anchors = {
        cell: extracted[row_index][column_index]
        for row_index, row in enumerate(table.rows)
        for column_index, cell in enumerate(row.cells)
        if cell is not None
    }
    rows = []
    for row_index, row in enumerate(table.rows):
        cells = []
        for column_index, box in enumerate(row.cells):
            value = extracted[row_index][column_index]
            if box is None:
                # The column's physical range and this row's vertical center
                # identify the spanning cell. Empty bordered cells stay empty.
                reference = next(
                    (
                        r.cells[column_index]
                        for r in table.rows
                        if r.cells[column_index] is not None
                    ),
                    None,
                )
                if reference is not None:
                    x = (reference[0] + reference[2]) / 2
                    y = (row.bbox[1] + row.bbox[3]) / 2
                    matches = [b for b in table.cells if b[0] <= x <= b[2] and b[1] <= y <= b[3]]
                    if len(matches) == 1:
                        value = anchors.get(matches[0])
            text = (value or "").replace("\n", " ").strip()
            if box is not None and hasattr(table, "page") and "系数" in extracted[0]:
                chars = [
                    c
                    for c in table.page.chars
                    if box[0] <= c["x0"] and c["x1"] <= box[2] and box[1] <= c["top"] <= box[3]
                ]
                text = restore_proven_superscript(text, chars)
            cells.append(text)
        rows.append(tuple(cells))
    return tuple(rows)


__all__ = ["expanded_table_rows", "restore_proven_superscript"]
