import sys


def self_test(out):
    """RoboMacro.exe --self-test result.txt: loads everything and reads one line of text, without the game."""
    import importlib
    import traceback
    from pathlib import Path
    lines = []
    try:
        import hivemind
        for f in ("ocr", "win", "paddle", "vision", "game", "rbc", "scan", "tasks", "reconnect", "field", "tokens", "optimize",
                  "shop", "quests", "questbook", "misc", "memorymatch", "stickers", "planters", "chain", "patterns", "beequips",
                  "beerules", "combos", "players", "vicious", "meteor", "crafting", "pickups"):
            importlib.import_module("hivemind." + f)
        lines.append(f"modules ok, settings in {hivemind.HOME}")
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        from hivemind import field, paddle, patterns
        assert paddle.load(), paddle._s.get("why")
        img = Image.new("RGB", (520, 60), "#2a6fb0")
        ImageDraw.Draw(img).text((20, 14), "Talk to Robo Bear", fill="white", font=ImageFont.load_default(28))
        lines.append("reads: " + " / ".join(t for t, _ in paddle.read(np.asarray(img))))
        import onnxruntime as ort
        ort.InferenceSession(str(field.MODEL), providers=["CPUExecutionProvider"])
        lines.append(f"models ok, {len(list(patterns.DIR.glob('*')))} patterns, providers {ort.get_available_providers()}")
        lines.append("PASSED")
    except BaseException:
        lines.append(traceback.format_exc())
    Path(out).write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        self_test(sys.argv[2])
    else:
        from robo.gui import main
        main()
