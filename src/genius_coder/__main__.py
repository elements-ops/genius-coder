import sys

from genius_coder.stdio_guard import ensure_stdio, report_crash

ensure_stdio()


def main() -> None:
    # A double-clicked Windows exe has no console and no subcommand.
    if "--self-test" in sys.argv:
        from genius_coder.desktop import self_test

        self_test()
        return
    if getattr(sys, "frozen", False):
        from genius_coder.desktop import launch

        launch()
        return
    from genius_coder.cli import app

    app()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        report_crash(exc)
        raise SystemExit(1) from exc
