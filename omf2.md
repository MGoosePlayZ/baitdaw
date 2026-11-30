# omf2 Specification

OMF2 is made to be extremely small, have implied
soundfont, and sound like what the creator intended.
Little endian, Floating Point IEEE-754 binary16

Synthesizer handles everything outside this
specification, such as clipping.

## Header (10 Bytes)

| Name     | Type   | Description                     |
| -------- | ------ | ------------------------------- |
| Type     | ASCII  | OMF2                            |
| BPM      | UINT16 | 4 steps/beat                    |
| Offset   | INT16  | ± cents to all notes            |
| Waves    | UINT8  | Number of waveforms             |
| Tracks   | UINT8  | Number of tracks                |

## Waveforms

Waveforms store harmonic amplitudes.
Index 0 is the fundamental.

| Name     | Type   | Description                     |
| -------- | ------ | ------------------------------- |
| Len      | UINT16 | Harmonics in waveform           |
| Volume   | UINT8  | Volume of this harmonic         |
| ...      | ...    | Repeat per waveform & harmonics |

## Tracks

Filters modify a waveform in order of application:

`(+1%2)+3 != (+1+3)%2`

Starting wave is 0 amplitude. Software decides how
non-default filters work. Starts at index 0. If a
filter attempts to read an invalid index, treat it as
a 0 wave.

| idx | Name     | Data Field                               |
| --- | -------- | ---------------------------------------- |
| 0   | Additive | N/A                                      |
| 1   | Freq Mod | Modulation Index                         |
| 2   | Low Pass | Frequency                                |
| 3   | Hi Pass  | Frequency                                |

Frequency Modulation takes the previous frequency and
modulates to the one in the filter's input.

Each track contains an ADSR Envelope, a set of filters,
and a set of notes. Negative enveloping clamps to 0.
Zero-length notes play nothing.

| Name     | Type   | Description                     |
| -------- | ------ | ------------------------------- |
| Attack   | FP16   | Seconds                         |
| Decay    | FP16   | Seconds                         |
| Sustain  | UINT8  | Amplitude 0-255 -> 0-1          |
| Release  | FP16   | Seconds                         |
| Filters  | UINT8  | Number of filters               |
| Type     | UINT8  | Type of filter                  |
| Waveform | UINT8  | Waveform index                  |
| Data     | UINT16 | Filter Data                     |
| ...      | ...    | Repeat per filter               |
| Count    | UINT32 | Number of notes                 |
| Start    | UINT32 | Position in steps               |
| Length   | UINT16 | Length in steps                 |
| Semitone | UINT8  | Key Played (MIDI)               |
| Velocity | UINT8  | Amplitude 0-255 -> 0-1          |
| ...      | ...    | Repeat per note                 |
