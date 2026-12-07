"""Command line: `python -m studio <step> <expedition.yaml>`.

Add `--lang en` or `--lang pt` before the step to choose the language of the messages.
"""
import argparse
import sys

from .i18n import LANGUAGES, _, set_language


def main() -> None:
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", choices=LANGUAGES)
    known, _rest = pre.parse_known_args()
    if known.lang:
        set_language(known.lang)

    p = argparse.ArgumentParser(prog="studio", description="Natviu Studio")
    p.add_argument("--lang", choices=LANGUAGES, help=_("language of the messages (en or pt)"))
    sub = p.add_subparsers(dest="step", required=True)

    sv = sub.add_parser("serve", help=_("Opens Studio in the web browser (this computer only)"))
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--no-browser", action="store_true", help=_("does not open the browser"))

    mc = sub.add_parser("mcp", help=_("Lets Claude and other AI tools use Studio (MCP server over stdio)"))
    mc.add_argument("--port", type=int, default=None, help=_("port of the open Studio (default 8765)"))

    it = sub.add_parser("itinerary", help=_("Builds the itinerary from the eBird export (MyEBirdData.csv)"))
    it.add_argument("csv")
    it.add_argument("--start", required=True, help="YYYY-MM-DD")
    it.add_argument("--end", required=True, help="YYYY-MM-DD")

    inv = sub.add_parser("inventory", help=_("Step 1: reads the files only and writes inventory.csv"))
    inv.add_argument("sheet", help=_("expedition sheet (.yaml)"))
    inv.add_argument("--output", help=_("output CSV (default: inventory.csv in the data folder)"))
    inv.add_argument("--workers", type=int, default=6, help=_("parallel reads (default 6)"))

    org = sub.add_parser("organize", help=_("Step 2: folder plan (simulates; --run moves the approved plan)"))
    org.add_argument("sheet")
    org.add_argument("--run", action="store_true", help=_("moves what is in folder_plan.csv"))
    und = sub.add_parser("undo", help=_("puts back what an organize_log_*.csv moved"))
    und.add_argument("log")

    eb = sub.add_parser("ebird-import", help=_("Splits the MyEBirdData.csv export by expedition day"))
    eb.add_argument("sheet")
    eb.add_argument("csv")

    tri = sub.add_parser("triage", help=_("Step 3: automatic triage of one day (reads the RAW files only)"))
    tri.add_argument("sheet")
    tri.add_argument("--day", required=True, help="YYYY-MM-DD")

    ide = sub.add_parser("identify", help=_("Step 4: suggests the species (BioCLIP) on a day's crops"))
    ide.add_argument("sheet")
    ide.add_argument("--day", required=True, help="YYYY-MM-DD")

    rat = sub.add_parser("rate", help=_("Step 5: batch stars (--write also writes them to the .xmp files)"))
    rat.add_argument("sheet")
    rat.add_argument("--day", required=True)
    rat.add_argument("--write", action="store_true", help=_("writes the .xmp; never changes one you made"))

    chk = sub.add_parser("checklists", help=_("Step 6: compares the day's photos with your eBird checklists "
                                              "(--build writes the eBird import file for the outings with no checklist)"))
    chk.add_argument("sheet")
    chk.add_argument("--day", required=True)
    chk.add_argument("--build", action="store_true", help=_("writes the eBird import file"))

    br = sub.add_parser("brighten", help=_("Basic automatic edit ONLY to see better in review (prev_ed/ and crops_ed/)"))
    br.add_argument("sheet")
    br.add_argument("--day", required=True)

    ed = sub.add_parser("edit", help=_("Step 7: writes the edit of 4★/5★ photos to the .xmp (--simulate writes nothing)"))
    ed.add_argument("sheet")
    ed.add_argument("--day", required=True)
    ed.add_argument("--simulate", action="store_true")

    ex = sub.add_parser("export", help=_("JPEGs of the day's 5★ photos, with crop, light and noise reduction"))
    ex.add_argument("sheet")
    ex.add_argument("--day", required=True)
    ex.add_argument("--only", nargs="*", help=_("only these files (name without extension)"))

    a = p.parse_args()
    if a.step == "serve":
        from .app.server import serve
        sys.exit(serve(a.port, not a.no_browser))
    if a.step == "mcp":
        from .mcp_server import main as mcp_main
        sys.exit(mcp_main(a.port))
    if a.step == "itinerary":
        from .itinerary import run
        sys.exit(run(a.csv, a.start, a.end))
    if a.step == "inventory":
        from .inventory import run
        sys.exit(run(a.sheet, a.output, a.workers))
    if a.step == "organize":
        from .organize import run
        sys.exit(run(a.sheet, a.run))
    if a.step == "undo":
        from .organize import undo
        sys.exit(undo(a.log))
    if a.step == "ebird-import":
        from .ebird_import import run
        sys.exit(run(a.sheet, a.csv))
    if a.step == "triage":
        from .triage import run
        sys.exit(run(a.sheet, a.day))
    if a.step == "identify":
        from .identify import run
        sys.exit(run(a.sheet, a.day))
    if a.step == "rate":
        from .rate import run
        sys.exit(run(a.sheet, a.day, a.write))
    if a.step == "checklists":
        from .checklists import run
        sys.exit(run(a.sheet, a.day, a.build))
    if a.step == "brighten":
        from .brighten import run
        sys.exit(run(a.sheet, a.day))
    if a.step == "edit":
        from .edit import run
        sys.exit(run(a.sheet, a.day, a.simulate))
    if a.step == "export":
        from .export import run
        sys.exit(run(a.sheet, a.day, a.only))


if __name__ == "__main__":
    main()
