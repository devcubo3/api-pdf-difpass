"""Literal address joins bounded by page, column and uninterrupted source order."""
import math
import statistics
import unicodedata
import re


def _literal(text):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', text)).strip()


def _heading(text):
    clean = ''.join(c for c in unicodedata.normalize('NFKD', text.casefold())
                    if not unicodedata.combining(c)).strip(' :')
    return clean in {'address', 'endereco', 'adresse', 'direccion', 'indirizzo', 'anschrift'}


def _box(block):
    box = block.get('bbox')
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in box)
            or box[2] <= box[0] or box[3] <= box[1]):
        return None
    return box


def address_grounded(value, evidence, blocks, contains):
    """Accept only complete cited lines, never page-wide substring matching.

    The caller has already validated every quotation. No value or quotation is
    rewritten, and this exception never applies to amounts, names or dates.
    """
    if not 2 <= len(evidence) <= 8 or len({e.block_id for e in evidence}) != len(evidence):
        return False
    rows = []
    for entry in evidence:
        block = blocks.get(entry.block_id)
        if (not block or not _box(block) or not contains(entry.quote, block['text'])
                or _literal(entry.quote).casefold() != _literal(block['text']).casefold()):
            return False
        rows.append((entry.block_id, block, entry.quote))
    if len({b['page'] for _, b, _ in rows}) != 1:
        return False
    rows.sort(key=lambda row: (row[1]['bbox'][1], row[1]['bbox'][0]))
    headings = [row for row in rows if _heading(row[2])]
    values = [row for row in rows if not _heading(row[2])]
    if len(headings) > 1 or len(values) < 2:
        return False
    if _literal(' '.join(text for _, _, text in values)).casefold() != _literal(value).casefold():
        return False
    height = statistics.median(b['bbox'][3] - b['bbox'][1] for _, b, _ in rows)
    tolerance = max(3, min(8, height * .75))
    left = values[0][1]['bbox'][0]
    if any(abs(b['bbox'][0] - left) > tolerance for _, b, _ in rows):
        return False
    if headings and rows[0] not in headings:
        return False
    for previous, following in zip(rows, rows[1:]):
        gap = following[1]['bbox'][1] - previous[1]['bbox'][3]
        if not -height * .15 <= gap <= max(12, height * 1.5):
            return False
    selected = {key for key, _, _ in rows}
    page = rows[0][1]['page']
    top, bottom = rows[0][1]['bbox'][1], rows[-1][1]['bbox'][3]
    for key, block in blocks.items():
        box = _box(block)
        if key in selected or block['page'] != page or not box or not block['text'].strip():
            continue
        # An uncited line crossing this column cannot be silently skipped.
        if top < (box[1] + box[3]) / 2 < bottom and box[0] <= left + tolerance and box[2] >= left:
            return False
    return True
