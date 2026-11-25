import sys


def main() -> None:
    # A double-clicked Windows exe has no console and no subcommand.
    if getattr(sys, "frozen", False):
        from genius_coder.desktop import launch

        launch()
        return
    from genius_coder.cli import app

    app()


if __name__ == "__main__":
    main()
