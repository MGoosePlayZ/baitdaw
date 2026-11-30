# baitdaw

This DAW is bad, as in terrible.

baitdaw is a Digital Audio Workstation made to be simple and highly
configurable with tiny files. It is not compatible with standard MIDI.

baitdaw uses a custom file format, known as Oscillatory Music File.

## Running

```
pip install -e .
baitdaw [song.omf]        # or: python -m baitdaw [song.omf]
```

Needs Python 3.10+, PySide6 (QtMultimedia for playback) and numpy.
See [omf2.md](omf2.md) for the file format.

## Using it

Everything can be done with the mouse; press **F1** in the app for every keybind.

- **Draw tool (D)**: click to place a note, drag it to move, drag its right edge to
  resize, right-click to delete. New notes copy the length and velocity of the last
  note you placed or edited. Scroll over a note to change its velocity.
- **Select tool (S)**: drag a box to select, then scroll to move the selection up and
  down in semitones. Arrow keys nudge, Q quantizes, Ctrl+C/X/V/D copy, cut, paste and
  duplicate.
- Click the ruler to set the start point, Space plays and pauses.
- Side tabs: **Track** (ADSR and filters), **Waves** (draw harmonics), **Song**
  (tuning offset, file size). Tracks can be added, copied, muted and soloed.
- File menu: new, open, save, export WAV.

## Synth notes

omf2.md leaves the sound to the synthesizer. baitdaw does this (see `baitdaw/synth.py`):
Additive adds a waveform, Freq Mod phase-modulates the running sound with a waveform
(index = data / 256), Low/Hi Pass roll off harmonics around `data` Hz, an invalid
waveform index reads as silence, ADSR is linear, and the mix is soft clipped.
Mute and solo are editor-only and are not stored in the file.

## Tests

```
pip install -e .[dev]
pytest
```

Set `BAITDAW_NO_AUDIO=1` to run without an audio device.
