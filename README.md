# Urban Reign Asset Extraction Suite

Standalone extractor for Urban Reign.
`python uraes.py` opens the applet: point it at the ISO and an output folder,
tick what you want, press Extract. Progress bar + per-file log while it runs.

## Output layout

```
<out>/
├── Models/
│   ├── Character/<Name>/chrNN.vmd        72 fighters, named from characters.tsv
│   ├── Props/<name>/weaponNN.vmd         loose VMDs: weapons + rats
│   └── Stages/<Name>/bgNNm.vmd           32 stages, named from stages.tsv
├── Anims/Clips/                          one-clip .gyu banks, as DevRepo
│   ├── general/{normal,30frame,weapon}/  + index.tsv per folder
│   ├── player/pmotNNN/<bank>/
│   ├── team/tmotNNN/<bank>/
│   ├── cutscene/demo_dataNNN/demo/
│   └── debug/gyu_debug/
└── Sounds/                               all 515 P3Dp/PBD banks -> .wav
    ├── Character/<Name>/<bank>/          cv*, cv*NA/B, na_vo*
    ├── Stages/<Name>/<bank>/             stage01-32
    ├── system/ attacks/ hits/ weapons/   ss*, at*, co*, wp*
    ├── impacts/ bodies/                  impact*, dw*, fs*
    └── misc/                             everything else
```

## Pieces

| File | What |
|---|---|
| `uraes.py` | tkinter applet (worker thread, queue-driven progress/log) |
| `uraes_core.py` | ISO/AFS reader + the five extractors |
| `lib/ppk.py` | PPK container walker |
| `lib/p3d.py` | P3Dp/PBD sound bank + PS2 ADPCM decoder |
| `lib/gyu.py` | .gyu motion bank reader (embedded range-coder tables) |
| `lib/vmd.py`, `lib/vgs.py` | VMD/VGS readers, used to sanity-check models |
| `data/*.tsv` | catalog metadata copied from the decomp archive |

The ISO layout was tested with Urban Reign SLUS-212.09. Needs numpy.
