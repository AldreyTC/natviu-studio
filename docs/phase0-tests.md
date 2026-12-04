# Phase 0 · Risk tests

2026-12-04. Test machine: Mac with Apple M2, 8 cores, 8 GB RAM, on mains power.

## Summary

| Test | Result | Still open |
|---|---|---|
| a) LightCraft and RawNIND on Windows | **A Windows build exists**, including the command-line tool. The noise model is one file that works on all three systems | Run it on a real Windows machine |
| b) New detector vs YOLOv8m | **RT-DETR comes close**: slightly lower overall, higher where YOLOv8m failed. **Decision: keep YOLOv8m** | Nothing |
| c) Time per photo without a GPU | **Fine for batch work.** About 1 s per photo to prepare; 10 s per JPEG; 30–50 s with AI noise reduction | Measure on an ordinary Windows laptop |

## a) LightCraft and RawNIND on Windows (desk research)

There is no Windows machine here. Nothing was run on Windows.

**Seen on the project pages** ([storytold/lightcraft](https://github.com/storytold/lightcraft), release 0.22.0, 2026-11-28):

- The release ships an installer (`.msi`) and a portable `.zip` for Windows x64, arm64 and x86.
- The packaging script (`packaging/windows/package.ps1`) builds `lightcraft-cli.exe` next to
  `lightcraft.exe`, and the installer lists it too. The binaries are signed. Unlike on the Mac, there
  is no separate download for the command-line tool alone.
- Without a GPU, LightCraft runs the same maths on the CPU (`LIGHTCRAFT_GPU=0` forces this).
- Licence: MIT or Apache-2.0.

**RawNIND.** We do not need the RawNIND research code. What we use is the model (a 31 MB `.onnx`
file, GPL-3.0) run by LightCraft itself, on CPU or GPU. So there is no "Windows version" of the
model: the same file works everywhere.

**Points to watch**

- LightCraft **does not ship the model** and the standard build does not offer to download it.
  Studio must download it (from [darktable-ai](https://github.com/darktable-org/darktable-ai/tree/master/models/rawdenoise-nind)),
  show the licence and install it with `denoise.models.install`. A built-in denoiser without a model
  is the fallback.
- An [open issue](https://github.com/storytold/lightcraft/issues/4551) reports that, on slow Windows
  GPUs, noise reduction can be killed by the system. Workaround: use the CPU.
- The project is very young (created September 2026) and changes fast. Pin 0.22.0 and test before
  upgrading.

**Not checked:** the contents of the Windows `.zip` (not downloaded) and real-world behaviour.

## b) Bird detector

### Method

- 1,064 bird photos from an already processed archive, each with a checked box around the bird.
  Read-only.
- Every detector received the same 1600 px preview. Code: [`testes/detector.py`](../testes/detector.py).
- "Chosen correctly": the box the program would take as the main bird overlaps the checked box
  (IoU 0.5 or more). "Found": any box overlaps it.

**Beware of the reference boxes.** In 721 photos the checked box *is* YOLOv8's own accepted box,
which favours YOLOv8. The other 343 were drawn by hand (coarse 10% grid), usually because YOLOv8
had failed, which works against it. Neither group is neutral.

### Choosing the main bird

The old program chose by "confidence × area". With the new detectors, which return many weak
boxes, that fails often (RT-DETR 640: 78.6%). The new rule is "confidence⁴ × √area". It was tuned
on half of the days and checked on the other half (the check was no worse than the tuning). The new
rule also improves YOLOv8.

### Results (% of photos)

| Detector and setting | Chosen correctly (all) | Found (all) | Chosen correctly, 721 | Chosen correctly, 343 by hand |
|---|---|---|---|---|
| YOLOv8m as before (1280, old rule, threshold 0.08) | 88.5 | 94.1 | 94.5 | 76.1 |
| **YOLOv8m with the new rule (adopted)** | **90.4** | **94.1** | 95.7 | 79.3 |
| RT-DETR 640, threshold 0.08 | 87.1 | 93.7 | 88.9 | 83.4 |
| RT-DETR 640, threshold 0.2 | 85.5 | 90.6 | 87.4 | 81.6 |
| RT-DETR 1280, threshold 0.08 | 88.0 | 94.7 | 90.7 | 82.2 |
| RT-DETR 1280, threshold 0.2 | 87.4 | 92.5 | 90.4 | 81.0 |
| D-FINE large 640, threshold 0.08 | 85.2 | 94.7 | 87.1 | 81.3 |
| D-FINE large 1280, threshold 0.08 | 86.7 | 94.7 | 89.3 | 81.0 |
| D-FINE medium 640, threshold 0.08 | 82.0 | 95.6 | 82.1 | 81.9 |
| D-FINE medium 1280, threshold 0.08 | 82.4 | 93.9 | 84.9 | 77.3 |

YOLOX was not tested: its official weights use a format that runs code when loaded, and the two
candidates tested were enough.

### Photos where YOLOv8 saw no bird

Of 1,012 photos with no bird according to YOLOv8, a sample of 200 went to RT-DETR 640. It saw
something in 93 (threshold 0.2) and in 53 (threshold 0.35). Looking at 24 of them, several contain a
clear bird that YOLOv8 missed (in the sky, on water, in foliage) and some are false alarms (a smudge on
a road). **This is a visual impression, not a measurement:** there is no reference set of bird-free
photos.

### Decision (2026-12-04)

**Keep YOLOv8m** (1280 px, threshold 0.08) with the new main-bird rule (90.4%). Because the project is
open source under GPL-3.0, YOLOv8's AGPL-3.0 licence is not an obstacle: the two are compatible.
RT-DETR stays available in `regras/detector.yaml` for anyone who wants to avoid AGPL. It is faster on
a CPU (0.30 s vs 0.74 s per photo).

## c) Time per photo without a GPU

### Measured (Mac M2, GPU switched off)

RAW files of about 29 MP (6224 × 4672), copies on the internal disk.

| Step | Time |
|---|---|
| Open the RAW preview, save it and measure sharpness | 0.22 s per photo |
| Find the bird (RT-DETR 640) | 0.30 s per photo |
| Find the bird (YOLOv8m 1280) | 0.74 s per photo |
| Suggest the species (BioCLIP) | 0.06 s per crop, plus 2 s to load |
| Full triage of 20 photos | 16 s |
| Identify 18 crops | 23 s (mostly preparing the list of 971 species) |
| Brighten 20 previews | 3.8 s |
| 1400 px preview after moving a slider | **1.3 s** |
| Final JPEG without AI noise reduction | 4–5 s per file; **about 10 s** with the light measurements |
| Final JPEG with AI noise reduction (ISO 3200) | **30–50 s** |
| Export 6 photos (2 with AI noise reduction) | 127 s |
| Peak memory | about 3 GB |

### Estimate (not measured)

An ordinary Windows laptop without a GPU should be **2 to 4 times slower** than this Mac, whose CPU
is strong at this kind of maths. For a day of 200 photos with 30 JPEGs (5 with AI noise reduction):

| | This Mac, CPU only (computed from measurements) | Ordinary Windows (estimate) |
|---|---|---|
| Prepare 200 photos | about 3 min | 6–12 min |
| Export 30 JPEGs | about 9 min | 18–36 min |

### What this changes in the plan

- Batch work: fine, as a queue with pause and resume.
- AI noise reduction: an option the user switches on, with a time warning.
- Live editing (phase 3): **will not be instant** this way. 1.3 s on the Mac, maybe 3–5 s on an
  ordinary Windows laptop. Worth testing LightCraft kept running and a smaller preview.
- Memory: require **8 GB minimum**.
