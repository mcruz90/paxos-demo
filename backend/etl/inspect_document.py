"""One-shot native parser. Only fixed result codes cross the output channel."""

import sys

from etl.document_file import FILE_LIMIT, DocumentError, inspect_file


def main() -> None:
    try:
        media = inspect_file("document", sys.stdin.buffer.read(FILE_LIMIT + 1))
    except DocumentError as error:
        print(error.status, error.code)
    else:
        print(200, media)


if __name__ == "__main__":
    main()
