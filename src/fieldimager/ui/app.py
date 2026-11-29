"""Entry point of the touch UI: ``fieldimager-ui`` (SDD 9, 10)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from fieldimager.core.paths import default_socket

QML_DIR = Path(__file__).resolve().parent / "qml"
MAIN_QML = QML_DIR / "Main.qml"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="fieldimager-ui", description=__doc__)
    parser.add_argument("--socket", type=Path, help="daemon socket (default: the device socket)")
    parser.add_argument(
        "--sim", action="store_true", help="connect to the per-user simulation socket"
    )
    parser.add_argument("--fullscreen", action="store_true", help="kiosk mode on the device")
    parser.add_argument(
        "--keyboard", action="store_true", help="embed the on-screen keyboard (Qt Virtual Keyboard)"
    )
    parser.add_argument(
        "--size", default="1280x800", help="window size in a desktop session, e.g. 1920x1200"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.keyboard:
        os.environ["QT_IM_MODULE"] = "qtvirtualkeyboard"

    # Imported late so --help works without a display.
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    from fieldimager.ui.client import DaemonClient

    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("FieldImager")
    app.setFont(QFont("IBM Plex Sans", 12))

    socket = args.socket or default_socket(args.sim)
    client = DaemonClient(str(socket))
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("daemon", client)
    engine.rootContext().setContextProperty("fieldimagerKeyboard", bool(args.keyboard))
    engine.load(QUrl.fromLocalFile(str(MAIN_QML)))
    roots = engine.rootObjects()
    if not roots:
        print("fieldimager-ui: the QML failed to load", file=sys.stderr)
        return 1
    window = roots[0]
    width, _, height = args.size.partition("x")
    if args.fullscreen:
        window.showFullScreen()
    else:
        window.setProperty("width", int(width))
        window.setProperty("height", int(height))
    client.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
