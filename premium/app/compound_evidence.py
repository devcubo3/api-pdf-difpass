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


WRAPPED_TEXT_KINDS = {'baggage', 'baggage_allowance'}


def wrapped_text_grounded(value, evidence, blocks, contains):
    """Accept a short phrase that the PDF wrapped across adjacent blocks of one cell.

    Example: ``Com bagagem`` ends one block and ``despachada`` starts the next.
    Only consecutive blocks of one page, touching each other on the page, are
    joined; the first quote must close its block and the following quotes must
    open theirs. The value must cross every boundary. Nothing is rewritten, and
    the caller restricts this to kinds in WRAPPED_TEXT_KINDS.
    """
    if not 2 <= len(evidence) <= 3 or len({e.block_id for e in evidence}) != len(evidence):
        return False
    rows = []
    for entry in evidence:
        match = re.fullmatch(r'p(\d+)-b(\d+)', entry.block_id)
        block = blocks.get(entry.block_id)
        if not match or not block or not _box(block) or not contains(entry.quote, block['text']):
            return False
        rows.append((int(match[1]), int(match[2]), _literal(entry.quote), _literal(block['text']), block))
    rows.sort(key=lambda row: (row[0], row[1]))
    if len({row[0] for row in rows}) != 1 or any(b[1] - a[1] != 1 for a, b in zip(rows, rows[1:])):
        return False
    if not rows[0][3].casefold().endswith(rows[0][2].casefold()):
        return False
    for row in rows[1:]:
        if not row[3].casefold().startswith(row[2].casefold()):
            return False
    if any(row[2].casefold() != row[3].casefold() for row in rows[1:-1]):
        return False
    for (_, _, _, _, a), (_, _, _, _, b) in zip(rows, rows[1:]):
        ab, bb = _box(a), _box(b)
        height = max(ab[3] - ab[1], bb[3] - bb[1])
        x_overlap = min(ab[2], bb[2]) - max(ab[0], bb[0])
        y_gap = max(0, bb[1] - ab[3], ab[1] - bb[3])
        if x_overlap <= 0 or y_gap > max(6, height * .75):
            return False
    joined = ' '.join(row[2] for row in rows)
    target = _literal(value)
    if not target:
        return False
    first_end = len(rows[0][2])
    last_start = len(joined) - len(rows[-1][2])
    left = r'(?<![\w])' if target[0].isalnum() else ''
    right = r'(?![\w])' if target[-1].isalnum() else ''
    for found in re.finditer(left + re.escape(target) + right, joined, re.I):
        if found.start() < first_end and found.end() > last_start:
            return True
    return False


def cover_booking_code_ok(number, code, blocks, facts, kinds, labelled, contains):
    """A cover-page QR may stand for the one labelled booking reference printed beside it.

    Agency vouchers often encode their own URL, never the printed reference, so
    the strict payload check cannot succeed. This accepts such a code only when
    all of these hold: one https payload that is never rewritten; exactly one
    labelled, literal booking reference on the same page and no other distinct
    reference there. It only ever proves a booking-level code (never a ticket
    holder or number); the caller restricts it to purpose ``booking``.
    """
    payloads = code.get('payloads') or []
    if (len(payloads) != 1 or not isinstance(payloads[0], str) or len(payloads[0]) > 2048
            or not payloads[0].lower().startswith('https://') or any(c.isspace() for c in payloads[0])):
        return False
    page = code['source_page']
    value = _literal(number.raw_value)
    if (number.kind not in kinds or number.status != 'supported' or len(value) < 6
            or not number.evidence or not labelled(number, blocks)):
        return False
    if any(e.block_id not in blocks or blocks[e.block_id]['page'] != page for e in number.evidence):
        return False
    for other in facts.values():
        if other is number or other.kind not in kinds or other.status == 'absent' or not other.raw_value.strip():
            continue
        on_page = any(e.block_id in blocks and blocks[e.block_id]['page'] == page for e in other.evidence)
        if on_page and _literal(other.raw_value).casefold() != value.casefold():
            return False
    return True
