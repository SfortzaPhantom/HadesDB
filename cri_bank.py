"""Read-only, bounded CRI @UTF tables and AFS2 wave directories.

Only the subset needed for the ACB to waveform join is read. No cue commands
are executed. A wave can be shared by multiple cues or have no known cue.
"""
from collections import defaultdict
from struct import Struct, iter_unpack, unpack_from


_HEADER = Struct('>4sIHHIIIHHI')
_TYPES = tuple(Struct('>' + fmt) for fmt in ('B', 'b', 'H', 'h', 'I', 'i',
                                             'Q', 'q', 'f', 'd', 'I', 'II'))
_MAX_TRACKS = 16384


def _check(valid):
    if not valid:
        raise ValueError('Invalid or incomplete CRI audio table.')


def _table(data, span, wanted=None):
    """Return selected columns. Binary values are (absolute offset, length)."""
    start, size = span
    _check(0 <= start and _HEADER.size <= size <= len(data) - start)
    magic, length, _, rows, strings, blobs, _, count, stride, total = _HEADER.unpack_from(data, start)
    _check(magic == b'@UTF' and 24 <= rows <= rows + stride * total <= strings <= blobs <= length <= size - 8)
    _check(count <= 512 and total <= _MAX_TRACKS and count * total <= 1_000_000)
    base = start + 8

    def label(offset):
        begin = base + strings + offset
        end = data.find(b'\0', begin, min(base + blobs, begin + 2048))
        _check(begin < base + blobs and end >= begin)
        return data[begin:end].decode('utf-8', 'replace')

    def value(kind, offset):
        parts = _TYPES[kind].unpack_from(data, offset)
        if kind == 10:
            return label(parts[0])
        if kind == 11:
            offset, length_ = parts
            _check(offset + length_ <= length - blobs)
            return base + blobs + offset, length_
        return parts[0]

    pos = start + _HEADER.size
    rowpos = 0
    constants, dynamic = {}, []
    for _ in range(count):
        _check(pos + 5 <= base + rows)
        flag, column = unpack_from('>BI', data, pos)
        pos += 5
        name = label(column)
        mode, kind = flag >> 4, flag & 15
        _check(kind < len(_TYPES) and mode in (1, 3, 5))
        width = _TYPES[kind].size
        keep = wanted is None or name in wanted
        if mode == 5:
            if keep:
                dynamic.append((name, kind, rowpos))
            rowpos += width
        elif mode == 3:
            _check(pos + width <= base + rows)
            if keep:
                constants[name] = value(kind, pos)
            pos += width
        elif keep:
            constants[name] = (0, 0) if kind == 11 else 0
    # ACB 1.37 appends three columns to its single header row beyond the
    # declared stride. Its strings offset still bounds all three columns.
    _check(rowpos <= (strings - rows if total == 1 else stride))
    return [dict(constants, **{name: value(kind, base + rows + n * stride + off)
                               for name, kind, off in dynamic}) for n in range(total)]


def bank_header(data):
    if data[:4] == b'AFS2':
        return {'AwbFile': (0, len(data))}
    tables = {'AwbFile', 'StreamAwbAfs2Header', 'CueNameTable', 'CueTable', 'WaveformTable',
              'SynthTable', 'SequenceTable', 'TrackTable', 'TrackEventTable'}
    rows = _table(data, (0, len(data)), tables)
    _check(len(rows) == 1)
    return rows[0]


def waves(data, span):
    """Read wave identifiers and byte ranges from an AFS2 embedded or separate bank."""
    start, length = span
    _check(16 <= length <= len(data) - start)
    magic, _, step, id_size, count, alignment = unpack_from('<4sBBHIH', data, start)
    _check(magic == b'AFS2' and step in (2, 4, 8) and id_size in (1, 2, 4)
           and 0 < alignment and count <= _MAX_TRACKS)
    offsets = 16 + count * id_size
    minimum = offsets + step * (count + 1)
    _check(minimum <= length)

    def number(pos, width):
        return int.from_bytes(data[start + pos:start + pos + width], 'little')

    previous = number(offsets, step)
    _check(previous >= minimum)
    for index in range(count):
        identifier = number(16 + index * id_size, id_size)
        begin = (previous + alignment - 1) // alignment * alignment
        end = number(offsets + (index + 1) * step, step)
        _check(begin < end <= length)
        yield identifier, start + begin, end - begin
        previous = end


def streaming_header(data, header):
    span = header.get('StreamAwbAfs2Header')
    if span and span[1]:
        for row in _table(data, span, {'Header'}):
            start, size = row.get('Header', (0, 0))
            if 0 < size <= 1 << 20 and data[start:start+4] == b'AFS2':
                return data[start:start+size]
    return b''


def cue_labels(data, header):
    """Follow explicit cue → sequence → track note → synth → wave references."""
    def table(name, *fields):
        span = header.get(name + 'Table')
        return _table(data, span, fields) if span and span[1] else []

    def binary(row, field):
        start, size = row.get(field, (0, 0))
        _check(0 <= size <= 65536)
        return data[start:start + size]

    names = table('CueName', 'CueName', 'CueIndex')
    cues = table('Cue', 'ReferenceType', 'ReferenceIndex')
    waveforms = table('Waveform', 'MemoryAwbId', 'StreamAwbId', 'Id', 'Streaming')
    synths = table('Synth', 'ReferenceItems')
    sequences = table('Sequence', 'TrackIndex')
    tracks = table('Track', 'EventIndex')
    events = table('TrackEvent', 'Command')

    def notes(sequence):
        for index, in iter_unpack('>H', binary(sequence, 'TrackIndex')):
            if index >= len(tracks):
                continue
            event = tracks[index].get('EventIndex', 65535)
            if not 0 <= event < len(events):
                continue
            commands = binary(events[event], 'Command')
            pos = 0
            while pos + 3 <= len(commands):
                opcode, size = unpack_from('>HB', commands, pos)
                pos += 3
                _check(pos + size <= len(commands))
                if opcode in (2000, 2003) and size >= 4:
                    yield unpack_from('>HH', commands, pos)
                pos += size

    result = defaultdict(list)
    visits = 0
    for item in names:
        name = item.get('CueName')
        cue = item.get('CueIndex', 65535)
        if not name or not 0 <= cue < len(cues):
            continue
        ref = cues[cue]
        pending = [(ref.get('ReferenceType', 0), ref.get('ReferenceIndex', 65535))]
        seen = set()
        while pending:
            kind, index = pending.pop()
            if (kind, index) in seen or index < 0:
                continue
            visits += 1
            _check(visits <= 200000 and len(pending) <= 65536)
            seen.add((kind, index))
            if kind == 1 and index < len(waveforms):
                wave = waveforms[index]
                streamed = bool(wave.get('Streaming'))
                wave_id = wave.get('StreamAwbId' if streamed else 'MemoryAwbId', wave.get('Id'))
                if wave_id is not None and wave_id != 65535:
                    labels = result[streamed, wave_id]
                    if name not in labels:
                        labels.append(name)
            elif kind == 2 and index < len(synths):
                pending.extend(iter_unpack('>HH', binary(synths[index], 'ReferenceItems')))
            elif kind == 3 and index < len(sequences):
                pending.extend(notes(sequences[index]))
    # Streaming mode 2 uses an abbreviated in-memory prefetch of the AWB
    # waveform. It is not a second playable recording.
    prefetch = {w.get('MemoryAwbId') for w in waveforms if w.get('Streaming') == 2}
    return result, prefetch
