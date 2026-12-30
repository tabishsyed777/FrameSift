# FrameSift

**[Open the interactive demo ↗](https://tabishsyed777.github.io/FrameSift/)** · [Founder](https://tabishsyed777.github.io/FrameSift/#founder) · Python 3.12–3.13 and a browser demo

An offline review agent for robotics action annotations. A gripper starts lifting a box at frame 52, but the annotation starts at frame 43. Is every label nine frames early, or does the discrepancy grow over the clip? FrameSift chooses frames where those explanations predict different actions and uses the reviewer's answers to propose a corrected timeline.

[![FrameSift interactive website preview](preview.jpg)](https://tabishsyed777.github.io/FrameSift/)

## Try it in a minute

Jump to **Original · 43**, then **Reference · 52**. Watch the action labels above the two tracks change as the gripper moves. The browser compares the supplied annotation and answer key. Run the Python demo below to reproduce the adaptive review.

## Run the website locally

From the repository root, run the command below and open [localhost:8000](http://localhost:8000/). The demo runs in the browser without accounts, API keys or a build step.

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
```

## Run the demo

Use Python 3.12 or 3.13. The agent and test suite use the standard library. From the extracted FrameSift folder, run

```bash
python3 -m framesift demo
```

The bundled 144-frame pick-and-place clip has 35 candidate timelines. In the automated demo, a scripted reviewer answers using a separate ground-truth file. The agent asks about frames 108, 90 and 19. The answers narrow 35 possibilities to 12, then 2, then 1. Checks at frames 70 and 32 confirm the proposed timeline within this model. Its fitted transform scales source boundary positions by 1.10 and then adds five frames. For example, the lift annotation moves from [43, 78) to [52, 91).

## Review the clip yourself

1. Open `examples/pick_place.mp4` in a player with frame stepping. The zero-based frame number is burned into the upper-right corner. The synthetic video runs at 12 frames per second.
2. Start the interactive review in Terminal.

   ```bash
   python3 -m framesift review examples/pick_place.json --report my-review.json
   ```

3. Seek to each requested frame. Step through the adjacent frames to see which movement is taking place, and enter the action at the requested frame.

| Answer | What happens in this example |
| --- | --- |
| `approach` | The empty gripper moves toward the box |
| `lift` | The gripper raises the box |
| `transfer` | The gripper carries the box sideways |
| `lower` | The gripper lowers the box |
| `@background` | The mechanism is stationary between actions |
| `@other` | A visible action falls outside the case vocabulary |
| `@skip` | You cannot determine the action at this frame |

The report includes the original case, selected frames, predicted label counts before each answer, observed labels, and the number of remaining timelines. A confirmed report also includes proposed segments and every timing transform that produced them. The input stays available for comparison. Choose a fresh filename for each report. Use `--budget N` to set a review limit. A skip spends one review and removes that frame from further consideration.

## Bring your own annotations

Supply the video in your preferred viewer and a JSON case to the CLI. FrameSift takes single-label, frame-indexed spans. The operator provides the visual observations. Importing a platform-specific export can require conversion to this schema.

```json
{
  "frames": 120,
  "segments": [{"start": 10, "end": 30, "label": "grasp"}],
  "offsets": [-4, 0, 4],
  "rates_bp": [9500, 10000, 10500]
}
```

- Frames start at zero. Segment start is inclusive and end is exclusive. Enter segments in order and represent gaps by omitting them. Leading `@` is reserved for reviewer controls.
- Offsets are signed video frames. Rates are basis points. A value of 10000 is 1.00×. Include offset 0 and rate 10000 to test the original timing.
- Projection rounds each scaled boundary to the nearest integer, with half frames rounding up, adds the offset, then clips to the video. Adjacent spans with the same label merge. The order matters when converting between timing conventions.

## How the agent decides

The agent enumerates the specified offset/rate combinations and groups transforms that produce identical frame labels. At every review it considers what each surviving timeline predicts. It chooses a frame that minimizes the largest group that could survive the next answer. Ties favor the lowest expected survivor count under equal weight per distinct timeline, then longer stable intervals. The search works on segment boundaries and previously queried frames, so even a long stretch of idle video needs only one interval.

An answer eliminates every incompatible timeline. Once one timeline remains, the agent requests two fresh checks, preferring different predicted labels and action interiors. Both must agree to release a proposal. Multiple transforms can explain the same proposal after rounding or clipping. The report retains them all.

| Result | Meaning |
| --- | --- |
| `confirmed` | One allowed timeline survived and two fresh checks agreed |
| `inconsistent` | The observed answers rule out every allowed timeline |
| `budget_exhausted` | The review limit was reached before confirmation |
| `insufficient_evidence` | Too few useful unreviewed frames remain |
| `interrupted` | The reviewer stopped via Ctrl-C or end of input at a prompt |

The CLI returns exit code 0 for a confirmed proposal, 1 for an unfinished or inconsistent review, and 2 for an input or file error. Reports use an exclusive hard-link publish on the destination filesystem so concurrent runs cannot overwrite each other. Save to a filesystem that supports hard links, such as a Mac's internal APFS volume.

## Tests and measured behavior

```bash
python3 -m unittest discover -v
python3 -m tests.evaluation
```

The suite includes 33 test methods covering boundary rounding and clipping, equivalence of transforms, adaptive frame selection against a brute-force reference, malformed input, interrupted reviews, skipped frames, budget limits, contradictory answers, real CLI subprocesses, and concurrent report creation.

| Evaluation | Observed result |
| --- | --- |
| All 35 timing transforms on the bundled clip | 35 exact timelines recovered. Median 6 reviews, maximum 7 |
| 240 seeded synthetic clips with in-grid distortions | 240 exact timelines recovered. Median 6 reviews, maximum 7 |
| One unexpected action inserted at each possible frame of the demo, across 144 separate runs | 5 contradictions detected. In the other 139 runs, the changed frame was never inspected and the original proposal was returned |

The reference evaluator constructs a separate dense label array using rational arithmetic and compares every output frame. The in-grid experiments assume correct reviewer answers and apply one global rate and offset per clip. A confirmed result supports that model on the inspected frames. Local timing jumps, isolated mistakes and reviewer errors can survive sparse review. The tests use synthetic data. Accuracy on human-labeled production video has yet to be measured.

## Project layout

| Path | Purpose |
| --- | --- |
| `framesift/core.py` | Input model, timing projections, adaptive planner and decision logic |
| `framesift/__main__.py` | Automated demo, interactive reviewer and JSON report writer |
| `examples/` | Frame-numbered video, exported annotation case and scripted reviewer's key |
| `tests/` | Unit, CLI, concurrency and evaluation tests |

## Website files and publishing

The player uses a copy of [the sample clip](examples/pick_place.mp4) and the two annotation tracks from [examples](examples/). [docs/index.html](docs/index.html) contains the page, [demo.js](docs/demo.js) runs the example and [style.css](docs/style.css) defines its layout. The founder portrait is stored locally in [founder.jpg](docs/founder.jpg).

GitHub Pages serves `main` from `/docs`. When changing the sample data, update the embedded demo and compare its output with the Python example before publishing.

**Tabish Syed** · AI Agent Architect · [LinkedIn](https://www.linkedin.com/in/tabish-syed-52970325b/) · [Email](mailto:tabishsyed05@gmail.com)
